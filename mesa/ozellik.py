"""M3 - Ozellik uretici. SORUMLU: C (Plan gorev C-3).

Her degisken once ham olarak hesaplanir, sonra z-skoruna ve
son 252 gune gore yuzdelik siraya cevrilir.

KURAL: t gunundeki deger yalniz t ve onceki gunlerin verisiyle hesaplanir.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from mesa import ayarlar, kayit, veri

# Resmi dini/milli tatil ve bayram donemleri icin yaklasik takvim yardimcisi
_SABIT_TATILLER = {(1, 1), (4, 23), (5, 1), (5, 19), (7, 15), (8, 30), (10, 29)}


def _bayram_kuklasi(indeks: pd.Index, pencere: int = 5) -> pd.Series:
    """Resmi tatil/bayram (Ramazan ve Kurban bayramlari dahil; ay takvimine gore her yil kayar)
    oncesi/sonrasi `pencere` takvim gunu icinde 1, degilse 0. Kaynak: `holidays` paketi (Turkiye)."""
    if len(indeks) == 0:
        return pd.Series(dtype=float)
    tarihler = pd.to_datetime(indeks)
    try:
        import holidays

        yillar = range(tarihler.min().year - 1, tarihler.max().year + 2)
        tatiller = pd.DatetimeIndex(sorted(holidays.Turkey(years=yillar)))
    except ImportError:   # paket yoksa sabit tarihli resmi tatiller (bayramlar eksik kalir)
        tatiller = pd.DatetimeIndex([pd.Timestamp(y, a, g) for y in range(tarihler.min().year - 1,
                                     tarihler.max().year + 2) for a, g in _SABIT_TATILLER])
    konum = tatiller.searchsorted(tarihler)
    sonraki = tatiller[np.minimum(konum, len(tatiller) - 1)]
    onceki = tatiller[np.maximum(konum - 1, 0)]
    yakin = (np.abs((sonraki - tarihler).days) <= pencere) | (np.abs((tarihler - onceki).days) <= pencere)
    return pd.Series(yakin.astype(float), index=indeks)


def _piyasa_kapanis(piyasa: dict[str, pd.DataFrame], anahtar: str, indeks: pd.Index) -> pd.Series:
    """Piyasa sozlugunden ilgili serinin kapanis sutununu hisse indeksine hizalar (yalniz ffill)."""
    df = piyasa.get(anahtar)
    if df is None or df.empty or "kapanis" not in df.columns:
        return pd.Series(np.nan, index=indeks, dtype=float)
    seri = df["kapanis"].astype(float)
    return seri.reindex(indeks, method="ffill")


def _rsi_hesapla(kapanis: pd.Series, periyot: int = 14) -> pd.Series:
    """Wilder usulu RSI(14), gelecege bakmadan hesaplanir."""
    fark = kapanis.diff()
    kazanc = fark.clip(lower=0.0)
    kayip = (-fark).clip(lower=0.0)
    ort_kazanc = kazanc.ewm(alpha=1.0 / periyot, min_periods=periyot, adjust=False).mean()
    ort_kayip = kayip.ewm(alpha=1.0 / periyot, min_periods=periyot, adjust=False).mean()
    rs = ort_kazanc / ort_kayip.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.where(ort_kayip != 0.0, 100.0)


def ham_degisken(
    degisken_id: str,
    fiyat: pd.DataFrame,
    piyasa: dict[str, pd.DataFrame],
    makro: dict[str, pd.Series] | None = None,
    haber: pd.DataFrame | pd.Series | None = None,
    kod: str | None = None,
    temel: pd.DataFrame | None = None,
) -> pd.Series:
    """Bir hisse icin secilen degiskenin ham degerini hesaplar.

    t gunundeki deger yalniz t ve onceki gunlerin verisiyle hesaplanir.
    """
    if fiyat.empty or "kapanis" not in fiyat.columns:
        return pd.Series(dtype=float)

    indeks = fiyat.index
    kapanis = fiyat["kapanis"].astype(float)
    hacim = fiyat["hacim"].astype(float) if "hacim" in fiyat.columns else pd.Series(np.nan, index=indeks)
    makro = makro or {}

    # --- Dalga 1: Fiyat ve Piyasa Degiskenleri ---
    if degisken_id in ("z_sapma_5", "z_sapma_20", "z_sapma_60", "z_sapma_250"):
        pencere = int(degisken_id.split("_")[-1])
        ort = kapanis.rolling(pencere, min_periods=pencere).mean()
        std = kapanis.rolling(pencere, min_periods=pencere).std(ddof=1).replace(0.0, np.nan)
        return (kapanis - ort) / std

    if degisken_id == "getiri_5g":
        # Kisa vadeli donus (short-term reversal): son 5 gunun getirisi
        return kapanis.pct_change(5)

    if degisken_id == "momentum_12_1":
        # 12-1 ay momentum: son bir ay haric 11 aylik getiri (Jegadeesh vd., 2025)
        return kapanis.shift(21) / kapanis.shift(252) - 1.0

    if degisken_id == "rsi_14":
        return _rsi_hesapla(kapanis, periyot=14)

    if degisken_id == "bollinger_konum":
        ort = kapanis.rolling(20, min_periods=20).mean()
        std = kapanis.rolling(20, min_periods=20).std(ddof=1)
        ust_bant = ort + 2.0 * std
        alt_bant = ort - 2.0 * std
        genislik = (ust_bant - alt_bant).replace(0.0, np.nan)
        return (kapanis - alt_bant) / genislik

    # --- Teknik analiz (mesa/teknik.py) ---
    if degisken_id in ("macd_hist", "stokastik_k", "adx_yon", "atr_oran", "sma_50_200"):
        return _teknik_degisken(degisken_id, fiyat)

    # --- Grup 3: Temel analiz (mesa/temel.py) ---
    if degisken_id in ("kar_getirisi", "defter_piyasa", "roe", "kar_buyume", "satis_buyume"):
        from mesa import veri

        return _temel_degisken(degisken_id, temel, kapanis, veri.pay_adetleri().get(kod or ""))

    # --- Sektor ve kategori degiskenleri (config/sektorler.yaml) ---
    ozel = _ozel_kayitlar().get(degisken_id)
    if ozel is not None and ozel.get("kaynak") == "sektor":
        return _sektor_degiskeni(ozel, fiyat, piyasa, makro, temel, kod)
    if ozel is not None and ozel.get("kaynak") == "formul":
        return _formul_degiskeni(ozel, fiyat, piyasa, kod)

    if degisken_id == "hacim_oran":
        ort_hacim = hacim.rolling(20, min_periods=20).mean().replace(0.0, np.nan)
        return hacim / ort_hacim

    if degisken_id == "vix_seviye":
        return _piyasa_kapanis(piyasa, "VIX", indeks)

    if degisken_id == "vix_5g":
        vix = _piyasa_kapanis(piyasa, "VIX", indeks)
        return vix.pct_change(5)

    if degisken_id == "dxy_20g":
        dxy = _piyasa_kapanis(piyasa, "DXY", indeks)
        return dxy.pct_change(20)

    if degisken_id == "abd10y_20g":
        abd10y = _piyasa_kapanis(piyasa, "ABD10Y", indeks)
        # Yuzde puan farkini baz puana (bp) cevir
        return (abd10y - abd10y.shift(20)) * 100.0

    if degisken_id == "brent_1h":
        brent = _piyasa_kapanis(piyasa, "BRENT", indeks)
        return brent.pct_change(5)

    if degisken_id == "altin_1h":
        altin = _piyasa_kapanis(piyasa, "ALTIN", indeks)
        return altin.pct_change(5)

    if degisken_id == "bakir_1h":
        bakir = _piyasa_kapanis(piyasa, "BAKIR", indeks)
        return bakir.pct_change(5)

    if degisken_id == "beta_60":
        xu100 = _piyasa_kapanis(piyasa, "XU100", indeks)
        r_hisse = kapanis.pct_change()
        r_piyasa = xu100.pct_change()
        kov = r_hisse.rolling(60, min_periods=60).cov(r_piyasa)
        var = r_piyasa.rolling(60, min_periods=60).var(ddof=1).replace(0.0, np.nan)
        return kov / var

    # --- Dalga 2: Makroekonomi Degiskenleri ---
    if degisken_id == "usdtry_20g":
        usdtry = _piyasa_kapanis(piyasa, "USDTRY", indeks)
        return usdtry.pct_change(20)

    if degisken_id == "politika_faizi_deg":
        faiz = makro.get("politika_faizi")
        if faiz is None or faiz.empty:
            return pd.Series(np.nan, index=indeks, dtype=float)
        hizali = faiz.astype(float).reindex(indeks, method="ffill")
        # Son karar degisimi (bp): degisim oldugu gun farki al, sonra ileri tasi
        fark = hizali.diff()
        degisim_anlari = fark.where(fark != 0.0)
        return degisim_anlari.ffill().fillna(0.0) * 100.0

    if degisken_id == "reel_faiz":
        faiz = makro.get("politika_faizi")
        tufe = makro.get("tufe")
        if faiz is None or tufe is None or faiz.empty or tufe.empty:
            return pd.Series(np.nan, index=indeks, dtype=float)
        faiz_h = faiz.astype(float).reindex(indeks, method="ffill")
        tufe_h = tufe.astype(float).reindex(indeks, method="ffill")
        return faiz_h - tufe_h

    if degisken_id == "tufe_deg":
        tufe = makro.get("tufe")
        if tufe is None or tufe.empty:
            return pd.Series(np.nan, index=indeks, dtype=float)
        hizali = tufe.astype(float).reindex(indeks, method="ffill")
        fark = hizali.diff()
        degisim_anlari = fark.where(fark != 0.0)
        return degisim_anlari.ffill().fillna(0.0)

    # --- Dalga 3: Haber ve Olay Degiskenleri ---
    if degisken_id in ("haber_skoru", "haber_hacmi", "haber_ton"):
        return _haber_degiskeni(degisken_id, haber, indeks)

    # --- Dalga 4: Takvim ve Duygu Degiskenleri ---
    if degisken_id == "takvim_bayram":
        return _bayram_kuklasi(indeks)

    if degisken_id == "takvim_tatil":
        tarihler = pd.to_datetime(indeks)
        # Yaz tatili (Haziran ortasi - Eylul basi) ve somestr (Ocak sonu - Subat basi)
        tatil = [
            1.0
            if (
                (t.month in (7, 8))
                or (t.month == 6 and t.day >= 15)
                or (t.month == 9 and t.day <= 10)
                or (t.month == 1 and t.day >= 20)
                or (t.month == 2 and t.day <= 5)
            )
            else 0.0
            for t in tarihler
        ]
        return pd.Series(tatil, index=indeks, dtype=float)

    if degisken_id == "tuketici_guven":
        guven = makro.get("tuketici_guven")
        if guven is None or guven.empty:
            return pd.Series(np.nan, index=indeks, dtype=float)
        hizali = guven.astype(float).reindex(indeks, method="ffill")
        fark = hizali.diff()
        degisim_anlari = fark.where(fark != 0.0)
        return degisim_anlari.ffill().fillna(0.0)

    # --- Kontrol Degiskeni (Oz-Sinav) ---
    if degisken_id == "rastgele_kontrol":
        tohum = int(ayarlar.ayarlar().get("degerlendirme", {}).get("tohum", 42))
        # Her hisseye ayri (ama tekrarlanabilir) rastgele seri: kesitsel testte de anlamli kontrol
        ek = sum(ord(ch) * (i + 1) for i, ch in enumerate(kod)) if kod else 0
        rng = np.random.default_rng(tohum + ek)
        return pd.Series(rng.standard_normal(len(indeks)), index=indeks, dtype=float)

    raise ValueError(f"Tanimsiz degisken_id: '{degisken_id}'")


def z_skoru(seri: pd.Series, pencere: int = 252) -> pd.Series:
    """Kayan pencerede (seri - ortalama) / std. Yalniz gecmis ve t kullanilir."""
    min_gozlem = min(20, pencere)
    ort = seri.rolling(pencere, min_periods=min_gozlem).mean()
    std = seri.rolling(pencere, min_periods=min_gozlem).std(ddof=1).replace(0.0, np.nan)
    return (seri - ort) / std


def yuzdelik_sira(seri: pd.Series, pencere: int = 252) -> pd.Series:
    """Son `pencere` gun icindeki yuzdelik sira, 0..1 arasinda. Gelecege bakmaz."""
    min_gozlem = min(20, pencere)

    def _son_eleman_yuzdeligi(arr: np.ndarray) -> float:
        gecerli = arr[~np.isnan(arr)]
        if len(gecerli) == 0 or np.isnan(arr[-1]):
            return np.nan
        return float(np.mean(gecerli <= arr[-1]))

    return seri.rolling(pencere, min_periods=min_gozlem).apply(_son_eleman_yuzdeligi, raw=True)


def _ozel_kayitlar() -> dict[str, dict]:
    """kaynak: sektor | formul olan degisken kayitlari (id -> kayit); etkin genome gore."""
    return ayarlar._onbellekli("ozel_kayitlar", lambda: {
        k["id"]: k for k in kayit.degiskenleri_oku() if k.get("kaynak") in ("sektor", "formul")})


def _sektor_kayitlari() -> dict[str, dict]:
    return {k: v for k, v in _ozel_kayitlar().items() if v.get("kaynak") == "sektor"}


def _formul_degiskeni(k: dict, fiyat: pd.DataFrame, piyasa, kod) -> pd.Series:
    """Guvenli formul dilinde tanimli degisken (evrim dongusunun onerileri). Gecersiz formul NaN."""
    from mesa import formul

    indeks = fiyat.index
    seriler = {ad.lower(): _piyasa_kapanis(piyasa, ad, indeks) for ad in (piyasa or {})}
    seriler["endeks"] = _surucu_serisi("endeks", kod, piyasa, {}, None, indeks)
    try:
        return formul.hesapla(str(k.get("formul", "")), fiyat, seriler)
    except (formul.FormulHatasi, KeyError, TypeError, ValueError):
        return pd.Series(np.nan, index=indeks, dtype=float)


def _surucu_serisi(tanim: str, kod: str | None, piyasa, makro, temel,
                   indeks: pd.Index) -> pd.Series:
    """Surucu tanimi -> islem gunlerine hizali seri.
    endeks | crack | makro:<seri> | temel:<sutun>[/<sutun>] | <piyasa/sektor serisi adi>"""
    bos = pd.Series(np.nan, index=indeks, dtype=float)
    if tanim == "endeks":
        kat = ayarlar.kategori(kod)
        endeks = ((ayarlar.sektorler().get("kategoriler") or {}).get(kat) or {}).get("endeks")
        return _piyasa_kapanis(piyasa, endeks, indeks) if endeks else bos
    if tanim == "crack":
        # 3-2-1 rafineri marji (USD/varil): (2 x benzin + 1 x dizel) / 3 x 42 galon - Brent
        benzin = _piyasa_kapanis(piyasa, "BENZIN", indeks)
        dizel = _piyasa_kapanis(piyasa, "DIZEL", indeks)
        brent = _piyasa_kapanis(piyasa, "BRENT", indeks)
        return (2.0 * benzin + dizel) / 3.0 * 42.0 - brent
    if tanim.startswith("makro:"):
        s = (makro or {}).get(tanim.split(":", 1)[1])
        if s is None or s.empty:
            return bos
        s = s[~s.index.duplicated(keep="last")].astype(float)
        return s.reindex(s.index.union(indeks)).ffill().reindex(indeks)
    if tanim.startswith("temel:"):
        if temel is None or len(temel) == 0:
            return bos
        t = temel[~temel.index.duplicated(keep="last")].sort_index()
        parca = tanim.split(":", 1)[1].split("/")
        if any(p not in t for p in parca):
            return bos
        s = t[parca[0]].astype(float)
        if len(parca) == 2:
            s = s / t[parca[1]].astype(float).replace(0.0, np.nan)
        return s.reindex(s.index.union(indeks)).ffill(limit=400).reindex(indeks)
    return _piyasa_kapanis(piyasa, tanim, indeks)


def _sektor_degiskeni(k: dict, fiyat: pd.DataFrame, piyasa, makro, temel, kod) -> pd.Series:
    """Kategoriye ozgu degisken: hisse o kategoride degilse NaN (degerlendirmeye girmez)."""
    indeks = fiyat.index
    hedef = k.get("kategori", "hepsi")
    if hedef != "hepsi" and ayarlar.kategori(kod) != hedef:
        return pd.Series(np.nan, index=indeks, dtype=float)
    surucu = k.get("surucu") or {}
    s = _surucu_serisi(str(surucu.get("seri", "")), kod, piyasa, makro, temel, indeks)
    donusum = str(surucu.get("donusum", "duzey"))
    ad, _, n = donusum.partition("_")
    n = int(n) if n.isdigit() else 0
    if ad == "pct":
        return s.pct_change(n, fill_method=None)
    if ad == "fark":
        return s - s.shift(n)
    if ad == "goreli":
        return fiyat["kapanis"].astype(float).pct_change(n, fill_method=None) - s.pct_change(n, fill_method=None)
    return s


def _teknik_degisken(degisken_id: str, fiyat: pd.DataFrame) -> pd.Series:
    from mesa import teknik

    kapanis = fiyat["kapanis"].astype(float)
    if degisken_id == "macd_hist":
        return teknik.macd(kapanis)["histogram_oran"]
    if degisken_id == "sma_50_200":
        return teknik.sma_kesisim(kapanis)
    if not {"yuksek", "dusuk"} <= set(fiyat.columns):
        return pd.Series(np.nan, index=fiyat.index, dtype=float)
    if degisken_id == "stokastik_k":
        return teknik.stokastik(fiyat)["k"]
    if degisken_id == "atr_oran":
        return teknik.atr(fiyat) / kapanis
    d = teknik.adx(fiyat)                       # adx_yon
    return d["adx"] * np.sign(d["arti_di"] - d["eksi_di"])


def _temel_degisken(degisken_id: str, temel, kapanis: pd.Series,
                    pay_adedi: float | None = None) -> pd.Series:
    """Temel gostergeler yayin (kullanilabilir) tarihinden itibaren ileri tasinir; oncesi NaN.
    Bir donem 400 gunden eski kaldiysa (yeni tablo gelmediyse) deger dusurulur."""
    bos = pd.Series(np.nan, index=kapanis.index, dtype=float)
    if temel is None or len(temel) == 0:
        return bos
    t = temel[~temel.index.duplicated(keep="last")].sort_index()

    def hizala(sutun: str) -> pd.Series:
        if sutun not in t:
            return bos
        s = t[sutun].astype(float)
        birlesik = s.reindex(s.index.union(kapanis.index)).ffill(limit=None)
        yas = pd.Series(t.index, index=t.index).reindex(birlesik.index).ffill()
        taze = (birlesik.index.to_series() - yas).dt.days <= 400
        return birlesik.where(taze).reindex(kapanis.index)

    if degisken_id in ("roe", "kar_buyume", "satis_buyume"):
        return hizala(degisken_id)
    # Fiyatlar bolunme/bedelsiz duzeltmeli (auto_adjust): duzeltilmis fiyat x SON odenmis sermaye
    # o gunun gercek piyasa degerine esittir. Gunun sermayesiyle carpmak, sonradan bedelsiz yapan
    # hissede gecmis piyasa degerini kucuk, F/K'yi ucuz gosterirdi.
    son_sermaye = t["odenmis_sermaye"].dropna() if "odenmis_sermaye" in t else pd.Series(dtype=float)
    adet = float(son_sermaye.iloc[-1]) if not son_sermaye.empty else (pay_adedi or 0.0)
    if adet <= 0:
        return bos
    piyasa = kapanis * adet
    pay = hizala("net_kar_ttm" if degisken_id == "kar_getirisi" else "ozkaynak")
    return pay / piyasa


def _gunlere_hizala(seri: pd.Series, indeks: pd.Index, toplama: str = "sum") -> pd.Series:
    """Takvim gunu serisini islem gunlerine tasir: tatile denk gelen kayit sonraki islem gunune."""
    seri = seri.dropna()
    if seri.empty or len(indeks) == 0:
        return pd.Series(np.nan, index=indeks, dtype=float)
    konum = indeks.searchsorted(pd.DatetimeIndex(seri.index))
    gecerli = konum < len(indeks)
    hedef = pd.Series(seri.to_numpy()[gecerli], index=indeks[konum[gecerli]])
    return hedef.groupby(level=0).agg(toplama).reindex(indeks)


def _haber_degiskeni(degisken_id: str, haber, indeks: pd.Index) -> pd.Series:
    """Dalga 3 degiskenleri. Haber toplama baslamadan onceki gunler NaN'dir (0 DEGIL):
    'haber yok' bilgisi yalniz kaynagin izlendigi donemde anlamlidir."""
    bos = pd.Series(np.nan, index=indeks, dtype=float)
    if haber is None or len(haber) == 0:
        return bos
    if isinstance(haber, pd.Series):            # geriye uyum: tek skor serisi
        haber = haber.to_frame("skor")
    if degisken_id in ("haber_skoru", "haber_hacmi"):
        bas = haber.attrs.get("baslangic")
        sutun = "skor" if degisken_id == "haber_skoru" else "adet"
        if sutun not in haber or haber[sutun].dropna().empty:
            return bos
        gunluk = _gunlere_hizala(haber[sutun], indeks, "sum").fillna(0.0)
        if bas is not None:
            gunluk[gunluk.index < pd.Timestamp(bas)] = np.nan
        if degisken_id == "haber_skoru":
            # yon x siddet/5 toplaminin ustel sonumlu ortalamasi (yari omur 5 islem gunu)
            return gunluk.ewm(halflife=5, adjust=False, ignore_na=True).mean().where(gunluk.notna())
        # dikkat soku: son 5 gunun haber sayisi, kendi 60 gunluk ortalamasina gore
        log_adet = np.log1p(gunluk)
        kisa = log_adet.rolling(5, min_periods=5).mean()
        uzun = log_adet.rolling(60, min_periods=20).mean()
        return kisa - uzun
    # haber_ton: GDELT gunluk ortalama tonu, 3 gun yari omurlu sonum
    if "ton" not in haber or haber["ton"].dropna().empty:
        return bos
    ton = _gunlere_hizala(haber["ton"], indeks, "mean").ffill(limit=5)
    return ton.ewm(halflife=3, adjust=False, ignore_na=True).mean().where(ton.notna())


def ozellik_tablosu(
    fiyatlar: dict[str, pd.DataFrame] | None = None,
    piyasa: dict[str, pd.DataFrame] | None = None,
    makro: dict[str, pd.Series] | None = None,
    degisken_listesi: list[dict] | None = None,
    haber: dict[str, pd.DataFrame] | None = None,
    temel: dict[str, pd.DataFrame] | None = None,
) -> pd.DataFrame:
    """Tum hisseler ve aday degiskenler icin z-skorlu ozellik tablosu uretir.

    Donus: MultiIndex (tarih, kod), sutunlar = degisken id, degerler = z-skoru.
    """
    if fiyatlar is None:
        fiyatlar = {kod: veri.fiyat_oku(kod) for kod in ayarlar.hisse_kodlari()}

    if piyasa is None:
        piyasa_anahtarlari = ayarlar.tum_piyasa_serileri().keys()
        piyasa = {}
        for anahtar in piyasa_anahtarlari:
            try:
                piyasa[anahtar] = veri.fiyat_oku(anahtar)
            except NotImplementedError:
                piyasa[anahtar] = pd.DataFrame()

    if makro is None:
        makro = {}
        bugun_tarih = ayarlar.bugun()
        for seri_adi in ("politika_faizi", "tufe", "tuketici_guven"):
            try:
                makro[seri_adi] = veri.makro_oku(seri_adi, bugun_tarih)
            except NotImplementedError:
                makro[seri_adi] = pd.Series(dtype=float)

    if degisken_listesi is None:
        degisken_listesi = kayit.dogrula(kayit.degiskenleri_oku())

    degisken_idleri = [d["id"] for d in degisken_listesi]
    hisse_parcalari: list[pd.DataFrame] = []

    for kod, fiyat_df in fiyatlar.items():
        if fiyat_df is None or fiyat_df.empty:
            continue

        sutunlar: dict[str, pd.Series] = {}
        for deg_id in degisken_idleri:
            ham = ham_degisken(deg_id, fiyat_df, piyasa, makro=makro, kod=kod,
                               haber=(haber or {}).get(kod), temel=(temel or {}).get(kod))
            sutunlar[deg_id] = z_skoru(ham, pencere=252)

        hisse_tablo = pd.DataFrame(sutunlar, index=fiyat_df.index)
        hisse_tablo["kod"] = kod
        hisse_tablo.index.name = "tarih"
        hisse_tablo = hisse_tablo.reset_index().set_index(["tarih", "kod"])
        hisse_parcalari.append(hisse_tablo)

    if not hisse_parcalari:
        bos_index = pd.MultiIndex.from_arrays([[], []], names=["tarih", "kod"])
        return pd.DataFrame(columns=degisken_idleri, index=bos_index)

    sonuc = pd.concat(hisse_parcalari).sort_index()
    return sonuc[degisken_idleri]


def ileri_getiri(fiyatlar: dict[str, pd.DataFrame], ufuk: int = 5) -> pd.Series:
    """r = P(t+ufuk)/P(t) - 1, MultiIndex (tarih, kod). Yalniz test hesaplarinda kullanilir."""
    parcalar: list[pd.Series] = []
    for kod, df in fiyatlar.items():
        if df is None or df.empty or "kapanis" not in df.columns:
            continue
        kapanis = df["kapanis"].astype(float)
        getiri = kapanis.shift(-ufuk) / kapanis - 1.0
        getiri.index.name = "tarih"
        seri_df = getiri.rename("getiri").reset_index()
        seri_df["kod"] = kod
        parcalar.append(seri_df.set_index(["tarih", "kod"])["getiri"])

    if not parcalar:
        bos_index = pd.MultiIndex.from_arrays([[], []], names=["tarih", "kod"])
        return pd.Series(dtype=float, index=bos_index, name="getiri")

    return pd.concat(parcalar).sort_index()