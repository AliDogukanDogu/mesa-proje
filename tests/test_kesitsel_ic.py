"""Kesitsel IC (ic_yontemi: kesitsel) testleri."""

import numpy as np
import pandas as pd

from mesa import degerlendirme, ozellik


def _panel(gun=300, hisse=12, tohum=0):
    rng = np.random.default_rng(tohum)
    tarih = pd.bdate_range("2020-01-01", periods=gun)
    kod = [f"H{i}" for i in range(hisse)]
    idx = pd.MultiIndex.from_product([tarih, kod], names=["tarih", "kod"])
    return idx, rng


def test_piyasa_hareketi_kesitsel_ic_yi_bozmaz():
    """Her gun tum hisselere ortak bir sok eklenince havuz IC'si gurultuye bogulur,
    kesitsel IC ise hisseler arasi iliskiyi gorur."""
    idx, rng = _panel()
    x = pd.Series(rng.standard_normal(len(idx)), index=idx)
    piyasa = pd.Series(rng.standard_normal(300) * 20, index=idx.levels[0])
    y = -0.3 * x + rng.standard_normal(len(idx)) + piyasa.reindex(idx.get_level_values("tarih")).to_numpy()
    assert degerlendirme._spearman(x, y) < -0.2


def test_kesitsel_yuzdelik_gun_icinde_0_1_arasinda():
    idx, rng = _panel(gun=5, hisse=10)
    z = pd.DataFrame({"a": rng.standard_normal(len(idx))}, index=idx)
    p = degerlendirme.yuzdelik_tablosu(z)
    assert p["a"].between(0, 1).all()
    assert (p["a"].groupby(level="tarih").max() == 1.0).all()


def test_az_hisseli_gun_kesitsel_ic_ye_girmez():
    idx, rng = _panel(gun=200, hisse=3)
    x = pd.Series(rng.standard_normal(len(idx)), index=idx)
    assert degerlendirme._spearman(x, -x) == 0.0


def test_yeni_degiskenler_gecmise_bakar():
    tarih = pd.bdate_range("2020-01-01", periods=300)
    fiyat = pd.DataFrame({"kapanis": np.linspace(10, 40, 300), "hacim": 1.0}, index=tarih)
    g5 = ozellik.ham_degisken("getiri_5g", fiyat, {})
    m = ozellik.ham_degisken("momentum_12_1", fiyat, {})
    assert abs(g5.iloc[-1] - (40 / fiyat["kapanis"].iloc[-6] - 1)) < 1e-12
    assert abs(m.iloc[-1] - (fiyat["kapanis"].iloc[-22] / fiyat["kapanis"].iloc[-253] - 1)) < 1e-12
    assert m.iloc[:252].isna().all()


def test_piyasa_geneli_degisken_havuz_yontemiyle_olculur():
    assert degerlendirme.degisken_yontemi({"kaynak": "piyasa"}) == "havuz"
    assert degerlendirme.degisken_yontemi({"kaynak": "fiyat"}) == "kesitsel"
    assert degerlendirme.degisken_yontemi({"kaynak": "piyasa", "olcum": "kesitsel"}) == "kesitsel"


def test_rastgele_kontrol_her_hissede_farkli():
    tarih = pd.bdate_range("2020-01-01", periods=50)
    fiyat = pd.DataFrame({"kapanis": np.ones(50), "hacim": 1.0}, index=tarih)
    a = ozellik.ham_degisken("rastgele_kontrol", fiyat, {}, kod="AKBNK")
    b = ozellik.ham_degisken("rastgele_kontrol", fiyat, {}, kod="THYAO")
    assert not np.allclose(a, b)
    assert np.allclose(a, ozellik.ham_degisken("rastgele_kontrol", fiyat, {}, kod="AKBNK"))


def test_bozulma_ters_isarette_yakalanir():
    idx, rng = _panel(gun=600, hisse=10)
    x = pd.Series(rng.standard_normal(len(idx)), index=idx)
    t = idx.get_level_values("tarih")
    isaret = np.where(t < t.unique()[400], -1.0, 1.0)
    y = pd.Series(isaret * 0.5 * x.to_numpy() + rng.standard_normal(len(idx)), index=idx)
    uzun = degerlendirme._spearman(x[t < t.unique()[400]], y[t < t.unique()[400]])
    son_ic, bozuk = degerlendirme.bozulma_tespiti(x, y, uzun, gun=150)
    assert son_ic > 0 and bozuk
