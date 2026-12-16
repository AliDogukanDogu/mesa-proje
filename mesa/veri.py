"""M2 - Veri katmani. SORUMLU: B (Plan gorev B-3, B-4, B-5).

Kurallar (Kapsam belgesi "Varlik evreni ve veri kaynaklari", SRS FG-01..03):
- Yahoo kodu: hisse kodu + ".IS"; piyasa serileri config/hisseler.yaml'da.
- Bosluklar yalniz ILERIYE dogru doldurulur (ffill). Geriye doldurma YASAK.
- Makro veri yayin_tarihi'nden once kullanilamaz.

Not (entegrasyon, A): B'nin ilk betikleri mesa_rolB_Kerem/ klasorunde (veri_indir.py,
veri_temizle.py). Buradaki fonksiyonlar ayni mantigi paketin arayuzune tasir: tam OHLCV,
artimli guncelleme, kalite tablosu.
"""

import csv
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import select, text

from mesa import db
from mesa.ayarlar import CONFIG, ayarlar, bugun, hisse_kodlari, hisseler, tum_piyasa_serileri

SUTUNLAR = ["acilis", "yuksek", "dusuk", "kapanis", "hacim"]


def yahoo_kodu(kod: str) -> str:
    """Hisse icin KOD.IS, piyasa serisi icin config'deki Yahoo kodu."""
    return tum_piyasa_serileri().get(kod, f"{kod}.IS")


GUN_SONU_SAAT = (18, 30)   # BIST kapanisi 18:00 + kapanis seansi/gecikme payi


def gun_kapandi() -> bool:
    """Istanbul saatiyle bugunun seansi bitti mi? Bitmediyse bugunun mumu yarimdir."""
    from datetime import datetime

    from mesa.ayarlar import ISTANBUL

    simdi = datetime.now(tz=ISTANBUL)
    return (simdi.hour, simdi.minute) >= GUN_SONU_SAAT


def yarim_gunu_at(df: pd.DataFrame) -> pd.DataFrame:
    """Seans bitmeden calisan hat bugunun yarim mumunu kaydetmesin (gun ici veri canli.yml'de)."""
    if df.empty or gun_kapandi():
        return df
    return df[pd.DatetimeIndex(df.index).date < bugun()]


def son_is_gunu() -> date:
    """Bugunden onceki son is gunu (hafta sonu atlanir; resmi tatiller bilinmez)."""
    return pd.bdate_range(end=bugun() - timedelta(days=1), periods=1)[0].date()


def _bos_fiyat() -> pd.DataFrame:
    bos = pd.DataFrame(columns=SUTUNLAR, dtype=float)
    bos.index = pd.DatetimeIndex([], name="tarih")
    return bos


def fiyat_indir(yahoo_kodu: str, baslangic: date, bitis: date | None = None) -> pd.DataFrame:
    """yfinance ile gunluk OHLCV indirir.

    Donus: index=tarih, sutunlar = acilis, yuksek, dusuk, kapanis, hacim (duzeltilmis fiyat).
    """
    import yfinance as yf

    son = (bitis + timedelta(days=1)).isoformat() if bitis else None
    ham = yf.download(yahoo_kodu, start=baslangic.isoformat(), end=son, auto_adjust=True,
                      progress=False, threads=False)
    if ham is None or ham.empty:
        return _bos_fiyat()
    if isinstance(ham.columns, pd.MultiIndex):
        ham.columns = ham.columns.get_level_values(0)
    ham = ham.rename(columns={"Open": "acilis", "High": "yuksek", "Low": "dusuk",
                              "Close": "kapanis", "Volume": "hacim"})
    df = ham[[c for c in SUTUNLAR if c in ham.columns]].astype(float)
    idx = pd.to_datetime(df.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    df.index = pd.DatetimeIndex(idx.normalize(), name="tarih")
    return df.dropna(how="all")


YEDEK_ADRES = ("https://www.isyatirim.com.tr/_layouts/15/Isyatirim.Website/Common/Data.aspx/"
               "HisseTekil")
# Is Yatirim alan adlari -> MESA sutunlari (ilk bulunan kullanilir). Acilis yayinlanmadigi icin
# agirlikli ortalama fiyat (AOF) acilis yerine gecer; bu gunler kalite tablosunda isaretlenir.
_YEDEK_ALANLAR = {
    "kapanis": ("HGDG_KAPANIS", "KAPANIS"),
    "acilis": ("HGDG_ACILIS", "HGDG_AOF", "AOF"),
    "yuksek": ("HGDG_MAX", "MAX"),
    "dusuk": ("HGDG_MIN", "MIN"),
    "hacim": ("HGDG_HACIM", "HACIM"),
}


def yedek_parse(kayitlar: list[dict]) -> pd.DataFrame:
    """Is Yatirim HisseTekil kayitlarini MESA fiyat tablosuna cevirir."""
    satirlar = []
    for k in kayitlar or []:
        t = pd.to_datetime(k.get("HGDG_TARIH") or k.get("TARIH"), dayfirst=True, errors="coerce")
        if pd.isna(t):
            continue
        satir = {"tarih": t.normalize()}
        for sutun, adlar in _YEDEK_ALANLAR.items():
            deger = next((k[a] for a in adlar if k.get(a) not in (None, "")), None)
            satir[sutun] = pd.to_numeric(deger, errors="coerce")
        satirlar.append(satir)
    if not satirlar:
        return _bos_fiyat()
    df = pd.DataFrame(satirlar).drop_duplicates("tarih").set_index("tarih").sort_index()
    df.index = pd.DatetimeIndex(df.index, name="tarih")
    df = df[SUTUNLAR].astype(float)
    for c in ("yuksek", "dusuk", "acilis"):
        df[c] = df[c].fillna(df["kapanis"])
    df["hacim"] = df["hacim"].fillna(0.0)
    return df[df["kapanis"] > 0]


def yedek_fiyat_indir(kod: str, baslangic: date, bitis: date | None = None) -> pd.DataFrame:
    """B plani (SWOT tur 2): Yahoo bos donerse BIST hissesi icin Is Yatirim'dan gunluk fiyat."""
    import requests

    bitis = bitis or bugun()
    r = requests.get(YEDEK_ADRES, params={"hisse": kod, "startdate": baslangic.strftime("%d-%m-%Y"),
                                          "enddate": bitis.strftime("%d-%m-%Y")},
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
    r.raise_for_status()
    govde = r.json()
    return yedek_parse(govde.get("value") if isinstance(govde, dict) else govde)


def _hisseleri_yaz() -> None:
    satirlar = [{"kod": h["kod"], "ad": h.get("ad"), "sektor": h.get("sektor")}
                for h in hisseler()["hisseler"]]
    with db.baglanti().begin() as baglan:
        baglan.execute(text("INSERT OR REPLACE INTO hisse (kod, ad, sektor) VALUES (:kod, :ad, :sektor)"),
                       satirlar)


def _son_tarih(kod: str) -> date | None:
    with db.baglanti().connect() as baglan:
        deger = baglan.execute(text("SELECT MAX(tarih) FROM fiyat WHERE kod = :kod"),
                               {"kod": kod}).scalar()
    return date.fromisoformat(deger) if deger else None


def _fiyat_yaz(kod: str, df: pd.DataFrame) -> None:
    if df.empty:
        return
    satirlar = []
    for tarih, s in df.iterrows():
        satir = {"kod": kod, "tarih": pd.Timestamp(tarih).date().isoformat()}
        for c in SUTUNLAR:
            v = s.get(c, np.nan)
            satir[c] = None if pd.isna(v) else float(v)
        satirlar.append(satir)
    with db.baglanti().begin() as baglan:
        baglan.execute(text(
            "INSERT OR REPLACE INTO fiyat (kod, tarih, acilis, yuksek, dusuk, kapanis, hacim) "
            "VALUES (:kod, :tarih, :acilis, :yuksek, :dusuk, :kapanis, :hacim)"), satirlar)


def _kalite_yaz(seri: str, sorunlar: list[dict]) -> None:
    if not sorunlar:
        return
    satirlar = [{"seri": seri, "tarih": pd.Timestamp(s["tarih"]).date().isoformat(),
                 "sorun_turu": s["sorun_turu"]} for s in sorunlar]
    with db.baglanti().begin() as baglan:
        baglan.execute(text("INSERT OR REPLACE INTO kalite (seri, tarih, sorun_turu) "
                            "VALUES (:seri, :tarih, :sorun_turu)"), satirlar)


def hepsini_guncelle(baslangic: date) -> None:
    """Evrendeki hisseler + piyasa/sektor serilerini indirir; son gunden sonrasini ekler (artimli)."""
    db.tablolari_olustur()
    _hisseleri_yaz()
    kodlari_guncelle(hisse_kodlari() + list(tum_piyasa_serileri()), baslangic)
    pay_adetlerini_guncelle(hisse_kodlari())


def _pay_yolu():
    return db.veritabani_yolu().parent / "pay_adedi.json"


def pay_adetleri() -> dict[str, float]:
    """kod -> guncel pay adedi (Turkiye'de nominal 1 TL: odenmis sermaye ile ayni sayi)."""
    import json

    yol = _pay_yolu()
    try:
        return {k: float(v) for k, v in json.loads(yol.read_text()).items() if v}
    except (OSError, ValueError):
        return {}


def pay_adetlerini_guncelle(kodlar: list[str]) -> dict[str, float]:
    """Yahoo'dan pay adedi (bilancoda odenmis sermaye kalemi okunamayan hisseler, ornegin bankalar,
    icin yedek). Hata olursa eski degerler korunur."""
    import json

    import yfinance as yf

    mevcut = pay_adetleri()
    for kod in kodlar:
        try:
            t = yf.Ticker(yahoo_kodu(kod))
            adet = None
            try:
                adet = t.fast_info["shares"]
            except Exception:
                adet = (t.info or {}).get("sharesOutstanding")
            if adet and float(adet) > 0:
                mevcut[kod] = float(adet)
        except Exception as hata:
            print(f"  {kod}: pay adedi alinamadi ({hata})")
    try:
        _pay_yolu().write_text(json.dumps(mevcut, indent=1, sort_keys=True))
    except OSError:
        pass
    return mevcut


def kodlari_guncelle(kodlar: list[str], baslangic: date) -> dict[str, int]:
    """Verilen kodlari artimli indirir. Donus: kod -> yazilan gun sayisi."""
    db.tablolari_olustur()
    if not gun_kapandi():
        # Daha once seans icinde yazilmis yarim "bugun" mumlari silinir (aksam tam haliyle gelir).
        with db.baglanti().begin() as baglan:
            baglan.execute(text("DELETE FROM fiyat WHERE tarih >= :t"), {"t": bugun().isoformat()})
    sonuc = {}
    for kod in kodlar:
        son = _son_tarih(kod)
        # Son gunu de yeniden indir: gun ici yazilmis eksik bir mum varsa duzelir.
        bas = son if son else baslangic
        if bas > bugun():
            continue
        ham = _bos_fiyat()
        for deneme in range(3):
            try:
                ham = fiyat_indir(yahoo_kodu(kod), bas)
                break
            except Exception as hata:  # ag hatasi, Yahoo kisiti
                print(f"  {kod}: indirme hatasi ({hata}); tekrar deneniyor")
                time.sleep(3 * (deneme + 1))
        ham = yarim_gunu_at(ham)
        yedek = False
        if ham.empty and kod in hisse_kodlari() and bas < son_is_gunu():
            try:
                ham = yarim_gunu_at(yedek_fiyat_indir(kod, bas))
                yedek = not ham.empty
                if yedek:
                    print(f"  {kod}: Yahoo bos; Is Yatirim yedeginden {len(ham)} gun")
            except Exception as hata:
                print(f"  {kod}: yedek kaynak da basarisiz ({hata})")
        if ham.empty:
            print(f"  {kod}: yeni veri yok")
            sonuc[kod] = 0
            continue
        temiz, sorunlar = temizle(ham)
        if yedek:
            sorunlar = sorunlar + [{"tarih": t, "sorun_turu": "yedek_kaynak"} for t in temiz.index]
        _fiyat_yaz(kod, temiz)
        _kalite_yaz(kod, sorunlar)
        sonuc[kod] = len(temiz)
        print(f"  {kod}: {len(temiz)} gun yazildi")
        time.sleep(0.5)
    return sonuc


def temizle(df: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    """Tekrarlari siler, ffill uygular, sifir hacim ve |z|>6 degerleri isaretler.

    Donus: (temiz tablo, sorun listesi [{'tarih':..., 'sorun_turu':...}])
    """
    if df.empty:
        return df.copy(), []
    df = df[~df.index.duplicated(keep="last")].sort_index().copy()
    sorunlar: list[dict] = []
    if "kapanis" in df.columns:
        for t in df.index[df["kapanis"].isna()]:
            sorunlar.append({"tarih": t, "sorun_turu": "eksik"})
    df = df.ffill()  # yalniz ileriye dogru
    if "hacim" in df.columns and (df["hacim"] > 0).any():
        for t in df.index[df["hacim"] == 0]:
            sorunlar.append({"tarih": t, "sorun_turu": "sifir_hacim"})
    if "kapanis" in df.columns and len(df) > 2:
        getiri = np.log(df["kapanis"].where(df["kapanis"] > 0)).diff()
        std = getiri.std()
        if std and std > 0:
            z = (getiri - getiri.mean()) / std
            for t in df.index[z.abs() > float(ayarlar()["veri"]["aykiri_z"])]:
                sorunlar.append({"tarih": t, "sorun_turu": "aykiri"})
    return df, sorunlar


def fiyat_oku(kod: str) -> pd.DataFrame:
    """Veritabanindan bir hissenin/serinin fiyat tablosunu okur (yoksa bos tablo)."""
    yol = db.veritabani_yolu()
    if not yol.exists():
        return _bos_fiyat()
    sorgu = select(db.fiyat).where(db.fiyat.c.kod == kod).order_by(db.fiyat.c.tarih)
    try:
        with db.baglanti().connect() as baglan:
            df = pd.read_sql(sorgu, baglan)
    except Exception:
        return _bos_fiyat()
    if df.empty:
        return _bos_fiyat()
    df.index = pd.DatetimeIndex(pd.to_datetime(df["tarih"]), name="tarih")
    return df[SUTUNLAR].astype(float)


def kalite_raporu() -> pd.DataFrame:
    """Seri basina eksik gun orani, aykiri sayisi, son tarih, askida mi?

    Hisseler BIST takvimine (XU100 gunleri), diger seriler is gunlerine gore olculur.
    Bitti olcutu: her seride eksik gun < %2 (B1).
    """
    v = ayarlar()["veri"]
    xu = fiyat_oku("XU100")
    takvim = xu.index
    with db.baglanti().connect() as baglan:
        aykiri = pd.read_sql(text("SELECT seri, COUNT(*) AS n FROM kalite "
                                  "WHERE sorun_turu = 'aykiri' GROUP BY seri"), baglan)
    aykiri_say = dict(zip(aykiri["seri"], aykiri["n"]))
    satirlar = []
    for kod in hisse_kodlari() + list(tum_piyasa_serileri()):
        df = fiyat_oku(kod)
        if df.empty:
            satirlar.append({"seri": kod, "eksik_oran": 1.0, "aykiri": 0, "son_tarih": None,
                             "askida": True})
            continue
        ilk, son = df.index.min(), df.index.max()
        if kod in hisse_kodlari() and len(takvim):
            beklenen = takvim[(takvim >= ilk) & (takvim <= son)]
        else:
            beklenen = pd.bdate_range(ilk, son)
        eksik = 1.0 - len(df.index.intersection(beklenen)) / max(len(beklenen), 1)
        bayat = (bugun() - son.date()).days > int(v["bayat_gun"])
        satirlar.append({"seri": kod, "eksik_oran": round(max(eksik, 0.0), 4),
                         "aykiri": int(aykiri_say.get(kod, 0)), "son_tarih": son.date().isoformat(),
                         "askida": bool(eksik > float(v["eksik_esik"]) or bayat)})
    return pd.DataFrame(satirlar)


def makro_oku(seri: str, bugun: date) -> pd.Series:
    """(Should) Makro seri; yalniz yayin_tarihi <= bugun olan degerler, yayin tarihine gore indeksli.

    Once veritabanindaki `makro` tablosu (EVDS'den `mesa makro-guncelle` ile dolar) okunur; bos ise
    config/makro.csv yedegi (sutunlar: seri, tarih, deger, yayin_tarihi). Ikisi de yoksa bos seri
    doner ve ilgili degiskenler veri yetersizligi nedeniyle elenir.
    """
    tarihler, degerler = [], []
    try:
        with db.baglanti().connect() as b:
            satirlar = b.execute(text("SELECT tarih, deger, yayin_tarihi FROM makro WHERE seri = :s"),
                                 {"s": seri}).fetchall()
    except Exception:   # tablo yok
        satirlar = []
    if satirlar:
        for tarih, deger, yayin in satirlar:
            g = date.fromisoformat(yayin or tarih)
            if g <= bugun and deger is not None:
                tarihler.append(pd.Timestamp(g))
                degerler.append(float(deger))
    else:
        yol = Path(CONFIG / "makro.csv")
        if not yol.exists():
            return pd.Series(dtype=float, name=seri)
        with yol.open(encoding="utf-8") as f:
            for satir in csv.DictReader(f):
                if satir.get("seri") != seri:
                    continue
                yayin = date.fromisoformat(satir.get("yayin_tarihi") or satir["tarih"])
                if yayin <= bugun:
                    # Deger, yayinlandigi gunden itibaren kullanilabilir (look-ahead onlemi).
                    tarihler.append(pd.Timestamp(yayin))
                    degerler.append(float(satir["deger"]))
    s = pd.Series(degerler, index=pd.DatetimeIndex(tarihler, name="tarih"), name=seri, dtype=float)
    return s.sort_index().groupby(level=0).last()
