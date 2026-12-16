"""M4 - Degerlendirme motoru: 7 test. SORUMLU: C (Test 1-6, karne), A (Test 7).

Esikler config/ayarlar.yaml -> degerlendirme. Yontemler Kapsam belgesindeki test tablosunda.

Not (entegrasyon, A): C'nin "C-4: Test 1-6" PR'i (#3) dosyalarsiz geldigi icin Test 1-6 ve karne
uretimi burada yazildi; C kendi surumunu yuklerse fonksiyon imzalari ayni oldugu surece
dogrudan yerine konabilir.
"""

import math
import os
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from mesa import kayit, ozellik, veri
from mesa.agirlik import AKTIF_KARARLAR, agirliklari_hesapla, guclu_rejimler, karar_ver
from mesa.ayarlar import ayarlar, hisse_kodlari, tum_piyasa_serileri
from mesa.tipler import Karar, Karne

MIN_GOZLEM = 100


# ---------------------------------------------------------------- Ortak hazirlik

@dataclass
class Baglam:
    """Degerlendirme, Test 7 ve backtest icin hazirlanmis veriler (kesim tarihinden oncesi)."""

    fiyatlar: dict[str, pd.DataFrame]
    piyasa: pd.DataFrame                 # index=tarih, sutun = seri adi (kapanis)
    z: pd.DataFrame                      # MultiIndex (tarih, kod) x degisken, z-skoru
    yuzdelik: pd.DataFrame               # ayni bicim, son 252 gune gore yuzdelik sira (0..1)
    getiri: pd.Series                    # ileri getiri (ufuk), MultiIndex
    getiri1: pd.Series                   # ertesi gun getirisi (Test 7 stratejisi)
    rejim: pd.DataFrame                  # index=tarih, sutunlar vix, trend (etiket)
    kayitlar: list[dict]
    kesim: date | None = None
    _onbellek: dict = field(default_factory=dict, repr=False)


def yuzdelik_tablosu(z: pd.DataFrame, pencere: int = 252,
                     yontemler: dict[str, str] | None = None) -> pd.DataFrame:
    """Sinyalde kullanilan yuzdelik sira (0..1). Kesitsel yontemde ayni gundeki hisseler
    arasindaki sira; havuz yonteminde her hisse icin son `pencere` gundeki sira (yalniz gecmisle).

    ozellik.yuzdelik_sira ile ayni tanim (deger <= bugunku degerlerin orani); hiz icin
    pandas'in kayan sira fonksiyonu kullanilir.
    """
    if z.empty:
        return z.copy()
    if ic_yontemi() == "kesitsel":
        # Sinyal, IC ile ayni olcekte: hisse o gun diger hisselere gore nerede? (yalniz o gun)
        yontemler = yontemler or {}
        kes = [c for c in z.columns if yontemler.get(c, "kesitsel") == "kesitsel"]
        hav = [c for c in z.columns if c not in kes]
        with olcum_yontemi("havuz"):
            parcalar = [z[kes].groupby(level="tarih").rank(method="max", pct=True)]
            if hav:
                parcalar.append(yuzdelik_tablosu(z[hav], pencere))
        return pd.concat(parcalar, axis=1)[list(z.columns)]
    parcalar = []
    for _, g in z.groupby(level="kod", sort=False):
        parcalar.append(g.rolling(pencere, min_periods=20).rank(method="max", pct=True))
    return pd.concat(parcalar).reindex(z.index)


def rejim_tablosu(piyasa: pd.DataFrame) -> pd.DataFrame:
    """VIX bandi (<20, 20-30, >30) ve XU100 60 gunluk egilimi (boga / ayi / yatay)."""
    tablo = pd.DataFrame(index=piyasa.index)
    if "VIX" in piyasa:
        vix = piyasa["VIX"]
        tablo["vix"] = np.where(vix.isna(), None,
                                np.where(vix < 20, "vix<20", np.where(vix <= 30, "vix20-30", "vix>30")))
    if "XU100" in piyasa:
        r = piyasa["XU100"] / piyasa["XU100"].shift(60) - 1.0
        tablo["trend"] = np.where(r.isna(), None,
                                  np.where(r > 0.05, "boga", np.where(r < -0.05, "ayi", "yatay")))
    return tablo


def _kes(df: pd.DataFrame, kesim: date | None) -> pd.DataFrame:
    return df if kesim is None or df.empty else df.loc[df.index < pd.Timestamp(kesim)]


def baglam_olustur(fiyatlar: dict[str, pd.DataFrame] | None = None,
                   piyasa: dict[str, pd.DataFrame] | None = None,
                   kesim: date | None = None,
                   degisken_listesi: list[dict] | None = None,
                   makro: dict[str, pd.Series] | None = None,
                   haber_tablolari: dict[str, pd.DataFrame] | None = None,
                   temel_tablolari: dict[str, pd.DataFrame] | None = None) -> Baglam:
    """Veritabanindan (ya da verilen tablolardan) degerlendirme baglamini kurar.

    kesim: bu tarih ve sonrasi hic kullanilmaz (hold-out disiplini).
    """
    veritabanindan = fiyatlar is None
    if fiyatlar is None:
        fiyatlar = {k: veri.fiyat_oku(k) for k in hisse_kodlari()}
    if piyasa is None:
        piyasa = {k: veri.fiyat_oku(k) for k in tum_piyasa_serileri()}
    fiyatlar = {k: _kes(v, kesim) for k, v in fiyatlar.items() if v is not None and not v.empty}
    piyasa = {k: _kes(v, kesim) for k, v in piyasa.items() if v is not None}
    if makro is None:
        gun = kesim or date.today()
        makro = {s: veri.makro_oku(s, gun) for s in ("politika_faizi", "tufe", "tuketici_guven")}
    if degisken_listesi is None:
        degisken_listesi = kayit.dogrula(kayit.degiskenleri_oku())

    if haber_tablolari is None:
        # Disaridan tablo verilen (test) calismalarda veritabanindaki haberler karistirilmaz.
        from mesa import haber as haber_mod
        haber_tablolari = haber_mod.gunluk_tablolar(kesim) if veritabanindan else {}
    if temel_tablolari is None:
        from mesa import temel as temel_mod
        temel_tablolari = temel_mod.tablolar(kesim) if veritabanindan else {}
    z = ozellik.ozellik_tablosu(fiyatlar=fiyatlar, piyasa=piyasa, makro=makro,
                                degisken_listesi=degisken_listesi, haber=haber_tablolari,
                                temel=temel_tablolari)
    ufuk = int(ayarlar()["degerlendirme"]["ufuk"])
    piyasa_df = pd.DataFrame({k: v["kapanis"] for k, v in piyasa.items()
                              if not v.empty and "kapanis" in v}).sort_index()
    return Baglam(
        fiyatlar=fiyatlar,
        piyasa=piyasa_df,
        z=z,
        yuzdelik=yuzdelik_tablosu(z, yontemler={k["id"]: degisken_yontemi(k)
                                                for k in degisken_listesi}),
        getiri=ozellik.ileri_getiri(fiyatlar, ufuk),
        getiri1=ozellik.ileri_getiri(fiyatlar, 1),
        rejim=rejim_tablosu(piyasa_df),
        kayitlar=degisken_listesi,
        kesim=kesim,
    )


MIN_KESIT = 5   # kesitsel IC icin bir gunde en az bu kadar hisse


_ZORLA: list[str] = []   # olcum_yontemi() baglaminda gecici yontem


def ic_yontemi() -> str:
    """'kesitsel' (varsayilan): her gun hisseler kendi aralarinda siralanir, piyasanin ortak
    hareketi ayiklanir. 'havuz': tum tarih x hisse gozlemleri tek seferde siralanir (eski yontem).
    Degisken bazinda yontem olcum_yontemi() ile gecici olarak degistirilir.
    """
    if _ZORLA:
        return _ZORLA[-1]
    return str(ayarlar()["degerlendirme"].get("ic_yontemi", "kesitsel"))


def degisken_yontemi(kayit_: dict) -> str:
    """Kayittaki 'olcum' alani; yoksa kaynak 'fiyat'/'yok' ise kesitsel, degilse havuz.
    Genel ayar 'havuz' ise herkes havuz yontemiyle olculur."""
    if str(ayarlar()["degerlendirme"].get("ic_yontemi", "kesitsel")) != "kesitsel":
        return "havuz"
    if kayit_.get("olcum") in ("kesitsel", "havuz"):
        return kayit_["olcum"]
    return "kesitsel" if kayit_.get("kaynak") in ("fiyat", "yok") else "havuz"


class olcum_yontemi:
    """with olcum_yontemi('havuz'): ... blogu icinde IC hesaplari bu yontemi kullanir."""

    def __init__(self, yontem: str):
        self.yontem = yontem

    def __enter__(self):
        _ZORLA.append(self.yontem)

    def __exit__(self, *_):
        _ZORLA.pop()


def _sira(df: pd.DataFrame) -> pd.DataFrame:
    """IC icin sira tablosu: kesitsel yontemde tarih ici sira (ortalamasi sifirlanmis),
    havuz yonteminde tum gozlemlerin sirasi. Sutunlar korunur."""
    if ic_yontemi() != "kesitsel" or "tarih" not in (df.index.names or []):
        return df.rank()
    gun = df.groupby(level="tarih")
    sayi = gun["x"].transform("size") if "x" in df else gun[df.columns[0]].transform("size")
    df = df[sayi >= MIN_KESIT]
    if df.empty:
        return df
    r = df.groupby(level="tarih").rank(pct=True)
    return r - r.groupby(level="tarih").transform("mean")


def _spearman(x: pd.Series, y: pd.Series, min_n: int = MIN_GOZLEM) -> float:
    """Spearman IC. Kesitsel yontemde tarih ici siralarin korelasyonu (gunluk kesitsel IC'lerin
    gozlem sayisiyla agirlikli ortalamasina denk); havuz yonteminde tum gozlemler birlikte."""
    df = pd.concat([x.rename("x"), y.rename("y")], axis=1, join="inner").dropna()
    if len(df) < min_n:
        return 0.0
    r = _sira(df)
    if len(r) < min_n or r["x"].std() == 0 or r["y"].std() == 0:
        return 0.0
    v = r["x"].corr(r["y"])
    return 0.0 if pd.isna(v) else float(v)


# ---------------------------------------------------------------- Test 1-6 (C)

def test1_ic(ozellik: pd.Series, getiri: pd.Series) -> float:
    """Havuzlanmis Spearman IC."""
    return _spearman(ozellik, getiri)


def _bh(p: dict[str, float]) -> dict[str, float]:
    """Benjamini-Hochberg q degerleri."""
    if not p:
        return {}
    adlar = list(p)
    deger = np.array([p[a] for a in adlar], dtype=float)
    m = len(deger)
    sira = np.argsort(deger)
    q = np.empty(m)
    enkucuk = 1.0
    for i in range(m - 1, -1, -1):
        j = sira[i]
        enkucuk = min(enkucuk, deger[j] * m / (i + 1))
        q[j] = enkucuk
    return {a: float(min(q[i], 1.0)) for i, a in enumerate(adlar)}


def test2_anlamlilik(ozellikler: pd.DataFrame, getiri: pd.Series, n: int | None = None,
                     yontemler: dict[str, str] | None = None) -> dict[str, float]:
    """20 gunluk blok permutasyon + Benjamini-Hochberg. Donus: {degisken: q}.

    Kesitsel yontemde siralar her gun icinde alinir; istatistik gunluk kesitsel kovaryanslarin
    toplamidir. Tarih bloklari karistirilinca bu iliski bozulur (bos hipotez).

    Tarih bloklari tum hisseler icin birlikte karistirilir (kesitsel yapi korunur).
    Permutasyon sayisi config'den; MESA_PERMUTASYON ortam degiskeniyle azaltilabilir.
    """
    c = ayarlar()["degerlendirme"]
    n = int(n or os.getenv("MESA_PERMUTASYON", c["permutasyon"]))
    blok = int(c["blok_boyu"])
    rng = np.random.default_rng(int(c["tohum"]))
    p: dict[str, float] = {}
    for ad in ozellikler.columns:
        df = pd.concat([ozellikler[ad].rename("x"), getiri.rename("y")], axis=1, join="inner").dropna()
        if len(df) < MIN_GOZLEM:
            p[ad] = 1.0
            continue
        with olcum_yontemi((yontemler or {}).get(ad, ic_yontemi())):
            r = _sira(df)
        r = r - r.mean()
        if len(r) < MIN_GOZLEM:
            p[ad] = 1.0
            continue
        x = r["x"].unstack("kod").fillna(0.0)
        y = r["y"].unstack("kod").reindex(index=x.index, columns=x.columns).fillna(0.0)
        x_m, y_m = x.to_numpy(np.float64), y.to_numpy(np.float64)
        norm = math.sqrt(float((x_m ** 2).sum()) * float((y_m ** 2).sum()))
        if norm == 0:
            p[ad] = 1.0
            continue
        g = x_m @ y_m.T                       # g[i, t] = <x_i, y_t>
        t_say = g.shape[0]
        gozlenen = abs(float(np.trace(g)) / norm)
        bloklar = [np.arange(i, min(i + blok, t_say)) for i in range(0, t_say, blok)]
        sutun = np.arange(t_say)
        asan = 0
        kalan = n
        while kalan > 0:
            parti = min(kalan, 250)
            perm = np.stack([np.concatenate([bloklar[i] for i in rng.permutation(len(bloklar))])
                             for _ in range(parti)])
            istatistik = np.abs(g[perm, sutun].sum(axis=1) / norm)
            asan += int((istatistik >= gozlenen - 1e-12).sum())
            kalan -= parti
        p[ad] = (asan + 1) / (n + 1)
    return _bh(p)


def test3_istikrar(ozellik: pd.Series, getiri: pd.Series) -> tuple[float, float]:
    """6 aylik (126 islem gunu) pencerelerde IC listesi. Donus: (|ort|/std, isaret tutarliligi)."""
    df = pd.concat([ozellik.rename("x"), getiri.rename("y")], axis=1, join="inner").dropna()
    if len(df) < MIN_GOZLEM:
        return 0.0, 0.0
    tarihler = df.index.get_level_values("tarih")
    kodlar, _ = pd.factorize(tarihler, sort=True)
    pencere = kodlar // 126
    ic_listesi = []
    for _, parca in df.groupby(pencere):
        if len(parca) >= 200:
            ic_listesi.append(_spearman(parca["x"], parca["y"], min_n=200))
    if len(ic_listesi) < 2:
        return 0.0, 0.0
    ic = np.array(ic_listesi)
    std = ic.std(ddof=1)
    oran = float(abs(ic.mean()) / std) if std > 0 else 0.0
    isaret = np.sign(ic.mean())
    tutarlilik = float(np.mean(np.sign(ic) == isaret)) if isaret != 0 else 0.0
    return oran, tutarlilik


def test4_bozunma(ozellik_serisi: pd.Series, fiyatlar: dict) -> dict[int, float]:
    """Ufuk 1, 5, 10, 20, 60 icin IC."""
    sonuc = {}
    for h in ayarlar()["degerlendirme"]["ufuklar"]:
        sonuc[int(h)] = test1_ic(ozellik_serisi, ozellik.ileri_getiri(fiyatlar, int(h)))
    return sonuc


def test5_rejim(ozellik_serisi: pd.Series, getiri: pd.Series, rejim) -> dict[str, float]:
    """VIX <20 / 20-30 / >30 ve boga/ayi/yatay rejimlerinde ayri IC.

    rejim: index=tarih; tek sutunlu Series ya da birden cok etiket sutunlu DataFrame.
    """
    df = pd.concat([ozellik_serisi.rename("x"), getiri.rename("y")], axis=1, join="inner").dropna()
    if df.empty:
        return {}
    tablo = rejim.to_frame() if isinstance(rejim, pd.Series) else rejim
    tarihler = df.index.get_level_values("tarih")
    sonuc: dict[str, float] = {}
    for sutun in tablo.columns:
        etiket = tablo[sutun].reindex(tarihler).to_numpy()
        for deger in pd.unique(etiket):
            if deger is None or (isinstance(deger, float) and math.isnan(deger)):
                continue
            parca = df[etiket == deger]
            if len(parca) >= MIN_GOZLEM:
                sonuc[str(deger)] = _spearman(parca["x"], parca["y"])
    return sonuc


def test6_tekrar(ozellikler: pd.DataFrame, aktifler: list[str]) -> dict[str, str | None]:
    """|korelasyon| > 0,8 olan ciftlerde zayif olan isaretlenir.

    aktifler guclu olandan zayifa sirali verilmelidir. Donus: {degisken: tekrar ettigi ya da None}.
    """
    esik = float(ayarlar()["degerlendirme"]["korelasyon_esik"])
    if not aktifler:
        return {}
    kor = ozellikler[aktifler].corr(min_periods=MIN_GOZLEM)
    tutulan: list[str] = []
    sonuc: dict[str, str | None] = {}
    for a in aktifler:
        tekrar = next((b for b in tutulan
                       if pd.notna(kor.loc[a, b]) and abs(kor.loc[a, b]) > esik), None)
        sonuc[a] = tekrar
        if tekrar is None:
            tutulan.append(a)
    return sonuc


def bozulma_tespiti(ozellik_serisi: pd.Series, getiri: pd.Series,
                    uzun_ic: float, gun: int = 252) -> tuple[float, bool]:
    """Yasam dongusu (kilavuz 4.7): son `gun` islem gunundeki IC uzun donem IC ile kiyaslanir.

    Bozulma: son IC uzun donemle ters isaretli ya da gucunun yarisindan azini koruyor.
    Donus: (son_ic, bozulma_var_mi). Uzun donem IC esigin altindaysa bozulma aranmaz.
    """
    df = pd.concat([ozellik_serisi.rename("x"), getiri.rename("y")], axis=1, join="inner").dropna()
    if df.empty:
        return 0.0, False
    gunler = np.sort(pd.unique(df.index.get_level_values("tarih")))
    son = df[df.index.get_level_values("tarih") >= gunler[max(0, len(gunler) - gun)]]
    son_ic = _spearman(son["x"], son["y"])
    if abs(uzun_ic) < float(ayarlar()["degerlendirme"]["ic_esik"]):
        return son_ic, False
    return son_ic, bool(np.sign(son_ic) != np.sign(uzun_ic) or abs(son_ic) < 0.5 * abs(uzun_ic))


def golge_agirliklari(karneler: list[Karne]) -> tuple[dict[str, float], dict[str, int]]:
    """Golge mod (kilavuz 4.7): Test 1, 2, 3 ve 6'yi gecen ama agirlik almayan adaylar.

    Bu adaylar sinyale KATILMAZ; yalniz kanit birikimini izlemek icin ayri bir 'golge skor'
    hesaplanir. Agirlik |IC| x istikrar ile oranlanir.
    """
    secilen = [k for k in karneler if k.golge]
    ham = {k.degisken_id: abs(k.ic) * max(k.istikrar, 0.0) for k in secilen}
    toplam = sum(ham.values())
    if toplam <= 0:
        return {}, {}
    return ({d: round(v / toplam, 6) for d, v in ham.items()},
            {k.degisken_id: (1 if k.ic > 0 else -1) for k in secilen})


# ---------------------------------------------------------------- Test 7 (A)

_VARSAYILAN: Baglam | None = None


def _sharpe(r: np.ndarray, axis: int = -1) -> np.ndarray:
    ort = r.mean(axis=axis)
    std = r.std(axis=axis, ddof=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        s = np.where(std > 0, ort / std * math.sqrt(252), 0.0)
    return s


def _egitim_ic(b: Baglam, pencere_no: int, egitim: tuple, degisken: str) -> float:
    anahtar = ("egitim_ic", pencere_no, degisken)
    if anahtar not in b._onbellek:
        ufuk = int(ayarlar()["degerlendirme"]["ufuk"])
        bas, bit = pd.Timestamp(egitim[0]), pd.Timestamp(egitim[1])
        tarihler = b.z.index.get_level_values("tarih")
        gunler = np.sort(pd.unique(tarihler[(tarihler >= bas) & (tarihler <= bit)]))
        # Arindirma: egitimin son `ufuk` gununun ileri getirisi test donemine tasar.
        if len(gunler) > ufuk:
            bit = pd.Timestamp(gunler[-ufuk - 1])
        maske = (tarihler >= bas) & (tarihler <= bit)
        b._onbellek[anahtar] = _spearman(b.z.loc[maske, degisken], b.getiri)
    return b._onbellek[anahtar]


def _yontem_haritasi(b: Baglam) -> dict[str, str]:
    return {k["id"]: degisken_yontemi(k) for k in b.kayitlar}


def strateji_getirisi(b: Baglam, degiskenler: list[str]) -> pd.Series:
    """Test 7 icin walk-forward strateji getirisi (gunluk).

    Her pencerede agirlik ve isaretler yalniz egitim doneminden (|IC| ile) ogrenilir; test
    doneminde bilesik skoru pozitif olan hisseler esit agirlikla tutulur. Kesitsel yontemde
    getiri, evrenin esit agirlikli getirisine gore aktif getiridir (Sharpe -> bilgi orani);
    degisken yoksa 0. Havuz yonteminde taban tum hisselerin esit agirlikli getirisidir.
    """
    from mesa.backtest import pencereler

    anahtar = ("strateji", tuple(sorted(degiskenler)))
    if anahtar in b._onbellek:
        return b._onbellek[anahtar]
    tarihler = b.z.index.get_level_values("tarih")
    pen = pencereler(tarihler.min().date().isoformat(), tarihler.max().date().isoformat())
    aktif = ic_yontemi() == "kesitsel"
    parcalar = []
    for no, (eb, ebit, tb, tbit) in enumerate(pen):
        maske = (tarihler >= pd.Timestamp(tb)) & (tarihler <= pd.Timestamp(tbit))
        r1 = b.getiri1.reindex(b.z.index[maske])
        gunler = pd.Index(np.sort(pd.unique(tarihler[maske])), name="tarih")
        evren = r1.groupby(level="tarih").mean().reindex(gunler).fillna(0.0)
        # Kesitsel yontemde olculen sey aktif getiridir (secilen - evren ortalamasi): sinyal
        # hisseleri birbirine gore siralar, piyasanin yonunu degil. Degisken yoksa aktif getiri 0.
        taban = pd.Series(0.0, index=gunler) if aktif else evren
        if not degiskenler:
            parcalar.append(taban)
            continue
        ic = {}
        for d in degiskenler:
            with olcum_yontemi(_yontem_haritasi(b).get(d, ic_yontemi())):
                ic[d] = _egitim_ic(b, no, (eb, ebit), d)
        toplam = sum(abs(v) for v in ic.values())
        if toplam == 0:
            parcalar.append(taban if aktif else pd.Series(0.0, index=gunler))
            continue
        p = b.yuzdelik.loc[maske, list(ic)].fillna(0.5)
        s = sum(abs(ic[d]) / toplam * np.sign(ic[d]) * (2.0 * p[d] - 1.0) for d in ic)
        secili = r1[s > 0].groupby(level="tarih").mean().reindex(gunler)
        parcalar.append((secili - evren).fillna(0.0) if aktif else secili.fillna(0.0))
    sonuc = pd.concat(parcalar) if parcalar else pd.Series(dtype=float)
    sonuc = sonuc[~sonuc.index.duplicated(keep="first")].fillna(0.0)
    b._onbellek[anahtar] = sonuc
    return sonuc


def test7_marjinal_katki(aday: str, mevcut: list[str], baglam: Baglam | None = None,
                         n_bootstrap: int = 1000) -> tuple[float, tuple[float, float]]:
    """Walk-forward mevcut model vs model+aday; blok bootstrap %95 GA.
    Donus: (Sharpe farki, (alt, ust)).
    """
    b = baglam or _VARSAYILAN
    if b is None:
        raise RuntimeError("Test 7 icin once baglam_olustur() ile veri hazirlanmali.")
    r_eski = strateji_getirisi(b, list(mevcut))
    r_yeni = strateji_getirisi(b, list(mevcut) + [aday])
    ortak = r_eski.index.intersection(r_yeni.index)
    a = r_yeni.reindex(ortak).to_numpy(float)
    m = r_eski.reindex(ortak).to_numpy(float)
    if len(a) < 60:
        return 0.0, (0.0, 0.0)
    fark = float(_sharpe(a) - _sharpe(m))
    blok = int(ayarlar()["degerlendirme"]["blok_boyu"])
    t = len(a)
    rng = np.random.default_rng(int(ayarlar()["degerlendirme"]["tohum"]))
    blok_say = math.ceil(t / blok)
    baslar = rng.integers(0, t - blok + 1, size=(n_bootstrap, blok_say))
    idx = (baslar[:, :, None] + np.arange(blok)[None, None, :]).reshape(n_bootstrap, -1)[:, :t]
    farklar = _sharpe(a[idx], axis=1) - _sharpe(m[idx], axis=1)
    alt, ust = np.percentile(farklar, [2.5, 97.5])
    return round(fark, 6), (round(float(alt), 6), round(float(ust), 6))


# ---------------------------------------------------------------- Karne

def _testler_1_5(b: Baglam, d: str, c: dict) -> Karne:
    """Tek degisken icin Test 1, 3, 4, 5 ve bozulma tespiti (Test 2, 6, 7 topluca yapilir)."""
    k = Karne(d)
    k.ic = round(test1_ic(b.z[d], b.getiri), 6)
    k.istikrar, k.isaret_tutarlilik = (round(v, 6) for v in test3_istikrar(b.z[d], b.getiri))
    bozunma = test4_bozunma(b.z[d], b.fiyatlar)
    k.ic_bozunma = {f"{h}G": round(v, 6) for h, v in bozunma.items()}
    k.en_iyi_ufuk = max(bozunma, key=lambda h: abs(bozunma[h])) if bozunma else int(c["ufuk"])
    k.rejim_ic = {r: round(v, 6) for r, v in test5_rejim(b.z[d], b.getiri, b.rejim).items()}
    son_ic, k.bozulma = bozulma_tespiti(b.z[d], b.getiri, k.ic)
    k.son_ic = round(son_ic, 6)
    return k


def karneleri_uret(baglam: Baglam | None = None,
                   onceki_agirlik: dict[str, float] | None = None) -> list[Karne]:
    """Her aday icin 7 testi calistirip Karne listesi dondurur (karar = A'nin karar matrisi).

    Test 7, Test 1-6'dan gecen adaylara guclu olandan baslayarak sirayla uygulanir
    (ileri secim): her aday, o ana kadar kabul edilenlerden olusan modele eklenir.
    """
    global _VARSAYILAN
    b = baglam or baglam_olustur()
    _VARSAYILAN = b
    c = ayarlar()["degerlendirme"]
    yonler = {k["id"]: k.get("beklenen_yon") for k in b.kayitlar}
    idler = [k["id"] for k in b.kayitlar if k["id"] in b.z.columns]

    yontem = {k["id"]: degisken_yontemi(k) for k in b.kayitlar}
    karneler: dict[str, Karne] = {}
    for d in idler:
        with olcum_yontemi(yontem.get(d, ic_yontemi())):
            karneler[d] = _testler_1_5(b, d, c)

    for d, q in test2_anlamlilik(b.z[idler], b.getiri, yontemler=yontem).items():
        karneler[d].q_degeri = round(q, 6)

    sirali = sorted(idler, key=lambda d: abs(karneler[d].ic), reverse=True)
    anlamli = [d for d in sirali if karneler[d].q_degeri < float(c["q_izleme"])]
    for d, tekrar in test6_tekrar(b.z, anlamli).items():
        karneler[d].tekrar_ile = tekrar

    # Veri yeterliligi: haber/makro gibi kisa gecmisli degiskenler icin "elendi" demek yanlis olur.
    min_gun = int(c.get("min_gozlem_gun", 504))
    tarih_seviyesi = b.z.index.get_level_values("tarih")
    for d in idler:
        k = karneler[d]
        k.gozlem_gun = int(tarih_seviyesi[b.z[d].notna().to_numpy()].nunique())
        k.veri_durumu = ("yok" if k.gozlem_gun == 0 else
                         "birikiyor" if k.gozlem_gun < min_gun else "yeterli")
    on_karar = {d: (karar_ver(karneler[d], yonler.get(d)) if karneler[d].veri_durumu == "yeterli"
                    else Karar.VERI_BEKLENIYOR) for d in idler}
    # Evrimin acabildigi ek testler (config: degerlendirme.ek_testler). Yalniz sikilastirir.
    ek_testler = set(c.get("ek_testler") or [])
    for d in idler:
        if on_karar[d] in AKTIF_KARARLAR:
            if "son_yil_uyumu" in ek_testler and karneler[d].bozulma:
                on_karar[d] = Karar.IZLEME
            elif "uzun_gecmis" in ek_testler and karneler[d].gozlem_gun < 756:
                on_karar[d] = Karar.IZLEME
    mevcut: list[str] = []
    for d in sirali:
        k = karneler[d]
        if on_karar[d] in AKTIF_KARARLAR:
            k.marjinal_sharpe_farki, k.marjinal_guven_araligi = test7_marjinal_katki(d, mevcut, b)
            if (k.marjinal_sharpe_farki, tuple(k.marjinal_guven_araligi)) == (0.0, (0.0, 0.0)):
                k.marjinal_sharpe_farki = -1e-9   # veri yetersiz: katki kanitlanamadi
            k.karar = karar_ver(k, yonler.get(d))
            if k.karar in AKTIF_KARARLAR:
                mevcut.append(d)
        else:
            k.karar = on_karar[d]

    esik = float(c["ic_esik"])
    for d, k in karneler.items():
        k.testler = {
            "Test 1": abs(k.ic) >= esik,
            "Test 2": k.q_degeri < float(c["q_esik"]),
            "Test 3": k.istikrar >= float(c["istikrar_oran"])
                      and k.isaret_tutarlilik >= float(c["isaret_tutarlilik"]),
            "Test 4": any(abs(v) >= esik for v in k.ic_bozunma.values()),
            "Test 5": bool(guclu_rejimler(k)),
            "Test 6": k.tekrar_ile is None,
            "Test 7": (k.marjinal_sharpe_farki > 0 and k.marjinal_guven_araligi[0] > 0)
                      if on_karar[d] in AKTIF_KARARLAR else None,
        }

    agirliklar = agirliklari_hesapla(list(karneler.values()), onceki_agirlik)
    for d, k in karneler.items():
        k.agirlik = float(agirliklar.get(d, 0.0))
        t = k.testler
        k.golge = bool(k.agirlik == 0 and t["Test 1"] and t["Test 2"] and t["Test 3"] and t["Test 6"])
    return [karneler[d] for d in idler]
