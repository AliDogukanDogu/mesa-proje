"""Grup 3 - temel analiz (bilanco ve gelir tablosu). SORUMLU: B (veri), C (degiskenler).

Kaynak: Is Yatirim "MaliTablo" servisi (ucretsiz, anahtarsiz). Resmi bir API degildir; is
yatirim.com.tr'nin kendi sayfalarinin kullandigi veri ucudur. Bu yuzden nazik kullanilir
(istekler arasi bekleme, yalniz eksik donemler istenir) ve servis cevap vermezse hat durmaz.
Not: Yandex'in hisse verisi icin gelistiricilere acik bir finans API'si yoktur.

Kurallar:
  * Gelir tablosu kalemleri KAP'ta yil basindan kumulatif gelir; ceyreklik degere ve son 12 ay
    (TTM) toplamina burada cevrilir.
  * Look-ahead onlemi: her donem, KAP aciklama suresi dolana kadar KULLANILMAZ (config: temel >
    yayin_gecikmesi_gun; yasal sureye gore muhafazakar). Erken aciklayan sirket icin bilgi bir
    sure gec kullanilir; gelecekten bilgi sizmaz.
  * 2023'ten itibaren tablolar enflasyon muhasebesine (TMS 29) goredir; yillik buyume oranlari
    bu gecisten etkilenir (karnede yorumlanirken dikkate alinmali).
"""

from __future__ import annotations

import threading
import time
from datetime import date, timedelta

import numpy as np
import pandas as pd
import requests
from sqlalchemy import text

from mesa import db, llm
from mesa.ayarlar import ayarlar, bugun, hisse_kodlari

UA = {"User-Agent": "Mozilla/5.0 (MESA ders projesi)", "X-Requested-With": "XMLHttpRequest",
      "Accept-Language": "tr-TR,tr;q=0.9"}

# kalem -> (kod oneki, aday etiketler). Etiketler sadelestirilmis (Turkce harfsiz, kucuk harf).
SANAYI = {
    "toplam_varlik": ("1", ["toplam varliklar"]),
    "ozkaynak": ("2", ["ana ortakliga ait ozkaynaklar", "ozkaynaklar"]),
    "odenmis_sermaye": ("2", ["odenmis sermaye"]),
    "satis": ("3", ["satis gelirleri", "hasilat"]),
    "faaliyet_kari": ("3", ["faaliyet kari (zarari)", "esas faaliyet kari (zarari)"]),
    "net_kar": ("3", ["ana ortaklik paylari", "donem kari (zarari)", "donem net kar/zarari"]),
}
BANKA = {
    "toplam_varlik": ("1", ["aktif toplami"]),
    "ozkaynak": ("2", ["xvi. ozkaynaklar", "ozkaynaklar"]),
    "odenmis_sermaye": ("2", ["odenmis sermaye"]),
    "satis": ("3", ["i. faiz gelirleri"]),
    "faaliyet_kari": ("3", ["iii. net faiz geliri/gideri (i - ii)"]),
    "net_kar": ("3", ["xxiii. net donem kari/zarari (xvii+xxii)", "net donem kari/zarari"]),
}
GELIR_KALEMLERI = ("satis", "faaliyet_kari", "net_kar")


def _c() -> dict:
    return ayarlar().get("temel", {})


def banka_mi(kod: str) -> bool:
    return kod in set(_c().get("bankalar", []))


# ---------------------------------------------------------------- servis

def _sayi(deger) -> float | None:
    if deger in (None, "", "null"):
        return None
    s = str(deger).strip().replace(" ", "")
    try:
        return float(s)
    except ValueError:
        try:
            return float(s.replace(".", "").replace(",", "."))
        except ValueError:
            return None


def kalemleri_ayikla(ogeler: list[dict], banka: bool) -> list[dict[str, float]]:
    """MaliTablo 'value' listesi -> 4 donem icin {kalem: deger}. Her kalem icin, aday etiketlerin
    sirasiyla ilk bulunan satir kullanilir (or. once 'ana ortakliga ait', yoksa toplam ozkaynak)."""
    harita = BANKA if banka else SANAYI
    satirlar = [(str(o.get("itemCode", "")), llm._sade(str(o.get("itemDescTr", "")).strip()), o)
                for o in ogeler]
    sonuc: list[dict[str, float]] = [{} for _ in range(4)]
    for kalem, (onek, adaylar) in harita.items():
        for aday in adaylar:
            bulunan = next((o for kod, ad, o in satirlar if kod.startswith(onek) and ad == aday), None)
            if bulunan is None:
                continue
            for i in range(4):
                v = _sayi(bulunan.get(f"value{i + 1}"))
                if v is not None and kalem not in sonuc[i]:
                    sonuc[i][kalem] = v
            break
    return sonuc


def malitablo_cek(kod: str, donemler: list[tuple[int, int]], oturum: requests.Session | None = None
                  ) -> dict[tuple[int, int], dict[str, float]]:
    """En fazla 4 donem (yil, ay) icin kalemler. Sanayi grubu bos donerse banka grubu denenir."""
    if not donemler or len(donemler) > 4:
        raise ValueError("1-4 donem verilmeli")
    dolu = list(donemler) + [donemler[-1]] * (4 - len(donemler))
    gruplar = ["UFRS", "XI_29"] if banka_mi(kod) else ["XI_29", "UFRS"]
    for grup in gruplar:
        parametre = {"companyCode": kod, "exchange": "TRY", "financialGroup": grup,
                     "_": int(time.time() * 1000)}
        for i, (yil, ay) in enumerate(dolu, start=1):
            parametre[f"year{i}"], parametre[f"period{i}"] = yil, ay
        r = (oturum or requests).get(_c()["adres"], params=parametre, headers=UA, timeout=20)
        r.raise_for_status()
        try:
            veri = r.json()
        except ValueError:
            continue
        ogeler = veri.get("value") or []
        if not ogeler:
            continue
        kalemler = kalemleri_ayikla(ogeler, banka=(grup == "UFRS"))
        return {d: kalemler[i] for i, d in enumerate(donemler) if kalemler[i]}
    return {}


# ---------------------------------------------------------------- donemler ve kayit

def yayin_tarihi(yil: int, ay: int) -> date:
    gecikme = {int(k): int(v) for k, v in _c().get("yayin_gecikmesi_gun", {}).items()}
    son_gun = (pd.Timestamp(yil, ay, 1) + pd.offsets.MonthEnd(0)).date()
    return son_gun + timedelta(days=gecikme.get(ay, 75))


def donemler(bas_yil: int, bugun_: date | None = None) -> list[tuple[int, int]]:
    """Kapanmis ceyrek donemleri (yil, ay), eskiden yeniye."""
    bugun_ = bugun_ or bugun()
    sonuc = []
    for yil in range(bas_yil, bugun_.year + 1):
        for ay in (3, 6, 9, 12):
            if (pd.Timestamp(yil, ay, 1) + pd.offsets.MonthEnd(0)).date() < bugun_:
                sonuc.append((yil, ay))
    return sonuc


def _kayitli_donemler(kod: str) -> set[str]:
    try:
        with db.baglanti().connect() as b:
            return {r[0] for r in b.execute(text("SELECT DISTINCT donem FROM temel WHERE kod = :k"),
                                             {"k": kod})}
    except Exception:
        return set()


_YAZMA_KILIDI = threading.Lock()     # paralel indirmede SQLite'a tek yazar


def kaydet(kod: str, veriler: dict[tuple[int, int], dict[str, float]]) -> int:
    satirlar = []
    for (yil, ay), kalemler in veriler.items():
        donem = (pd.Timestamp(yil, ay, 1) + pd.offsets.MonthEnd(0)).date().isoformat()
        for kalem, deger in kalemler.items():
            satirlar.append({"kod": kod, "donem": donem, "kalem": kalem, "deger": float(deger),
                             "yayin": yayin_tarihi(yil, ay).isoformat()})
    if satirlar:
        db.tablolari_olustur()
        with _YAZMA_KILIDI, db.baglanti().begin() as b:
            b.execute(text("INSERT OR REPLACE INTO temel (kod, donem, kalem, deger, yayin_tarihi) "
                           "VALUES (:kod, :donem, :kalem, :deger, :yayin)"), satirlar)
    return len(veriler)


def _hisse_guncelle(kod: str, tum: list[tuple[int, int]], son_donem_tekrar: int,
                    bekle: float) -> tuple[str, int, str | None]:
    """Tek hissenin eksik donemlerini ceker ve yazar (kendi oturumuyla; paralel calisir)."""
    var = _kayitli_donemler(kod)
    eksik = [d for d in tum if (pd.Timestamp(d[0], d[1], 1) + pd.offsets.MonthEnd(0)).date()
             .isoformat() not in var]
    eksik = sorted(set(eksik) | set(tum[-son_donem_tekrar:]))
    oturum = requests.Session()
    eklenen = 0
    for bas in range(0, len(eksik), 4):
        try:
            eklenen += kaydet(kod, malitablo_cek(kod, eksik[bas:bas + 4], oturum))
        except requests.RequestException as e:
            return kod, eklenen, type(e).__name__
        if bekle:
            time.sleep(bekle)
    return kod, eklenen, None


def temel_guncelle(kodlar: list[str] | None = None, son_donem_tekrar: int = 2) -> dict:
    """Eksik donemleri ceker; hisseler paralel islenir (config: temel.paralel). Son
    `son_donem_tekrar` donem her seferinde yeniden istenir (gec aciklanan / duzeltilen tablolar).
    Donus: hisse -> eklenen donem sayisi, hatalar."""
    from concurrent.futures import ThreadPoolExecutor

    db.tablolari_olustur()
    c = _c()
    kodlar = kodlar or hisse_kodlari()
    tum = donemler(int(c.get("baslangic_yili", 2013)))
    bekle = float(c.get("istek_arasi_sn", 0.0))
    with ThreadPoolExecutor(max_workers=max(1, int(c.get("paralel", 6)))) as havuz:
        sonuclar = list(havuz.map(lambda k: _hisse_guncelle(k, tum, son_donem_tekrar, bekle), kodlar))
    return {"donem": {k: n for k, n, _ in sonuclar},
            "hatalar": {k: h for k, _, h in sonuclar if h}}


# ---------------------------------------------------------------- turetilmis seriler

def oku(kesim: date | None = None) -> pd.DataFrame:
    try:
        with db.baglanti().connect() as b:
            df = pd.read_sql(text("SELECT kod, donem, kalem, deger, yayin_tarihi FROM temel"), b)
    except Exception:
        return pd.DataFrame(columns=["kod", "donem", "kalem", "deger", "yayin_tarihi"])
    if kesim is not None and not df.empty:
        df = df[pd.to_datetime(df["yayin_tarihi"]) < pd.Timestamp(kesim)]
    return df


def ceyreklik(kumulatif: pd.Series) -> pd.Series:
    """Yil basindan kumulatif seri (donem sonu indeksli) -> ceyreklik deger."""
    s = kumulatif.sort_index()
    onceki = s.shift(1)
    ayni_yil = (s.index.to_series().dt.year == s.index.to_series().shift(1).dt.year).to_numpy()
    ardisik = ((s.index.to_series() - s.index.to_series().shift(1)).dt.days.between(80, 100)).to_numpy()
    q = s.copy()
    q[ayni_yil & ardisik] = (s - onceki)[ayni_yil & ardisik]
    ilk_ceyrek = s.index.month == 3
    q[~ilk_ceyrek & ~(ayni_yil & ardisik)] = np.nan      # onceki ceyrek eksik: hesaplanamaz
    return q


def seriler(df_kod: pd.DataFrame) -> pd.DataFrame:
    """Tek hissenin ham kalemleri -> yayin tarihine gore indeksli temel gostergeler."""
    if df_kod.empty:
        return pd.DataFrame()
    genis = df_kod.pivot_table(index="donem", columns="kalem", values="deger", aggfunc="last")
    genis.index = pd.to_datetime(genis.index)
    genis = genis.sort_index()
    yayin = (df_kod.drop_duplicates("donem").set_index("donem")["yayin_tarihi"])
    yayin.index = pd.to_datetime(yayin.index)
    t = pd.DataFrame(index=genis.index)
    for kalem in GELIR_KALEMLERI:
        if kalem in genis:
            q = ceyreklik(genis[kalem])
            t[f"{kalem}_ttm"] = q.rolling(4, min_periods=4).sum()
    for kalem in ("ozkaynak", "odenmis_sermaye", "toplam_varlik"):
        if kalem in genis:
            t[kalem] = genis[kalem]
    if "net_kar_ttm" in t:
        onceki = t["net_kar_ttm"].shift(4).abs().replace(0.0, np.nan)
        t["kar_buyume"] = ((t["net_kar_ttm"] - t["net_kar_ttm"].shift(4)) / onceki).clip(-5, 5)
        if "ozkaynak" in t:
            t["roe"] = t["net_kar_ttm"] / t["ozkaynak"].where(t["ozkaynak"] > 0)
    if "satis_ttm" in t:
        onceki = t["satis_ttm"].shift(4).abs().replace(0.0, np.nan)
        t["satis_buyume"] = ((t["satis_ttm"] - t["satis_ttm"].shift(4)) / onceki).clip(-5, 5)
    t["donem"] = t.index
    t.index = pd.DatetimeIndex(pd.to_datetime(yayin.reindex(t.index).to_numpy()), name="tarih")
    return t.sort_index()


def tablolar(kesim: date | None = None) -> dict[str, pd.DataFrame]:
    df = oku(kesim)
    if df.empty:
        return {}
    return {kod: seriler(g) for kod, g in df.groupby("kod")}


def ozet(tablo: pd.DataFrame | None, son_fiyat: float | None) -> dict:
    """Arayuz icin son aciklanmis donemin gostergeleri (F/K, PD/DD, ROE, buyume)."""
    if tablo is None or tablo.empty:
        return {}
    s = tablo.iloc[-1]
    sermaye = s.get("odenmis_sermaye")
    piyasa = son_fiyat * sermaye if son_fiyat and sermaye and np.isfinite(sermaye) else None

    def oran(pay, payda):
        return round(float(pay / payda), 2) if pay and payda and np.isfinite(pay) and payda > 0 else None

    return {
        "donem": pd.Timestamp(s["donem"]).date().isoformat(),
        "kullanilabilir_tarih": tablo.index[-1].date().isoformat(),
        "fk": oran(piyasa, s.get("net_kar_ttm")),
        "pd_dd": oran(piyasa, s.get("ozkaynak")),
        "roe": round(float(s["roe"]), 4) if pd.notna(s.get("roe")) else None,
        "kar_buyume": round(float(s["kar_buyume"]), 4) if pd.notna(s.get("kar_buyume")) else None,
        "satis_buyume": round(float(s["satis_buyume"]), 4) if pd.notna(s.get("satis_buyume")) else None,
        "piyasa_degeri": round(float(piyasa), 0) if piyasa else None,
    }
