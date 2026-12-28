"""BIST 100 sayfasinin motoru: indir, hesapla, puanla, yayinla. SORUMLU: A.

Pilot modelden (20 hisse, momentum + deger) bagimsizdir; onun dosyalarina ve "veri" dalina dokunmaz.
Gunde uc kez calisir (.github/workflows/bist100.yml), sonucu "veri-bist100" dalina yazar; sayfa
(pages/8_BIST100.py) oradan okur.

Puan nasil olusur?
  1. Her degisken BIST 100 icinde siralanir (0-100). "Dusuk iyi" degiskenlerde sira ters cevrilir.
     Deger olculeri finans sirketleri ve digerleri icinde ayri siralanir.
  2. Ayni gruptaki degiskenlerin ortalamasi grup puanini verir.
  3. Grup puanlari config/bist100.yaml'daki SABIT agirliklarla birlesir.
  4. Sira: ust %10 Guclu AL, sonraki %10 Temkinli AL, alt %20 SAT, kalan BEKLE (pilotla ayni kural).
Degisken yonleri ve agirliklar sonuca bakilmadan yazildi; `sinav` hepsini gecmiste ayri ayri olcer.
"""

from __future__ import annotations

import io
import json
import math
import os
import sqlite3
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from mesa import gosterge
from mesa.ayarlar import CONFIG, ISTANBUL, ayarlar, bugun
from mesa.gosterge import GRUPLAR, KAYIT, PUANLANAN
from mesa.tipler import Sonuc

SUTUNLAR = ["acilis", "yuksek", "dusuk", "kapanis", "hacim"]
_YF = {"Open": "acilis", "High": "yuksek", "Low": "dusuk", "Close": "kapanis", "Volume": "hacim"}


@lru_cache(maxsize=1)
def ayar() -> dict:
    return yaml.safe_load((CONFIG / "bist100.yaml").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- evren

def evren(gun: date | None = None, resmi: list[str] | None = None) -> list[dict]:
    """O gun gecerli BIST 100 listesi: [{kod, ad, sektor}]. resmi verilirse (Borsa Istanbul
    dosyasindan) uyelik ondan, ad ve sektor config'ten alinir."""
    gun = gun or bugun()
    bilgi = {h["kod"]: h for h in ayar()["hisseler"]}
    if resmi:
        return [bilgi.get(k, {"kod": k, "ad": k, "sektor": "Diğer"}) for k in sorted(resmi)]
    degisim = ayar().get("degisiklikler") or []
    sonra_girenler = {k for d in degisim for k in d["giren"]}
    uye = set(bilgi) - sonra_girenler
    for d in sorted(degisim, key=lambda d: d["tarih"]):
        if date.fromisoformat(str(d["tarih"])) <= gun:
            uye = (uye | set(d["giren"])) - set(d["cikan"])
    return [h for h in ayar()["hisseler"] if h["kod"] in uye]


def resmi_liste_coz(metin: str) -> list[str]:
    """Borsa Istanbul endeks dosyasi (BILESEN KODU;BULTEN ADI;ENDEKS KODU;...) -> XU100 kodlari."""
    kodlar = set()
    for satir in metin.splitlines():
        a = [x.strip().strip('"') for x in satir.split(";")]
        if len(a) >= 3 and a[2] == "XU100":
            kodlar.add(a[0].split(".")[0])
    return sorted(kodlar)


def resmi_liste() -> list[str] | None:
    """Resmi listeyi indirir; tam 100 kod okunamazsa None (config listesi kullanilir)."""
    import requests

    try:
        r = requests.get(ayar()["endeks_dosyasi"], headers={"User-Agent": "Mozilla/5.0 (MESA ders projesi)"},
                         timeout=30)
        r.raise_for_status()
        kodlar = resmi_liste_coz(r.content.decode("utf-8", errors="ignore"))
    except requests.RequestException as e:
        print(f"  resmi endeks dosyasi alinamadi ({type(e).__name__}); config listesi kullaniliyor")
        return None
    if len(kodlar) != 100:
        print(f"  resmi endeks dosyasinda {len(kodlar)} kod okundu; config listesi kullaniliyor")
        return None
    return kodlar


# ---------------------------------------------------------------- dosyalar

def dizin() -> Path:
    return Path(os.getenv("MESA_BIST100", "data/bist100"))


def _yol(ad: str) -> Path:
    y = dizin() / "yayin"
    y.mkdir(parents=True, exist_ok=True)
    return y / ad


def yaz(ad: str, nesne) -> None:
    if isinstance(nesne, pd.DataFrame):
        nesne.to_parquet(_yol(ad), index=False)
    else:
        _yol(ad).write_text(json.dumps(_temiz(nesne), ensure_ascii=False, default=str), encoding="utf-8")


def _temiz(n):
    """NaN ve sonsuz JSON'da gecersizdir: None'a cevrilir."""
    if isinstance(n, dict):
        return {k: _temiz(v) for k, v in n.items()}
    if isinstance(n, (list, tuple)):
        return [_temiz(v) for v in n]
    if isinstance(n, (float, np.floating)):
        return float(n) if math.isfinite(n) else None
    return n


def oku(ad: str, varsayilan=None):
    """Yayin dosyasini once yerelden, yoksa veri-bist100 dalindan okur (.json ya da .parquet)."""
    yerel = dizin() / "yayin" / ad
    if yerel.exists():
        ham = yerel.read_bytes()
    elif os.getenv("MESA_UZAK", "1") != "0":
        try:
            with urllib.request.urlopen(f"{ayar()['yayin_url']}/{ad}", timeout=20) as r:
                ham = r.read()
        except OSError:
            return varsayilan
    else:
        return varsayilan
    try:
        return pd.read_parquet(io.BytesIO(ham)) if ad.endswith(".parquet") else json.loads(ham.decode("utf-8"))
    except Exception:
        return varsayilan


def _yerel(ad: str, varsayilan):
    """Hat icin: yalniz yerel dosya (is akisi veri dalini onceden acar)."""
    return oku(ad, varsayilan) if (dizin() / "yayin" / ad).exists() else varsayilan


# ---------------------------------------------------------------- indirme

def _duzenle(ham: pd.DataFrame, gun_ici: bool = False) -> pd.DataFrame:
    df = ham.rename(columns=_YF)
    df = df[[c for c in SUTUNLAR if c in df]].astype(float).dropna(subset=["kapanis"])
    idx = pd.DatetimeIndex(pd.to_datetime(df.index))
    if gun_ici:
        idx = (idx.tz_localize("UTC") if idx.tz is None else idx).tz_convert(ISTANBUL).tz_localize(None)
    else:
        idx = (idx.tz_localize(None) if idx.tz is not None else idx).normalize()
    df.index = pd.DatetimeIndex(idx, name="tarih")
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df[df["kapanis"] > 0]


def indir(semboller: dict[str, str], **secenek) -> dict[str, pd.DataFrame]:
    """ad -> OHLCV. 25'li paketlerle toplu iner; gelmeyenler tek tek yeniden denenir."""
    import yfinance as yf

    gun_ici = secenek.get("interval", "1d") != "1d"
    sonuc: dict[str, pd.DataFrame] = {}

    def dene(parca: dict[str, str]) -> None:
        ham = yf.download(list(parca.values()), group_by="ticker", auto_adjust=True, progress=False,
                          threads=True, **secenek)
        if ham is None or ham.empty:
            return
        for ad, s in parca.items():
            try:
                df = _duzenle(ham[s] if isinstance(ham.columns, pd.MultiIndex) else ham, gun_ici)
            except KeyError:
                continue
            if not df.empty:
                sonuc[ad] = df

    adlar = list(semboller)
    for i in range(0, len(adlar), 25):
        for deneme in range(3):
            parca = {a: semboller[a] for a in adlar[i:i + 25] if a not in sonuc}
            if not parca:
                break
            try:
                dene(parca)
            except Exception as e:
                print(f"  indirme hatasi: {type(e).__name__}")
            if any(a not in sonuc for a in parca):
                time.sleep(2 * (deneme + 1))
    return sonuc


def bugunu_ekle(gunluk: pd.DataFrame, gunici: pd.DataFrame | None) -> pd.DataFrame:
    """Gunluk veri bugunu henuz icermiyorsa, 5 dakikalik mumlardan bugunun mumunu ekler."""
    if gunici is None or gunici.empty:
        return gunluk
    gun = gunici.index[-1].normalize()
    if len(gunluk) and gunluk.index[-1] >= gun:
        return gunluk
    b = gunici[gunici.index >= gun]
    satir = pd.DataFrame({"acilis": b["acilis"].iloc[0], "yuksek": b["yuksek"].max(), "dusuk": b["dusuk"].min(),
                          "kapanis": b["kapanis"].iloc[-1], "hacim": b["hacim"].sum()},
                         index=pd.DatetimeIndex([gun], name="tarih"))
    return pd.concat([gunluk, satir])


# ---------------------------------------------------------------- gun ici para akisi

def para_akisi(gunici: pd.DataFrame | None) -> dict[str, float]:
    """5 dakikalik mumlardan net para akisi TAHMINI: fiyati artiran mumun TL hacmi giris, dusuren
    cikis sayilir. Emir defterinden (alici/satici bazinda) olculmez."""
    if gunici is None or len(gunici) < 6:
        return {}
    tl = gunici["kapanis"] * gunici["hacim"].fillna(0.0)
    gun = gunici.index.normalize()
    # Seansin ilk mumu gecelik boslukla degil kendi acilisiyla kiyaslanir.
    onceki = gunici["kapanis"].shift(1).where(gun == pd.Series(gun, index=gunici.index).shift(1), gunici["acilis"])
    yon = np.sign(gunici["kapanis"] - onceki)
    son = gun == gun[-1]
    d = {}
    if tl[son].sum() > 0:
        d["para_gun_tl"] = float((yon * tl)[son].sum())
        d["para_gun"] = d["para_gun_tl"] / float(tl[son].sum())
        d["gunici_vwap"] = float(gunici["kapanis"].iloc[-1] / (tl[son].sum() / gunici["hacim"][son].sum()) - 1)
    if tl.sum() > 0:
        d["para_5g"] = float((yon * tl).sum() / tl.sum())
    return d


# ---------------------------------------------------------------- bilanco

BILANCO = [k for k, d in KAYIT.items() if d.kaynak == "bilanco" and k != "sektor_fk"]


def bilanco_degiskenleri(t: pd.DataFrame | None, kapanis: pd.Series, pay: float | None = None) -> pd.DataFrame:
    """Mali tablo degiskenleri, her tablo KAP yasal suresi dolduktan sonra gecerli (ileriye bakis yok)."""
    from mesa.faktor import _temel_hizala, t_son

    f = pd.DataFrame(np.nan, index=kapanis.index, columns=BILANCO)
    if t is None or t.empty or (kapanis.index[-1] - pd.DatetimeIndex(t.index)[-1]).days > 240:
        # Tablo yok ya da indirme yarim kalmis: yillar onceki sermayeyle carpan hesaplanmaz
        f["piyasa_degeri"] = kapanis * pay if pay else np.nan
        return f.astype(float)
    t = t.copy()

    def al(ad):
        return t[ad] if ad in t else pd.Series(np.nan, index=t.index)

    def poz(s):
        return s.where(s > 0)

    kar, satis, faal = al("net_kar_ttm"), al("satis_ttm"), al("faaliyet_kari_ttm")
    ozk, varlik = al("ozkaynak"), al("toplam_varlik")
    t["roe"], t["roa"] = kar / poz(ozk), kar / poz(varlik)
    t["net_marj"], t["faaliyet_marj"] = kar / poz(satis), faal / poz(satis)
    t["varlik_devir"], t["kaldirac"] = satis / poz(varlik), varlik / poz(ozk)
    t["faaliyet_buyume"] = ((faal - faal.shift(4)) / faal.shift(4).abs().replace(0.0, np.nan)).clip(-5, 5)
    t["ozkaynak_buyume"] = (ozk / poz(ozk.shift(4)) - 1).clip(-5, 5)
    t["marj_degisim"] = t["net_marj"] - t["net_marj"].shift(4)
    dogrudan = ["roe", "roa", "net_marj", "faaliyet_marj", "varlik_devir", "kaldirac", "kar_buyume",
                "satis_buyume", "faaliyet_buyume", "ozkaynak_buyume", "marj_degisim"]
    for ad in dogrudan:
        f[ad] = _temel_hizala(t, ad, kapanis.index)[0]
    sermaye = t_son(t, "odenmis_sermaye") or pay
    if sermaye and sermaye > 0:
        # Duzeltilmis fiyat x guncel pay adedi = o gunun piyasa degeri (bkz. faktor.hisse_faktorleri)
        pd_ = kapanis * sermaye
        kar_, ozk_, satis_, faal_ = (_temel_hizala(t, a, kapanis.index)[0] for a in
                                     ("net_kar_ttm", "ozkaynak", "satis_ttm", "faaliyet_kari_ttm"))
        f["piyasa_degeri"] = pd_
        f["kar_getirisi"], f["defter_getirisi"] = kar_ / pd_, ozk_ / pd_
        f["satis_getirisi"], f["faaliyet_getirisi"] = satis_ / pd_, faal_ / pd_
        f["fk"], f["pd_dd"] = pd_ / poz(kar_), pd_ / poz(ozk_)
    return f.astype(float).replace([np.inf, -np.inf], np.nan)


def bilanco_gecmisi(tablolar: dict[str, pd.DataFrame], donem: int = 12) -> pd.DataFrame:
    parcalar = []
    for kod, t in tablolar.items():
        if t is None or t.empty:
            continue
        s = t.reindex(columns=["donem", "satis_ttm", "faaliyet_kari_ttm", "net_kar_ttm", "ozkaynak"]).tail(donem)
        parcalar.append(s.assign(kod=kod))
    return pd.concat(parcalar, ignore_index=True) if parcalar else pd.DataFrame()


# ---------------------------------------------------------------- Yahoo sirket bilgisi

def yahoo_ayikla(i: dict, fiyat: float | None) -> dict[str, float]:
    """Ticker.info -> degiskenler. Yahoo, tablosu doviz olan sirketlerde (THYAO, TUPRS ...) TL fiyatla
    dolar bilancoyu karistirir; bu yuzden FD/FAVOK yalniz TL raporlayanlarda alinir, F/K ve PD/DD
    hic alinmaz (Is Yatirim tablolarindan hesaplanir)."""
    def al(ad, bolen=1.0):
        v = i.get(ad)
        return float(v) / bolen if isinstance(v, (int, float)) and math.isfinite(v) else None

    d = {"brut_marj": al("grossMargins"), "cari_oran": al("currentRatio"),
         "borc_ozkaynak": al("debtToEquity", 100), "kurumsal_pay": al("heldPercentInstitutions"),
         "analist_sayisi": al("numberOfAnalystOpinions"), "tavsiye": al("recommendationMean"),
         "_pay": al("sharesOutstanding"), "_dolasim": al("floatShares")}
    if i.get("financialCurrency") == "TRY":
        d["fd_favok"] = al("enterpriseToEbitda")
        if d["fd_favok"] is not None and d["fd_favok"] <= 0:
            d["fd_favok"] = None
    temettu = al("trailingAnnualDividendRate")
    if temettu is not None and fiyat:
        d["temettu"] = temettu / fiyat
    d["_hedef"] = al("targetMeanPrice")
    if d["brut_marj"] == 0:      # Yahoo bankalarda 0 dondurur: veri yok demektir
        d["brut_marj"] = None
    return {k: v for k, v in d.items() if v is not None}


def butce(ad: str):
    """Kaynagin sure butcesi (config: sure_butcesi_dk). Donen fonksiyon sure bitince True verir; kalan
    hisseler eski degeriyle durur ve sonraki aksam tamamlanir. Is, sinirina carpip yayinsiz kalmaz."""
    son = time.monotonic() + 60 * float(ayar()["sure_butcesi_dk"][ad])
    return lambda: time.monotonic() > son


def bilanco_guncelle(kodlar: list[str], temel) -> None:
    """Eksigi olan hisseler once; butce bitene kadar parca parca (her parca veritabanina yazilir).
    Baglanti hatasi alan hisse sona eklenip bir kez daha denenir."""
    bitti, n, hatali = butce("bilanco"), 0, set()
    sira = sorted(kodlar, key=lambda k: len(temel._kayitli_donemler(k)))
    while sira and not bitti():
        parca, sira = sira[:18], sira[18:]
        r = temel.temel_guncelle(parca, son_donem_tekrar=1)
        n += sum(r["donem"].values())
        sira += [k for k in r["hatalar"] if k not in hatali]
        hatali = (hatali | set(r["hatalar"])) - (set(parca) - set(r["hatalar"]))
    print(f"  bilanco: {n} hisse-donem; islenmeyen {len(sira)}, hatali {sorted(hatali)}")


def yahoo_bilgi(kodlar: list[str], fiyatlar: dict[str, float], eski: dict) -> dict:
    import yfinance as yf

    bitti = butce("yahoo")

    def tek(kod):
        for deneme in range(2):
            if bitti():
                break
            try:
                bilgi = yf.Ticker(f"{kod}.IS").info or {}
                d = yahoo_ayikla(bilgi, fiyatlar.get(kod))
                if d:
                    return kod, d
            except Exception:
                time.sleep(3 * (deneme + 1))
        return kod, None

    with ThreadPoolExecutor(max_workers=4) as havuz:
        yeni = {k: d for k, d in havuz.map(tek, kodlar) if d}
    print(f"  Yahoo sirket bilgisi: {len(yeni)}/{len(kodlar)}")
    return {**eski, **yeni}


# ---------------------------------------------------------------- haber

def haberleri_siniflandir(basliklar: list[dict], zincir) -> list:
    """Yapay zeka yalniz en yeni basliklara bakar (ucretsiz kotalar pilotla ortaktir), kalani sozluk
    siniflandirir. Iki kez cevap vermeyen servis bu calismada bir daha denenmez."""
    from collections import Counter

    from mesa import llm

    boy, bitti = int(llm.ayar().get("paket_boyu", 20)), butce("haber")
    sinir, hatalar, sonuc = int(ayar()["yapay_zeka_baslik"]), Counter(), []
    for i in range(0, min(sinir, len(basliklar)), boy):
        if bitti():
            break
        zincir.gunluk.hata.clear()
        sonuc += zincir.siniflandir(basliklar[i:min(i + boy, sinir)])
        hatalar.update(zincir.gunluk.hata.keys())
        zincir.sira = [a for a in zincir.sira if hatalar[a] < 2]
    return sonuc + [llm.sozluk_siniflandir(b["baslik"]) for b in basliklar[len(sonuc):]]


def haberleri_topla(hisseler: list[dict], eski: pd.DataFrame, zincir=None, gun: int = 10) -> pd.DataFrame:
    """Her hisse icin Google News basliklari; yalniz yeni basliklar siniflandirilir."""
    import requests
    from urllib.parse import quote

    from mesa import haber, llm

    adres = haber._ayar()["kaynaklar"]["google_news"]["adres"]
    sinir = datetime.now(tz=ISTANBUL) - timedelta(days=gun)

    def cek(h):
        adlar = haber._ayar().get("arama_adlari", {}).get(h["kod"]) or [h["ad"]]
        sorgu = "(" + " OR ".join(f'"{a}"' for a in adlar) + f") when:{gun}d"
        try:
            r = requests.get(adres.format(sorgu=quote(sorgu)), headers=haber.UA, timeout=30)
            r.raise_for_status()
        except requests.RequestException:
            return []
        return [{"kod": h["kod"], "ad": h["ad"], "baslik": o["baslik"], "kaynak": o["kaynak"], "url": o["url"],
                 "zaman": o["yayin_zamani"].astimezone(ISTANBUL).isoformat(timespec="minutes")}
                for o in haber.rss_coz(r.text)[:20] if o["yayin_zamani"] >= sinir]

    with ThreadPoolExecutor(max_workers=6) as havuz:
        ham = [o for parca in havuz.map(cek, hisseler) for o in parca]
    sutun = ["kod", "zaman", "baslik", "kaynak", "url", "yon", "siddet", "olay", "ilgili", "saglayici"]
    eski = eski if eski is not None and not eski.empty else pd.DataFrame(columns=sutun)
    var = set(zip(eski["kod"], eski["baslik"]))
    yeni = list({(o["kod"], o["baslik"]): o for o in ham if (o["kod"], o["baslik"]) not in var}.values())
    yeni.sort(key=lambda o: o["zaman"], reverse=True)
    if yeni:
        for o, s in zip(yeni, haberleri_siniflandir(yeni, zincir or llm.Zincir())):
            o.update(yon=s.yon, siddet=s.siddet, olay=s.olay, ilgili=bool(s.ilgili), saglayici=s.saglayici)
        parca = pd.DataFrame(yeni)[sutun]
        eski = parca if eski.empty else pd.concat([eski, parca], ignore_index=True)
    eski = eski[eski["zaman"] >= sinir.isoformat()]
    print(f"  haber: {len(ham)} baslik, {len(yeni)} yeni")
    return eski.sort_values("zaman", ascending=False).reset_index(drop=True)


def haber_degiskenleri(h: pd.DataFrame, simdi: datetime | None = None) -> pd.DataFrame:
    """kod -> haber_skoru, haber_sayisi, haber_degisim (son 7 gun, siddet agirlikli)."""
    if h is None or h.empty:
        return pd.DataFrame(columns=["haber_skoru", "haber_sayisi", "haber_degisim"])
    simdi = pd.Timestamp(simdi or datetime.now(tz=ISTANBUL))
    h = h[h["ilgili"].astype(bool)].copy()
    h["yas"] = (simdi - pd.to_datetime(h["zaman"], utc=True)).dt.total_seconds() / 86400
    h = h[h["yas"] <= 7]

    def tek(g):
        def ort(x):
            return float((x["yon"] * x["siddet"]).sum() / x["siddet"].sum()) if len(x) and x["siddet"].sum() else np.nan
        yakin, uzak = ort(g[g["yas"] <= 3]), ort(g[g["yas"] > 3])
        return pd.Series({"haber_skoru": ort(g), "haber_sayisi": float(len(g)), "haber_degisim": yakin - uzak})

    return pd.DataFrame({k: tek(g) for k, g in h.groupby("kod")}).T


# ---------------------------------------------------------------- puan

def yuzdelikler(tablo: pd.DataFrame, finans: pd.Series) -> pd.DataFrame:
    """Puanlanan her degisken icin 0-100 sira; 100 her zaman 'iyi' yondur."""
    q = pd.DataFrame(index=tablo.index)
    for ad in PUANLANAN:
        if ad not in tablo:
            continue
        s = pd.to_numeric(tablo[ad], errors="coerce")
        if s.notna().sum() < 10 or s.nunique() < 2:
            continue
        if KAYIT[ad].grup == "deger":
            r = s.groupby(finans.reindex(s.index)).rank(pct=True)
            r = r.where(s.groupby(finans.reindex(s.index)).transform("count") >= 5)
            n = s.groupby(finans.reindex(s.index)).transform("count")
        else:
            r, n = s.rank(pct=True), s.count()
        r = (r - 0.5 / n) * 100          # sira ortasi: en iyi ve en kotu simetrik
        q[ad] = r if KAYIT[ad].yon > 0 else 100 - r
    return q


def grup_puanlari(q: pd.DataFrame) -> pd.DataFrame:
    """Grup puani = dolu degiskenlerin ortalamasi. Degiskenlerin en az ucte biri dolu olmali."""
    g = pd.DataFrame(index=q.index)
    for grup in GRUPLAR:
        s = [c for c in q if KAYIT[c].grup == grup]
        if s:
            g[grup] = q[s].mean(axis=1).where(q[s].notna().sum(axis=1) >= max(1, math.ceil(len(s) / 3)))
        else:
            g[grup] = np.nan
    return g


def birlestir(g: pd.DataFrame, agirlik: dict[str, float] | None = None, en_az: int | None = None) -> pd.Series:
    """Grup puanlarinin agirlikli ortalamasi. Bos grubun agirligi digerlerine dagilir."""
    w = pd.Series(agirlik or ayar()["grup_agirliklari"], dtype=float).reindex(g.columns).fillna(0.0)
    dolu = g.notna()
    payda = (dolu * w).sum(axis=1)
    puan = (g.fillna(0.0) * w).sum(axis=1) / payda.where(payda > 0)
    en_az = int(ayar()["en_az_grup"]) if en_az is None else en_az
    return puan.where(dolu.sum(axis=1) >= en_az)


def karar_ver(puan: pd.Series) -> pd.Series:
    """Ust %10 Guclu AL, sonraki %10 Temkinli AL, alt %20 SAT; puani olmayan bos kalir."""
    from mesa.faktor import AL_ORAN, GUCLU_ORAN

    y = puan.rank(pct=True, method="first")
    k = pd.Series(Sonuc.BEKLE.value, index=puan.index, dtype=object)
    k[y > 1 - AL_ORAN] = Sonuc.TEMKINLI_AL.value
    k[y > 1 - GUCLU_ORAN] = Sonuc.GUCLU_AL.value
    k[y <= AL_ORAN] = Sonuc.SAT.value
    return k.where(puan.notna(), "Veri yetersiz")


# ---------------------------------------------------------------- piyasa gorunumu

def genislik(panel: dict[str, pd.DataFrame], fiyat: dict[str, pd.DataFrame], gun: int = 250) -> pd.DataFrame:
    """Piyasa genisligi: gunluk olarak ortalamalarin ustundeki hisse payi, yukselen payi, zirve/dip."""
    def tablo(ad):
        return pd.DataFrame({k: f[ad] for k, f in panel.items()}).tail(gun)

    def pay(kosul, dolu):
        return kosul.where(dolu).sum(axis=1) / dolu.sum(axis=1).where(lambda s: s >= 20)

    s50, s200, g1, z, d = (tablo(a) for a in ("sma50_fark", "sma200_fark", "getiri_1g", "zirve_uzaklik", "dip_uzaklik"))
    sonuc = pd.DataFrame({
        "sma50_ustu": pay(s50 > 0, s50.notna()), "sma200_ustu": pay(s200 > 0, s200.notna()),
        "yukselen": pay(g1 > 0, g1.notna()), "zirvede": pay(z >= -0.02, z.notna()),
        "dipte": pay(d <= 0.02, d.notna()), "ort_rsi": tablo("rsi14").mean(axis=1)})
    return sonuc.dropna(how="all").rename_axis("tarih").reset_index()


def nabiz(gen: pd.DataFrame, piyasa: dict[str, pd.Series]) -> dict:
    """Piyasa nabzi 0 (korku) - 100 (acgozluluk): alti bilesenin esit ortalamasi."""
    if gen.empty:
        return {}
    s = gen.iloc[-1]
    b: dict[str, float] = {"50 gün üstü": s["sma50_ustu"] * 100,
                           "200 gün üstü": s["sma200_ustu"] * 100,
                           "Zirve / dip": 50 + 50 * (s["zirvede"] - s["dipte"]) / max(s["zirvede"] + s["dipte"], 0.05),
                           "RSI": float(np.clip((s["ort_rsi"] - 30) / 40 * 100, 0, 100))}
    x = piyasa.get("XU100")
    if x is not None and len(x) > 260:
        fark = (x / x.rolling(125).mean() - 1).dropna().tail(252)
        b["Endeks eğilimi"] = float(fark.rank(pct=True).iloc[-1] * 100)
    v = piyasa.get("VIX")
    if v is not None and len(v) > 60:
        b["VIX (ters)"] = float(100 - v.tail(252).rank(pct=True).iloc[-1] * 100)
    b = {k: float(v) for k, v in b.items() if np.isfinite(v)}
    deger = float(np.mean(list(b.values())))
    ad = ("aşırı korku" if deger < 20 else "korku" if deger < 40 else "nötr" if deger < 60
          else "açgözlülük" if deger < 80 else "aşırı açgözlülük")
    return {"deger": round(deger, 1), "ad": ad, "bilesenler": {k: round(v, 1) for k, v in b.items()}}


def piyasa_kartlari(piyasa: dict[str, pd.Series]) -> list[dict]:
    kartlar = []
    for ad, (_, baslik) in ayar()["piyasa"].items():
        s = piyasa.get(ad)
        if s is None or len(s) < 2:
            continue
        def d(n):
            return float(s.iloc[-1] / s.iloc[-1 - n] - 1) if len(s) > n else None
        kartlar.append({"kod": ad, "ad": baslik, "son": float(s.iloc[-1]), "gun": s.index[-1].date().isoformat(),
                        "g1": d(1), "g5": d(5), "a1": d(21), "y1": d(252)})
    return kartlar


def makro_oku() -> dict:
    """Pilot hattin EVDS tablosundan son politika faizi ve TUFE (dosya yoksa bos)."""
    yol = dizin() / "pilot.db"
    if not yol.exists():
        return {}
    try:
        with sqlite3.connect(yol) as b:
            satir = b.execute("SELECT seri, deger, MAX(tarih) FROM makro WHERE yayin_tarihi <= ? GROUP BY seri",
                              (bugun().isoformat(),)).fetchall()
    except sqlite3.Error:
        return {}
    return {s: {"deger": float(d), "tarih": t} for s, d, t in satir if d is not None}


# ---------------------------------------------------------------- gecmis sinavi

def bh_q(p: list[float]) -> list[float]:
    """Benjamini-Hochberg duzeltilmis p degerleri."""
    a = np.asarray(p, float)
    sira = np.argsort(a)
    q = np.minimum.accumulate((a[sira] * len(a) / np.arange(1, len(a) + 1))[::-1])[::-1]
    sonuc = np.empty(len(a))
    sonuc[sira] = np.minimum(q, 1.0)
    return sonuc.tolist()


def sinav(paneller: dict[str, pd.DataFrame], fiyat: dict[str, pd.DataFrame], piyasa: dict[str, pd.Series],
          finans: pd.Series) -> tuple[dict, pd.DataFrame]:
    """Aylik gecmis sinavi: her ay basinda onceki gunun verisiyle puanlar kurulur, sonraki ay olculur.
    Yalniz gecmisi olan gruplar girer (haber, analist, sahiplik ve Yahoo degiskenlerinin gecmisi yok).
    Pilotun hold-out donemine burada da dokunulmaz."""
    from scipy import stats

    from mesa import faktor

    kesim = pd.Timestamp(str(ayarlar()["veri"]["holdout_baslangic"]))
    maliyet = float(ayarlar()["backtest"]["maliyet"])
    k = pd.DataFrame({a: f["kapanis"] for a, f in fiyat.items()}).sort_index()
    k = k[k.index < kesim]
    k = k[k.notna().sum(axis=1) >= 0.5 * k.notna().sum(axis=1).rolling(60, min_periods=1).max()].ffill(limit=5)
    ay = faktor._ay_basi_gunleri(k.index)
    onceki = {t: k.index[k.index.get_loc(t) - 1] for t in ay if k.index.get_loc(t) > 252}
    gunler = pd.DatetimeIndex(sorted(onceki.values()))
    ornek = {a: p.reindex(p.index.union(gunler)).ffill(limit=5).reindex(gunler) for a, p in paneller.items()}
    skorlar, ic = [], {}
    sonraki = dict(zip(ay[:-1], ay[1:]))
    for t0, g0 in onceki.items():
        kesit = pd.DataFrame({a: p.loc[g0] for a, p in ornek.items()}).T.dropna(how="all")
        if len(kesit) < 20:
            continue
        q = yuzdelikler(kesit, finans)
        s = birlestir(grup_puanlari(q), en_az=3).dropna()
        skorlar.append(pd.DataFrame({"tarih": g0, "kod": s.index, "skor": s.to_numpy()}))
        if t0 in sonraki:
            y = (k.loc[sonraki[t0]] / k.loc[t0] - 1).reindex(q.index)
            for ad in q:
                ort = pd.concat([q[ad], y], axis=1).dropna()
                if len(ort) >= 15 and ort.iloc[:, 0].nunique() > 1:
                    ic.setdefault(ad, []).append(ort.iloc[:, 0].rank().corr(ort.iloc[:, 1].rank()))
    if not skorlar:
        return {}, pd.DataFrame()
    skor = pd.concat(skorlar).set_index(["tarih", "kod"])["skor"]
    aylik = faktor.aylik_sinav(skor, k, pd.DataFrame({a: piyasa[a] for a in ("XU100", "USDTRY") if a in piyasa}),
                               str(gunler[0].date()), (kesim - pd.Timedelta(days=1)).date().isoformat(), maliyet)
    satir = []
    for ad, v in ic.items():
        v = pd.Series(v, dtype=float).dropna()
        if len(v) < 24 or not v.std():
            continue
        t = float(v.mean() / (v.std(ddof=1) / math.sqrt(len(v))))
        satir.append({"degisken": ad, "ay": int(len(v)), "ort_ic": float(v.mean()), "t": t,
                      "isabet": float((v > 0).mean()), "p": float(2 * stats.t.sf(abs(t), len(v) - 1))})
    for s, q in zip(satir, bh_q([s["p"] for s in satir])):
        s["q"] = q
        s["karar"] = ("destekleniyor" if q <= 0.05 and s["ort_ic"] > 0 else "ters yönde" if q <= 0.05
                      else "kanıt yok")
    rapor = {"tarih": bugun().isoformat(), "imza": sinav_imzasi(), "maliyet": maliyet,
             "ozet": faktor.ozet(aylik), "degiskenler": sorted(satir, key=lambda s: -s["t"]),
             "hisse_sayisi": int(skor.groupby(level="tarih").size().median())}
    return rapor, aylik


def sinav_imzasi() -> str:
    """Puanlama degisirse sinav yenilensin: degisken yonleri + agirliklar."""
    import hashlib

    ham = json.dumps([sorted((k, d.grup, d.yon) for k, d in KAYIT.items()), ayar()["grup_agirliklari"]])
    return hashlib.sha256(ham.encode()).hexdigest()[:12]


# ---------------------------------------------------------------- hat

def calistir(dilim: str | None = None, agir: bool | None = None) -> dict:
    """Bir guncelleme. dilim: sabah | ogle | aksam. agir: gunde bir kez cekilen kaynaklar da insin mi
    (varsayilan: aksam, ya da eski kopyalari yoksa)."""
    from mesa import bist100_takvim, sahiplik, sinyal, temel, veri

    os.environ["MESA_DB"] = str(dizin() / "mesa.db")
    dizin().mkdir(parents=True, exist_ok=True)
    simdi = datetime.now(tz=ISTANBUL)
    meta = _yerel("meta.json", {}) or {}
    dilim_gunu, varsayilan = bist100_takvim.son_yayin_dilimi(simdi)
    dilim = dilim or varsayilan
    agir = (dilim == "aksam" or not (dizin() / "yayin" / "tablo.parquet").exists()) if agir is None else agir
    uyarilar: list[str] = []

    resmi = resmi_liste()
    hisseler = evren(resmi=resmi)
    bilgi = {h["kod"]: h for h in hisseler}
    kodlar = list(bilgi)
    config_kod = {h["kod"] for h in evren()}
    if resmi and set(resmi) != config_kod:
        uyarilar.append("Resmi endeks listesi config'ten farklı: " + ", ".join(sorted(set(resmi) ^ config_kod)))
    finans = pd.Series({k: h["sektor"] in ayar()["finans_sektorleri"] for k, h in bilgi.items()})
    print(f"BIST 100 · {dilim} · {len(kodlar)} hisse · liste: {'Borsa Istanbul' if resmi else 'config'}")

    # 1. Fiyatlar (her seferinde bastan: bolunme ve temettu duzeltmeleri kendiliginden dogru gelir)
    fiyat = indir({k: f"{k}.IS" for k in kodlar}, start=ayar()["gecmis_baslangic"])
    kapsam = len(fiyat) / len(kodlar)
    if kapsam < float(ayar()["en_az_kapsam"]):
        raise RuntimeError(f"Yalniz {len(fiyat)}/{len(kodlar)} hissenin fiyati indi; onceki yayin korunuyor")
    gunici = indir({k: f"{k}.IS" for k in fiyat}, period="5d", interval="5m")
    fiyat = {k: bugunu_ekle(f, gunici.get(k)) for k, f in fiyat.items()}
    piyasa_ohlc = indir({a: s[0] for a, s in ayar()["piyasa"].items()}, start=ayar()["gecmis_baslangic"])
    piyasa = {a: f["kapanis"] for a, f in piyasa_ohlc.items()}
    son_gun = max(f.index[-1] for f in fiyat.values())
    eksik = sorted(set(kodlar) - set(fiyat))
    if eksik:
        uyarilar.append("Fiyatı alınamayan: " + ", ".join(eksik))
    print(f"  fiyat {len(fiyat)}, gun ici {len(gunici)}, piyasa {len(piyasa)}, son gun {son_gun.date()}")

    # 2. Gunluk kaynaklar
    sahip = _yerel("sahiplik.json", {}) or {}
    yahoo = _yerel("yahoo.json", {}) or {}
    son_fiyat = {k: float(f["kapanis"].iloc[-1]) for k, f in fiyat.items()}
    if agir:
        try:
            bilanco_guncelle(list(fiyat), temel)
        except Exception as e:
            uyarilar.append(f"Bilanço güncellenemedi ({type(e).__name__})")
        yahoo = yahoo_bilgi(list(fiyat), son_fiyat, yahoo)
        yaz("yahoo.json", yahoo)
    if (ayar().get("sahiplik") or {}).get("acik", True):
        sahip = sahiplik_guncelle(sahip, list(fiyat), agir, uyarilar, sahiplik)
        yaz("sahiplik.json", sahip)
    try:
        haberler = haberleri_topla([bilgi[k] for k in fiyat], _yerel("haberler.parquet", pd.DataFrame()))
        yaz("haberler.parquet", haberler)
    except Exception as e:
        uyarilar.append(f"Haberler güncellenemedi ({type(e).__name__})")
        haberler = _yerel("haberler.parquet", pd.DataFrame())

    # 3. Degiskenler
    tablolar = temel.tablolar()
    paneller, satir = {}, {}
    for kod, f in fiyat.items():
        g = gosterge.hesapla(f, piyasa)
        b = bilanco_degiskenleri(tablolar.get(kod), f["kapanis"], (yahoo.get(kod) or {}).get("_pay"))
        paneller[kod] = pd.concat([g, b], axis=1)
        s = paneller[kod].iloc[-1].to_dict()
        s.update(para_akisi(gunici.get(kod)))
        y = yahoo.get(kod) or {}
        s.update({a: v for a, v in y.items() if a in KAYIT})
        if y.get("_hedef"):
            s["hedef_potansiyel"] = y["_hedef"] / son_fiyat[kod] - 1
        s.update({a: v for a, v in (sahip.get("oranlar", {}).get(kod) or {}).items() if a in KAYIT})
        ort = sahip.get("ortaklar", {}).get(kod) or []
        adli = [o["pay"] for o in ort if o["ad"].strip().lower() not in ("diğer", "diger", "halka açık", "halka acik")]
        if adli:
            s["ana_ortak"] = max(adli)
        if kod in sahip.get("kap", {}):
            turler = [x["tur"] for x in sahip["kap"][kod]]
            s["kap_geri_alim"], s["kap_islem"] = float(turler.count("geri_alim")), float(turler.count("islem"))
        dolasim = y.get("_dolasim") or ((y.get("_pay") or 0) * s.get("halka_acik", 0) if s.get("halka_acik") else None)
        if dolasim:
            s["devir"] = float(f["hacim"].tail(20).mean() / dolasim)
        s["fiyat"], s["son_gun"] = son_fiyat[kod], f.index[-1].date().isoformat()
        s["olaylar"] = json.dumps(gosterge.olaylar(f, g), ensure_ascii=False)
        s["seviyeler"] = json.dumps(gosterge.seviyeler(f))
        satir[kod] = s
    tablo = pd.DataFrame(satir).T.infer_objects()
    tablo = tablo.join(haber_degiskenleri(haberler)).copy()
    tablo["ad"] = [bilgi[k]["ad"] for k in tablo.index]
    tablo["sektor"] = [bilgi[k]["sektor"] for k in tablo.index]
    tablo = pd.concat([tablo.drop(columns=list(KAYIT), errors="ignore"),
                       tablo.reindex(columns=list(KAYIT)).apply(pd.to_numeric, errors="coerce")], axis=1)
    ortanca = tablo.groupby("sektor")["fk"].transform("median")
    tablo["sektor_fk"] = (tablo["fk"] / ortanca - 1).where(tablo.groupby("sektor")["fk"].transform("count") >= 3)

    # 4. Puan ve karar
    q = yuzdelikler(tablo, finans)
    g = grup_puanlari(q)
    puan = birlestir(g)
    tablo["puan"] = puan.round(2)
    tablo["karar"] = karar_ver(puan)
    rejim = sinyal.rejim_nedeni(pd.DataFrame(piyasa).sort_index(), son_gun.date())
    if rejim:
        tablo.loc[puan.notna(), "karar"] = Sonuc.DEVRE_DISI.value
    tablo = tablo.join(g.add_prefix("g_").round(2)).join(q.add_prefix("q_").round(1))
    gecmis = _yerel("puan_gecmisi.parquet", pd.DataFrame(columns=["tarih", "kod", "puan", "karar", "fiyat"]))
    gun = son_gun.date().isoformat()
    once = gecmis[gecmis["tarih"] < gun]
    if len(once):
        son = once[once["tarih"] == once["tarih"].max()].set_index("kod")
        tablo["puan_degisim"] = (tablo["puan"] - son["puan"].reindex(tablo.index)).round(2)
        tablo["onceki_karar"] = son["karar"].reindex(tablo.index)
    else:
        tablo["puan_degisim"], tablo["onceki_karar"] = np.nan, None
    kayit = tablo[["puan", "karar", "fiyat"]].rename_axis("kod").reset_index().assign(tarih=gun)
    kayit["fiyat"] = kayit["fiyat"].astype(float)
    gecmis = pd.concat([x for x in (gecmis[gecmis["tarih"] != gun], kayit[list(gecmis.columns)]) if len(x)],
                       ignore_index=True)
    yaz("puan_gecmisi.parquet", gecmis)
    yaz("tablo.parquet", tablo.rename_axis("kod").reset_index())

    # 5. Grafik verisi
    n = int(ayar()["yayin_gun"])
    yaz("mumlar.parquet", _uzun(fiyat, n))
    yaz("gunici.parquet", _uzun(gunici, 600))
    kapanis = pd.DataFrame(piyasa).sort_index().tail(n + 30)
    yaz("piyasa.parquet", kapanis.rename_axis("tarih").reset_index())
    gen = genislik(paneller, fiyat)
    yaz("genislik.parquet", gen)
    yaz("bilanco.parquet", bilanco_gecmisi(tablolar))

    # 6. Gecmis sinavi (ayda bir ya da puanlama degisince; yalniz bilanco indirilen calismada)
    rapor = _yerel("sinav.json", {}) or {}
    eskidi = not rapor or (bugun() - date.fromisoformat(rapor["tarih"])).days >= int(ayar()["sinav_yenileme_gun"])
    if agir and (eskidi or rapor.get("imza") != sinav_imzasi()):
        rapor, aylik = sinav(paneller, fiyat, piyasa, finans)
        if rapor:
            yaz("sinav.json", rapor)
            yaz("sinav_aylik.parquet", aylik)
            print(f"  sinav: {len(aylik)} ay, {len(rapor['degiskenler'])} degisken")

    dilimler = {**(meta.get("dilimler") or {}), dilim: dilim_gunu.isoformat()}
    zaman = max((x.index[-1] for x in gunici.values()), default=None)
    meta = {"guncelleme": simdi.isoformat(timespec="minutes"), "dilim": dilim, "dilimler": dilimler,
            "son_gun": gun, "fiyat_zamani": zaman.isoformat(timespec="minutes") if zaman is not None else None,
            "yarim_gun": bool(son_gun.date() == simdi.date() and not veri.gun_kapandi()),
            "hisse": len(tablo), "puanlanan": int(puan.notna().sum()), "eksik": eksik, "rejim": rejim,
            "liste_kaynagi": "Borsa İstanbul" if resmi else "duyurulan liste", "uyarilar": uyarilar,
            "agirliklar": ayar()["grup_agirliklari"], "nabiz": nabiz(gen, piyasa),
            "piyasa": piyasa_kartlari(piyasa), "makro": makro_oku(),
            "doluluk": {a: int(tablo[a].notna().sum()) for a in KAYIT},
            "sahiplik_tarihi": sahip.get("oran_tarihi")}
    yaz("meta.json", meta)
    return meta


def sahiplik_guncelle(sahip: dict, kodlar: list[str], agir: bool, uyarilar: list[str], kaynak) -> dict:
    """Yabanci payi her calismada; ortaklik yapisi haftada bir; KAP bildirimleri gunde bir."""
    import requests

    sahip = {"oranlar": {}, "ortaklar": {}, "kap": {}, "gecmis": {}, **sahip}
    hatalar = (requests.RequestException, ValueError, KeyError)
    try:
        oran = kaynak.yabanci_oranlari()
        oran = {k: oran[k] for k in kodlar if k in oran}
        if len(oran) >= 50:
            gun = bugun().isoformat()
            sahip["oranlar"], sahip["oran_tarihi"] = oran, gun
            for k, d in oran.items():
                if "yabanci_oran" in d:
                    seri = {**sahip["gecmis"].get(k, {}), gun: round(d["yabanci_oran"], 5)}
                    sahip["gecmis"][k] = dict(sorted(seri.items())[-260:])
            birim = kaynak.birim_denetle(sahip["gecmis"], oran, gun)
            if birim:
                uyarilar.append(birim)
        else:
            uyarilar.append(f"Yabancı payı yalnız {len(oran)} hisse için okundu; eski değerler duruyor")
    except hatalar as e:
        uyarilar.append(f"Yabancı payı güncellenemedi ({type(e).__name__})")
    if not agir:
        return sahip
    c = ayar()["sahiplik"]
    oturum = requests.Session()
    eski = sahip.get("ortaklik_tarihi")
    if not eski or (bugun() - date.fromisoformat(eski)).days >= int(c["ortaklik_yenileme_gun"]) \
            or set(kodlar) - set(sahip["ortaklar"]):
        hata, bitti = 0, butce("ortaklik")
        for k in sorted(kodlar, key=lambda k: k in sahip["ortaklar"]):      # eksik olanlar once
            if bitti():
                break
            try:
                o = kaynak.ortaklar(k, oturum)
                if o:
                    sahip["ortaklar"][k] = o
            except hatalar:
                hata += 1
                if hata >= 8:
                    break
            time.sleep(0.3)
        if sahip["ortaklar"]:
            sahip["ortaklik_tarihi"] = bugun().isoformat()
        print(f"  ortaklik yapisi: {len(sahip['ortaklar'])} hisse, {hata} hata")
    try:
        uyeler = kaynak.kap_uyeleri(oturum)
        hata, yeni, bitti = 0, {}, butce("kap")
        for k in sorted(kodlar, key=lambda k: k in sahip["kap"]):
            if bitti():
                break
            if k not in uyeler:
                continue
            try:
                yeni[k] = kaynak.kap_bildirimleri(uyeler[k], int(c["kap_gun"]), oturum)
            except hatalar:
                hata += 1
                if hata >= 8:
                    break
            time.sleep(0.3)
        sahip["kap"] = {**sahip["kap"], **yeni}
        if yeni:
            sahip["kap_tarihi"] = bugun().isoformat()
        print(f"  KAP: {len(yeni)} hisse, {sum(map(len, yeni.values()))} bildirim, {hata} hata")
    except hatalar as e:
        uyarilar.append(f"KAP bildirimleri güncellenemedi ({type(e).__name__})")
    return sahip


def _uzun(d: dict[str, pd.DataFrame], n: int) -> pd.DataFrame:
    if not d:
        return pd.DataFrame(columns=["tarih", *SUTUNLAR, "kod"])
    p = pd.concat([f.tail(n).rename_axis("tarih").reset_index().assign(kod=k) for k, f in d.items()], ignore_index=True)
    p[SUTUNLAR] = p[SUTUNLAR].astype("float32")
    p["kod"] = p["kod"].astype("category")
    return p
