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
from mesa.ayarlar import ayarlar, hisse_kodlari, hisseler
from mesa.tipler import Karne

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


def yuzdelik_tablosu(z: pd.DataFrame, pencere: int = 252) -> pd.DataFrame:
    """Her hisse ve degisken icin son `pencere` gundeki yuzdelik sira (yalniz gecmisle).

    ozellik.yuzdelik_sira ile ayni tanim (deger <= bugunku degerlerin orani); hiz icin
    pandas'in kayan sira fonksiyonu kullanilir.
    """
    if z.empty:
        return z.copy()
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
                   makro: dict[str, pd.Series] | None = None) -> Baglam:
    """Veritabanindan (ya da verilen tablolardan) degerlendirme baglamini kurar.

    kesim: bu tarih ve sonrasi hic kullanilmaz (hold-out disiplini).
    """
    if fiyatlar is None:
        fiyatlar = {k: veri.fiyat_oku(k) for k in hisse_kodlari()}
    if piyasa is None:
        piyasa = {k: veri.fiyat_oku(k) for k in hisseler()["piyasa_serileri"]}
    fiyatlar = {k: _kes(v, kesim) for k, v in fiyatlar.items() if v is not None and not v.empty}
    piyasa = {k: _kes(v, kesim) for k, v in piyasa.items() if v is not None}
    if makro is None:
        gun = kesim or date.today()
        makro = {s: veri.makro_oku(s, gun) for s in ("politika_faizi", "tufe", "tuketici_guven")}
    if degisken_listesi is None:
        degisken_listesi = kayit.dogrula(kayit.degiskenleri_oku())

    z = ozellik.ozellik_tablosu(fiyatlar=fiyatlar, piyasa=piyasa, makro=makro,
                                degisken_listesi=degisken_listesi)
    ufuk = int(ayarlar()["degerlendirme"]["ufuk"])
    piyasa_df = pd.DataFrame({k: v["kapanis"] for k, v in piyasa.items()
                              if not v.empty and "kapanis" in v}).sort_index()
    return Baglam(
        fiyatlar=fiyatlar,
        piyasa=piyasa_df,
        z=z,
        yuzdelik=yuzdelik_tablosu(z),
        getiri=ozellik.ileri_getiri(fiyatlar, ufuk),
        getiri1=ozellik.ileri_getiri(fiyatlar, 1),
        rejim=rejim_tablosu(piyasa_df),
        kayitlar=degisken_listesi,
        kesim=kesim,
    )


def _spearman(x: pd.Series, y: pd.Series, min_n: int = MIN_GOZLEM) -> float:
    """Havuzlanmis (tum tarih x hisse) Spearman korelasyonu."""
    df = pd.concat([x.rename("x"), y.rename("y")], axis=1, join="inner").dropna()
    if len(df) < min_n:
        return 0.0
    r = df.rank()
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


def test2_anlamlilik(ozellikler: pd.DataFrame, getiri: pd.Series, n: int | None = None) -> dict[str, float]:
    """20 gunluk blok permutasyon + Benjamini-Hochberg. Donus: {degisken: q}.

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
        r = df.rank()
        r = r - r.mean()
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
            r = parca.rank()
            v = r["x"].corr(r["y"])
            if pd.notna(v):
                ic_listesi.append(float(v))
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
                r = parca.rank()
                v = r["x"].corr(r["y"])
                sonuc[str(deger)] = 0.0 if pd.isna(v) else float(v)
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


def strateji_getirisi(b: Baglam, degiskenler: list[str]) -> pd.Series:
    """Test 7 icin walk-forward strateji getirisi (gunluk).

    Her pencerede agirlik ve isaretler yalniz egitim doneminden (|IC| ile) ogrenilir; test
    doneminde bilesik skoru pozitif olan hisseler esit agirlikla tutulur. Degisken yoksa
    karsilastirma tabani tum hisselerin esit agirlikli getirisidir.
    """
    from mesa.backtest import pencereler

    anahtar = ("strateji", tuple(sorted(degiskenler)))
    if anahtar in b._onbellek:
        return b._onbellek[anahtar]
    tarihler = b.z.index.get_level_values("tarih")
    pen = pencereler(tarihler.min().date().isoformat(), tarihler.max().date().isoformat())
    parcalar = []
    for no, (eb, ebit, tb, tbit) in enumerate(pen):
        maske = (tarihler >= pd.Timestamp(tb)) & (tarihler <= pd.Timestamp(tbit))
        r1 = b.getiri1.reindex(b.z.index[maske])
        gunler = pd.Index(np.sort(pd.unique(tarihler[maske])), name="tarih")
        if not degiskenler:
            parcalar.append(r1.groupby(level="tarih").mean().reindex(gunler).fillna(0.0))
            continue
        ic = {d: _egitim_ic(b, no, (eb, ebit), d) for d in degiskenler}
        toplam = sum(abs(v) for v in ic.values())
        if toplam == 0:
            parcalar.append(pd.Series(0.0, index=gunler))
            continue
        p = b.yuzdelik.loc[maske, list(ic)].fillna(0.5)
        s = sum(abs(ic[d]) / toplam * np.sign(ic[d]) * (2.0 * p[d] - 1.0) for d in ic)
        secili = r1[s > 0]
        parcalar.append(secili.groupby(level="tarih").mean().reindex(gunler).fillna(0.0))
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

    karneler: dict[str, Karne] = {}
    for d in idler:
        k = Karne(d)
        k.ic = round(test1_ic(b.z[d], b.getiri), 6)
        k.istikrar, k.isaret_tutarlilik = (round(v, 6) for v in test3_istikrar(b.z[d], b.getiri))
        bozunma = test4_bozunma(b.z[d], b.fiyatlar)
        k.ic_bozunma = {f"{h}G": round(v, 6) for h, v in bozunma.items()}
        k.en_iyi_ufuk = max(bozunma, key=lambda h: abs(bozunma[h])) if bozunma else int(c["ufuk"])
        k.rejim_ic = {r: round(v, 6) for r, v in test5_rejim(b.z[d], b.getiri, b.rejim).items()}
        karneler[d] = k

    for d, q in test2_anlamlilik(b.z[idler], b.getiri).items():
        karneler[d].q_degeri = round(q, 6)

    sirali = sorted(idler, key=lambda d: abs(karneler[d].ic), reverse=True)
    anlamli = [d for d in sirali if karneler[d].q_degeri < float(c["q_izleme"])]
    for d, tekrar in test6_tekrar(b.z, anlamli).items():
        karneler[d].tekrar_ile = tekrar

    on_karar = {d: karar_ver(karneler[d], yonler.get(d)) for d in idler}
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
    return [karneler[d] for d in idler]
