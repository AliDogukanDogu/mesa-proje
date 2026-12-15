"""Sektor kategorileri, kategoriye ozgu degiskenler ve bayram kuklasi."""

import numpy as np
import pandas as pd
import pytest

from mesa import ayarlar, kayit, ozellik


def test_her_hisse_tek_kategoride():
    kategoriler = ayarlar.sektorler()["kategoriler"]
    hepsi = [h for k in kategoriler.values() for h in k["hisseler"]]
    assert sorted(hepsi) == sorted(ayarlar.hisse_kodlari())
    assert ayarlar.kategori("AKBNK") == "finans" and ayarlar.kategori("THYAO") == "ulastirma"
    assert ayarlar.kategori("YOKYOK") is None
    seriler = ayarlar.tum_piyasa_serileri()
    assert {"XU100", "VIX", "USDTRY"} <= set(seriler) and seriler["XBANK"] == "XBANK.IS"
    for k in kategoriler.values():
        assert k["endeks"] in seriler


def test_her_kategorinin_ozel_degiskeni_var():
    kayitlar = [k for k in kayit.degiskenleri_oku() if k["kaynak"] == "sektor"]
    kategoriler = {k.get("kategori") for k in kayitlar}
    assert set(ayarlar.sektorler()["kategoriler"]) <= kategoriler
    for k in kayitlar:
        assert k["surucu"]["seri"] and k["surucu"]["donusum"]
        if k["kategori"] != "hepsi":
            assert k["olcum"] == "havuz"        # az hisseli sektor: kesitsel siralama yapilamaz


def _seri(degerler, gunler):
    return pd.DataFrame({"kapanis": np.asarray(degerler, dtype=float)}, index=gunler)


def test_sektor_goreli_ve_kategori_yalitimi():
    gunler = pd.bdate_range("2025-01-01", periods=60)
    hisse = _seri(np.linspace(100, 130, 60), gunler)
    piyasa = {"XBANK": _seri(np.linspace(100, 110, 60), gunler)}
    g = ozellik.ham_degisken("sektor_goreli_20g", hisse, piyasa, kod="AKBNK")
    beklenen = hisse["kapanis"].pct_change(20) - piyasa["XBANK"]["kapanis"].pct_change(20)
    pd.testing.assert_series_equal(g, beklenen, check_names=False)
    # finans degiskeni havacilik hissesinde tanimsiz
    piyasa["USDTRY"] = _seri(np.linspace(30, 35, 60), gunler)
    assert ozellik.ham_degisken("fin_usdtry_20g", hisse, piyasa, kod="THYAO").isna().all()
    assert ozellik.ham_degisken("fin_usdtry_20g", hisse, piyasa, kod="GARAN").notna().any()
    assert ozellik.ham_degisken("ulas_usdtry_20g", hisse, piyasa, kod="THYAO").notna().any()


def test_crack_spread_formulu():
    gunler = pd.bdate_range("2025-01-01", periods=30)
    piyasa = {"BENZIN": _seri([2.5] * 30, gunler), "DIZEL": _seri([2.8] * 30, gunler),
              "BRENT": _seri([80.0] * 29 + [70.0], gunler)}
    s = ozellik._surucu_serisi("crack", "TUPRS", piyasa, {}, None, gunler)
    assert s.iloc[0] == pytest.approx((2 * 2.5 + 2.8) / 3 * 42 - 80)
    d = ozellik.ham_degisken("enerji_crack_20g", _seri([1.0] * 30, gunler), piyasa, kod="TUPRS")
    assert d.iloc[-1] == pytest.approx(10.0)          # Brent 10$ dustu -> marj 10$ artti


def test_banka_net_faiz_marji_temelden():
    gunler = pd.bdate_range("2025-06-02", periods=40)
    temel = pd.DataFrame({"faaliyet_kari_ttm": [50.0, 60.0], "toplam_varlik": [1000.0, 1000.0]},
                         index=pd.DatetimeIndex(["2025-05-20", "2025-07-01"]))
    s = ozellik.ham_degisken("fin_net_faiz_marji", _seri([1.0] * 40, gunler), {}, temel=temel,
                             kod="AKBNK")
    assert s["2025-06-30"] == pytest.approx(0.05) and s["2025-07-01"] == pytest.approx(0.06)


def test_bayram_kuklasi_ay_takvimini_izler():
    gunler = pd.bdate_range("2024-03-01", "2024-07-31")
    k = ozellik.ham_degisken("takvim_bayram", _seri(np.ones(len(gunler)), gunler), {})
    assert k["2024-04-08"] == 1.0          # Ramazan Bayrami 10-12 Nisan 2024
    assert k["2024-06-14"] == 1.0          # Kurban Bayrami 16-19 Haziran 2024
    assert k["2024-03-12"] == 0.0 and k["2024-07-03"] == 0.0
