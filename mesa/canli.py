"""Seans ici guncelleme: 15 dk gecikmeli fiyatla "on sinyal". SORUMLU: A.

BIST verisi ucretsiz kaynaklarda (Yahoo Finance dahil) en az 15 dakika gecikmelidir; gercek
zamanli BIST verisi Borsa Istanbul lisansina tabidir. Bu modul seans boyunca (iş akisi her 30 dk)
hisse ve surucu serilerinin gun ici son fiyatini ceker, bugunun GECICI cubugunu gecmise ekler ve
mevcut agirliklarla on sinyal uretir.

Kurallar:
  * Gecici cubuk veritabanina YAZILMAZ; resmi gunluk veri ve sinyal gunlugu yalniz kapanistan
    sonra (veri.yml) guncellenir. On sinyal kapanista degisebilir.
  * Agirliklar ve karneler degismez (degerlendirme ayda bir, yalniz gecmis veriyle yapilir).
  * Haberler yalniz anahtarsiz kaynaklardan (Google News + RSS) yenilenir; anahtarli haber
    API'lerinin gunluk kotasi gunluk hatta kalir.
"""

from __future__ import annotations

from datetime import datetime, time as saat

import numpy as np
import pandas as pd

from mesa import yayin
from mesa.ayarlar import ISTANBUL, hisse_kodlari, tum_piyasa_serileri

GECMIS_GUN = 900            # ozellik pencereleri (252 + 252) icin yeterli gecmis
SEANS = (saat(10, 0), saat(18, 10))


def seans_acik_mi(an: datetime | None = None) -> bool:
    an = (an or datetime.now(tz=ISTANBUL)).astimezone(ISTANBUL)
    return an.weekday() < 5 and SEANS[0] <= an.time() <= SEANS[1]


def gun_ici_ozet(df: pd.DataFrame, gun: pd.Timestamp) -> dict | None:
    """Gun ici cubuklar (Open/High/Low/Close/Volume) -> o gunun gecici gunluk cubugu."""
    if df is None or df.empty:
        return None
    df = df.dropna(subset=["Close"])
    idx = pd.to_datetime(df.index)
    if idx.tz is None:
        idx = idx.tz_localize("UTC")
    yerel = idx.tz_convert(ISTANBUL)
    bugunku = df[np.asarray([d == gun.date() for d in yerel.date])]
    if bugunku.empty:
        return None
    zaman = pd.to_datetime(bugunku.index[-1])
    if zaman.tzinfo is None:
        zaman = zaman.tz_localize("UTC")
    zaman = zaman.tz_convert(ISTANBUL)
    return {"acilis": float(bugunku["Open"].iloc[0]), "yuksek": float(bugunku["High"].max()),
            "dusuk": float(bugunku["Low"].min()), "kapanis": float(bugunku["Close"].iloc[-1]),
            "hacim": float(bugunku["Volume"].fillna(0).sum()) if "Volume" in bugunku else np.nan,
            "zaman": zaman.isoformat()}


def gun_ici_cek(yahoo_kodlari: dict[str, str], gun: pd.Timestamp) -> dict[str, dict]:
    """ad -> gecici cubuk. Tek toplu istek; eksik sembol sessizce atlanir."""
    import yfinance as yf

    ters = {v: k for k, v in yahoo_kodlari.items()}
    ham = yf.download(list(ters), period="2d", interval="5m", group_by="ticker",
                      auto_adjust=True, progress=False, threads=True)
    sonuc = {}
    if ham is None or ham.empty:
        return sonuc
    for yk, ad in ters.items():
        try:
            parca = ham[yk] if isinstance(ham.columns, pd.MultiIndex) else ham
        except KeyError:
            continue
        ozet = gun_ici_ozet(parca, gun)
        if ozet:
            sonuc[ad] = ozet
    return sonuc


def gecici_ekle(gecmis: pd.DataFrame, cubuk: dict | None, gun: pd.Timestamp) -> pd.DataFrame:
    """Bugunun gecici cubugunu gecmise ekler (varsa degistirir). Gecmis degismez."""
    if cubuk is None:
        return gecmis
    satir = pd.DataFrame([{k: cubuk[k] for k in ("acilis", "yuksek", "dusuk", "kapanis", "hacim")}],
                         index=pd.DatetimeIndex([gun.normalize()], name="tarih"))
    taban = gecmis[gecmis.index < gun.normalize()] if gecmis is not None else pd.DataFrame()
    return pd.concat([taban, satir]).iloc[-GECMIS_GUN:]


def canli_calistir(haber_yenile: bool = True, simdi: datetime | None = None,
                   cubuklar: dict[str, dict] | None = None) -> dict:
    """On sinyalleri hesaplar ve yayin/canli.parquet + canli.json yazar. Ozet sozluk doner."""
    from mesa import backtest, degerlendirme, haber, temel, veri
    from mesa.servis import _karne_nesne

    simdi = (simdi or datetime.now(tz=ISTANBUL)).astimezone(ISTANBUL)
    gun = pd.Timestamp(simdi.date())
    haber_ozet = None
    if haber_yenile:
        try:
            haber_ozet = haber.haberleri_guncelle(anahtarli=False, gdelt=False)
        except Exception as e:   # haber hatasi on sinyali engellemez
            haber_ozet = {"hata": type(e).__name__}

    hisseler = hisse_kodlari()
    piyasa_adlari = list(tum_piyasa_serileri())
    if cubuklar is None:
        yahoo = {k: veri.yahoo_kodu(k) for k in hisseler + piyasa_adlari}
        cubuklar = gun_ici_cek(yahoo, gun)
    fiyatlar = {k: gecici_ekle(veri.fiyat_oku(k).iloc[-GECMIS_GUN:], cubuklar.get(k), gun)
                for k in hisseler}
    piyasa = {k: gecici_ekle(veri.fiyat_oku(k).iloc[-GECMIS_GUN:], cubuklar.get(k), gun)
              for k in piyasa_adlari}
    makro = {s: veri.makro_oku(s, gun.date()) for s in ("politika_faizi", "tufe", "tuketici_guven")}
    b = degerlendirme.baglam_olustur(fiyatlar=fiyatlar, piyasa=piyasa, makro=makro,
                                     haber_tablolari=haber.gunluk_tablolar(),
                                     temel_tablolari=temel.tablolar())
    ag = yayin.oku_json("agirliklar.json", {}, yerel=True) or {}
    karneler = [_karne_nesne(d) for d in yayin.oku_json("karneler.json", [], yerel=True) or []]
    tablo = backtest.sinyal_tablosu(b, ag.get("agirliklar", {}), ag.get("isaretler", {}), gun, gun,
                                    karneler)
    guncel = {k for k in hisseler if k in cubuklar}
    if not tablo.empty:
        tablo["fiyat"] = tablo["kod"].map(lambda k: cubuklar.get(k, {}).get("kapanis"))
        tablo["gun_degisim"] = tablo["kod"].map(
            lambda k: (cubuklar[k]["kapanis"] / float(fiyatlar[k]["kapanis"].iloc[-2]) - 1.0)
            if k in cubuklar and len(fiyatlar[k]) > 1 else np.nan)
        tablo["fiyat_zamani"] = tablo["kod"].map(lambda k: cubuklar.get(k, {}).get("zaman"))
        tablo["guncel"] = tablo["kod"].isin(guncel)
        yayin.yaz_tablo("canli.parquet", tablo)
    ozet = {
        "zaman": simdi.isoformat(timespec="minutes"),
        "gun": gun.date().isoformat(),
        "seans_acik": seans_acik_mi(simdi),
        "kaynak": "Yahoo Finance (BIST en az 15 dk gecikmeli)",
        "guncel_hisse": len(guncel),
        "eksik_hisse": sorted(set(hisseler) - guncel),
        "guncel_surucu": sorted(k for k in piyasa_adlari if k in cubuklar),
        "aktif_degisken": len(ag.get("agirliklar", {})),
        "haber": haber_ozet,
    }
    yayin.yaz_json("canli.json", ozet)
    return ozet
