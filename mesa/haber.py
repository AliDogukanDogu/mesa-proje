"""Dalga 3 - haber toplama, analiz ve haber degiskenleri. SORUMLU: A (entegrasyon), C (tanimlar).

Kaynaklar (ikisi de anahtarsiz ve ucretsiz):
  * Google News RSS: her hisse icin son haber basliklari -> LLM zinciriyle yon/siddet
  * GDELT DOC 2.0 (timelinetone): hisse adi gecen haberlerin gunluk ortalama tonu (~3 ay geriye)

Look-ahead onlemi: borsa kapanisindan (18:00) sonra ya da tatil gunu yayimlanan haber, bir
sonraki islem gununun degiskenine yazilir. Bir haber bir kez analiz edilir; sonuc degismez.
"""

from __future__ import annotations

import hashlib
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import numpy as np
import pandas as pd
import requests
from sqlalchemy import text

from mesa import db, llm
from mesa.ayarlar import ISTANBUL, hisseler

UA = {"User-Agent": "Mozilla/5.0 (MESA ders projesi; +https://github.com/AliDogukanDogu/mesa-proje)"}


def _ayar() -> dict:
    return llm.ayar()


def arama_adlari(kod: str) -> list[str]:
    adlar = (_ayar().get("arama_adlari") or {}).get(kod)
    if adlar:
        return list(adlar)
    ad = next((h.get("ad") for h in hisseler()["hisseler"] if h["kod"] == kod), None)
    return [ad or kod]


def _hisse_adi(kod: str) -> str:
    return next((h.get("ad", kod) for h in hisseler()["hisseler"] if h["kod"] == kod), kod)


# ---------------------------------------------------------------- zaman

def _kapanis() -> tuple[int, int]:
    s = str(_ayar().get("kapanis_saati", "18:00"))
    saat, dakika = s.split(":")
    return int(saat), int(dakika)


def etki_tarihi(zaman: datetime) -> date:
    """Haberin fiyata yansiyabilecegi ilk islem gunu (Istanbul saatine gore)."""
    if zaman.tzinfo is None:
        zaman = zaman.replace(tzinfo=ISTANBUL)
    yerel = zaman.astimezone(ISTANBUL)
    gun = yerel.date()
    if (yerel.hour, yerel.minute) >= _kapanis():
        gun += timedelta(days=1)
    while gun.weekday() >= 5:
        gun += timedelta(days=1)
    return gun


# ---------------------------------------------------------------- Google News RSS

def rss_coz(xml_metni: str) -> list[dict]:
    """Google News RSS -> [{baslik, kaynak, url, yayin_zamani(datetime)}]."""
    try:
        kok = ET.fromstring(xml_metni)
    except ET.ParseError:
        return []
    sonuc = []
    for oge in kok.iter("item"):
        baslik = (oge.findtext("title") or "").strip()
        if not baslik:
            continue
        kaynak = (oge.findtext("source") or "").strip()
        if kaynak and baslik.endswith(" - " + kaynak):
            baslik = baslik[: -len(kaynak) - 3].strip()
        elif " - " in baslik and not kaynak:
            baslik, kaynak = baslik.rsplit(" - ", 1)
        try:
            zaman = parsedate_to_datetime(oge.findtext("pubDate") or "")
        except (TypeError, ValueError):
            continue
        sonuc.append({"baslik": baslik, "kaynak": kaynak, "url": oge.findtext("link") or "",
                      "yayin_zamani": zaman})
    return sonuc


def google_news_cek(kod: str, oturum: requests.Session | None = None) -> list[dict]:
    c = _ayar()["kaynaklar"]["google_news"]
    sorgu = " OR ".join(f'"{a}"' for a in arama_adlari(kod))
    adres = c["adres"].format(sorgu=quote(sorgu))
    r = (oturum or requests).get(adres, headers=UA, timeout=30)
    r.raise_for_status()
    return rss_coz(r.text)[: int(c.get("hisse_basina_max", 40))]


# ---------------------------------------------------------------- GDELT

def gdelt_ton_coz(veri: dict) -> pd.Series:
    """GDELT timelinetone JSON -> gunluk ortalama ton serisi (tarih indeksli)."""
    try:
        noktalar = veri["timeline"][0]["data"]
    except (KeyError, IndexError, TypeError):
        return pd.Series(dtype=float)
    tarihler, degerler = [], []
    for n in noktalar:
        try:
            tarihler.append(pd.Timestamp(datetime.strptime(n["date"][:8], "%Y%m%d")))
            degerler.append(float(n["value"]))
        except (KeyError, ValueError, TypeError):
            continue
    s = pd.Series(degerler, index=pd.DatetimeIndex(tarihler, name="tarih"), dtype=float)
    return s.groupby(level=0).mean().sort_index()


def _gdelt_sorgu(kod: str) -> str:
    adlar = [a for a in arama_adlari(kod) if len(a) > 3]   # "THY" gibi kisaltmalar GDELT'te gurultu
    adlar = adlar or arama_adlari(kod)
    return f'"{adlar[0]}"' if len(adlar) == 1 else "(" + " OR ".join(f'"{a}"' for a in adlar) + ")"


def gdelt_ton_cek(kod: str, oturum: requests.Session | None = None,
                  bas: date | None = None, bit: date | None = None) -> pd.Series:
    """Gunluk ortalama ton. bas/bit verilmezse son `ton_zaman_araligi` (varsayilan 3 ay)."""
    c = _ayar()["kaynaklar"]["gdelt"]
    parametre = {"query": _gdelt_sorgu(kod), "mode": "timelinetone", "format": "json",
                 "timelinesmooth": 0}
    if bas and bit:
        parametre["startdatetime"] = f"{bas:%Y%m%d}000000"
        parametre["enddatetime"] = f"{bit:%Y%m%d}235959"
    else:
        parametre["timespan"] = c.get("ton_zaman_araligi", "3m")
    r = (oturum or requests).get(c["adres"], params=parametre, headers=UA, timeout=60)
    r.raise_for_status()
    try:
        return gdelt_ton_coz(r.json())
    except ValueError:   # GDELT hata durumunda duz metin dondurur
        return pd.Series(dtype=float)


# ---------------------------------------------------------------- kayit

def haber_id(kod: str, baslik: str, kaynak: str) -> str:
    return hashlib.sha1(f"{kod}|{kaynak}|{llm._sade(baslik)}".encode()).hexdigest()[:20]


def _mevcut_idler(idler: list[str]) -> set[str]:
    if not idler:
        return set()
    db.tablolari_olustur()
    bulunan: set[str] = set()
    with db.baglanti().connect() as b:
        for bas in range(0, len(idler), 500):     # SQLite parametre siniri
            parca = idler[bas:bas + 500]
            yer = ",".join(f":i{n}" for n in range(len(parca)))
            satirlar = b.execute(text(f"SELECT id FROM haber WHERE id IN ({yer})"),
                                 {f"i{n}": v for n, v in enumerate(parca)}).fetchall()
            bulunan |= {s[0] for s in satirlar}
    return bulunan


def _ilgili_mi(kod: str, baslik: str) -> bool:
    s = llm._sade(baslik)
    return any(llm._sade(a) in s for a in arama_adlari(kod)) or kod.lower() in s


def haberleri_isle(ham: dict[str, list[dict]], zincir: llm.Zincir | None = None) -> pd.DataFrame:
    """{kod: [rss ogeleri]} -> yeni haberleri analiz edip veritabanina ekler; yeni satirlari dondurur."""
    zincir = zincir or llm.Zincir()
    adaylar = []
    for kod, ogeler in ham.items():
        for o in ogeler:
            adaylar.append({"id": haber_id(kod, o["baslik"], o["kaynak"]), "kod": kod,
                            "ad": _hisse_adi(kod), **o})
    gorulen, tekil = set(), []
    for a in adaylar:
        if a["id"] not in gorulen:
            gorulen.add(a["id"])
            tekil.append(a)
    var = _mevcut_idler([a["id"] for a in tekil])
    yeni = [a for a in tekil if a["id"] not in var]
    if not yeni:
        return pd.DataFrame()
    sonuclar = zincir.siniflandir([{"kod": a["kod"], "ad": a["ad"], "baslik": a["baslik"]} for a in yeni])
    simdi = datetime.now(tz=ISTANBUL).isoformat(timespec="seconds")
    satirlar = []
    for a, s in zip(yeni, sonuclar):
        ilgili = s.ilgili if s.saglayici != "sozluk" else _ilgili_mi(a["kod"], a["baslik"])
        satirlar.append({
            "id": a["id"], "kod": a["kod"],
            "yayin_zamani": a["yayin_zamani"].astimezone(ISTANBUL).isoformat(timespec="minutes"),
            "etki_tarihi": etki_tarihi(a["yayin_zamani"]).isoformat(),
            "baslik": a["baslik"], "kaynak": a["kaynak"], "url": a["url"],
            "yon": s.yon, "siddet": s.siddet, "olay": s.olay, "ilgili": int(bool(ilgili)),
            "saglayici": s.saglayici, "analiz_zamani": simdi})
    db.tablolari_olustur()
    with db.baglanti().begin() as b:
        b.execute(text(
            "INSERT OR IGNORE INTO haber (id, kod, yayin_zamani, etki_tarihi, baslik, kaynak, url, "
            "yon, siddet, olay, ilgili, saglayici, analiz_zamani) VALUES (:id, :kod, :yayin_zamani, "
            ":etki_tarihi, :baslik, :kaynak, :url, :yon, :siddet, :olay, :ilgili, :saglayici, "
            ":analiz_zamani)"), satirlar)
    return pd.DataFrame(satirlar)


def ton_yaz(kod: str, ton: pd.Series, kaynak: str = "gdelt") -> int:
    if ton.empty:
        return 0
    db.tablolari_olustur()
    with db.baglanti().begin() as b:
        b.execute(text("INSERT OR REPLACE INTO haber_ton (kod, tarih, ton, kaynak) "
                       "VALUES (:kod, :tarih, :ton, :kaynak)"),
                  [{"kod": kod, "tarih": t.date().isoformat(), "ton": float(v), "kaynak": kaynak}
                   for t, v in ton.items() if np.isfinite(v)])
    return len(ton)


def gdelt_gecmis_doldur(baslangic: date, kodlar: list[str] | None = None,
                        parca_gun: int = 90, bos_sinir: int = 2) -> dict[str, int]:
    """Tek seferlik geriye doldurma: bugunden geriye `parca_gun`luk dilimlerle GDELT tonu ister.

    GDELT resmi olarak yalniz ~3 ayi garanti eder; daha eski dilimler bazen doner, bazen bos gelir.
    Ust uste `bos_sinir` bos dilimde o hisse icin durulur. Donus: hisse -> eklenen gun sayisi.
    """
    from mesa.ayarlar import bugun, hisse_kodlari

    kodlar = kodlar or hisse_kodlari()
    bekle = float(_ayar()["kaynaklar"]["gdelt"].get("istek_arasi_sn", 6))
    oturum = requests.Session()
    sonuc = {}
    for kod in kodlar:
        bit, bos, toplam = bugun(), 0, 0
        while bit > baslangic and bos < bos_sinir:
            bas = max(baslangic, bit - timedelta(days=parca_gun))
            try:
                ton = gdelt_ton_cek(kod, oturum, bas, bit)
            except requests.RequestException:
                ton = pd.Series(dtype=float)
            bos = bos + 1 if ton.empty else 0
            toplam += ton_yaz(kod, ton)
            bit = bas - timedelta(days=1)
            time.sleep(bekle)
        sonuc[kod] = toplam
    return sonuc


def haberleri_guncelle(kodlar: list[str] | None = None) -> dict:
    """Gunluk hat: RSS + GDELT cek, yeni basliklari analiz et, kaydet. Hata bir hisseyi atlatir,
    hatti durdurmaz. Ozet sozluk doner (yayin/haber_ozet.json'a da yazilir)."""
    from mesa import anahtarlar, yayin
    from mesa.ayarlar import hisse_kodlari

    kodlar = kodlar or hisse_kodlari()
    k = _ayar()["kaynaklar"]
    oturum = requests.Session()
    ham, hatalar, ton_gun = {}, {}, 0
    for kod in kodlar:
        if k["google_news"].get("acik", True):
            try:
                ham[kod] = google_news_cek(kod, oturum)
            except requests.RequestException as e:
                hatalar[f"google_news:{kod}"] = type(e).__name__
        if k["gdelt"].get("acik", True):
            try:
                ton_gun += ton_yaz(kod, gdelt_ton_cek(kod, oturum))
            except requests.RequestException as e:
                hatalar[f"gdelt:{kod}"] = type(e).__name__
            time.sleep(float(k["gdelt"].get("istek_arasi_sn", 6)))
    zincir = llm.Zincir()
    yeni = haberleri_isle(ham, zincir)
    ozet = {
        "tarih": datetime.now(tz=ISTANBUL).isoformat(timespec="seconds"),
        "toplanan": sum(len(v) for v in ham.values()),
        "yeni_analiz": int(len(yeni)),
        "saglayici_paket": dict(zincir.gunluk.cevap),
        "atlanan_saglayici": zincir.gunluk.hata,
        "gdelt_ton_gun": ton_gun,
        "kaynak_hatalari": hatalar,
        # Arayuz (Streamlit Cloud) anahtarlari goremez; hattin gordugu durum buradan okunur.
        "anahtarlar": [{k: v for k, v in d.items() if k in ("ad", "baslik", "grup", "tanimli")}
                       for d in anahtarlar.durum()],
    }
    yayin.yaz_json("haber_ozet.json", ozet)
    son = son_haberler(gun=10)
    if not son.empty:
        yayin.yaz_tablo("haberler.parquet", son)
    return ozet


# ---------------------------------------------------------------- okuma (ozellik hesabi icin)

def haber_oku(kesim: date | None = None) -> pd.DataFrame:
    """Analiz edilmis haberler; kesim verilirse etki_tarihi < kesim olanlar."""
    try:
        with db.baglanti().connect() as b:
            df = pd.read_sql(text("SELECT kod, etki_tarihi, yon, siddet, olay, ilgili, saglayici "
                                  "FROM haber"), b)
    except Exception:   # tablo henuz yok
        return pd.DataFrame(columns=["kod", "etki_tarihi", "yon", "siddet", "olay", "ilgili", "saglayici"])
    df["etki_tarihi"] = pd.to_datetime(df["etki_tarihi"])
    if kesim is not None:
        df = df[df["etki_tarihi"] < pd.Timestamp(kesim)]
    return df


def ton_oku(kesim: date | None = None) -> pd.DataFrame:
    try:
        with db.baglanti().connect() as b:
            df = pd.read_sql(text("SELECT kod, tarih, ton FROM haber_ton"), b)
    except Exception:
        return pd.DataFrame(columns=["kod", "tarih", "ton"])
    df["tarih"] = pd.to_datetime(df["tarih"])
    if kesim is not None:
        df = df[df["tarih"] < pd.Timestamp(kesim)]
    return df


def gunluk_tablolar(kesim: date | None = None,
                    kodlar: list[str] | None = None) -> dict[str, pd.DataFrame]:
    """Hisse basina gunluk haber tablosu: skor (yon*siddet/5 toplami), adet, ton (GDELT).

    attrs["baslangic"]: haber toplamanin basladigi gun. Bu gunden once 'haber yok' bilinemez,
    bu yuzden degiskenler o donemde NaN kalir; sonrasinda haber cikmayan gun 0 sayilir.
    """
    from mesa.ayarlar import hisse_kodlari

    h_hepsi = haber_oku(kesim)
    t = ton_oku(kesim)
    if h_hepsi.empty and t.empty:
        return {}
    baslangic = h_hepsi["etki_tarihi"].min() if not h_hepsi.empty else None
    h = h_hepsi[h_hepsi["ilgili"].astype(bool)] if not h_hepsi.empty else h_hepsi
    kodlar = kodlar or sorted(set(hisse_kodlari()) | set(h_hepsi.get("kod", [])) | set(t.get("kod", [])))
    sonuc: dict[str, pd.DataFrame] = {}
    for kod in kodlar:
        parca = h[h["kod"] == kod] if not h.empty else h
        if not parca.empty:
            parca = parca.assign(puan=parca["yon"] * parca["siddet"] / 5.0)
            gunluk = parca.groupby("etki_tarihi").agg(skor=("puan", "sum"), adet=("puan", "size"))
        elif baslangic is not None:   # izlenen ama haberi cikmayan hisse: 0 haber
            gunluk = pd.DataFrame({"skor": [0.0], "adet": [0]}, index=[baslangic])
        else:
            gunluk = pd.DataFrame(columns=["skor", "adet"])
        gunluk.index = pd.DatetimeIndex(gunluk.index, name="tarih")
        tp = t[t["kod"] == kod].set_index("tarih")["ton"] if not t.empty else pd.Series(dtype=float)
        if not tp.empty:
            gunluk = gunluk.join(tp.rename("ton"), how="outer")
        gunluk = gunluk.sort_index()
        gunluk.attrs["baslangic"] = baslangic
        sonuc[kod] = gunluk
    return sonuc


def son_haberler(gun: int = 10) -> pd.DataFrame:
    try:
        with db.baglanti().connect() as b:
            df = pd.read_sql(text(
                "SELECT kod, yayin_zamani, etki_tarihi, baslik, kaynak, url, yon, siddet, olay, "
                "ilgili, saglayici FROM haber WHERE etki_tarihi >= :bas ORDER BY yayin_zamani DESC"),
                b, params={"bas": (date.today() - timedelta(days=gun)).isoformat()})
    except Exception:
        return pd.DataFrame()
    return df

