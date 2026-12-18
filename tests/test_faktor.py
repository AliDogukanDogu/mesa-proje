"""Faktor modeli: ileriye bakmama, siralama kurallari, aylik sinav."""

import numpy as np
import pandas as pd

from mesa import faktor
from mesa.tipler import Sonuc


def _fiyat(n=400, egim=0.0, tohum=0):
    rng = np.random.default_rng(tohum)
    idx = pd.bdate_range("2020-01-01", periods=n)
    return pd.Series(100 * np.exp(np.cumsum(egim + rng.normal(0, 0.01, n))), index=idx)


def test_faktorler_gelecege_bakmaz():
    c = _fiyat()
    usd = _fiyat(tohum=9)
    temel = pd.DataFrame({"net_kar_ttm": [10.0, 12.0], "ozkaynak": [50.0, 55.0], "roe": [0.2, 0.22],
                          "kar_buyume": [0.1, 0.2], "odenmis_sermaye": [1.0, 1.0]},
                         index=pd.to_datetime(["2020-05-15", "2020-11-15"]))
    a = faktor.hisse_faktorleri(c, temel, usd)
    c2 = c.copy()
    c2.iloc[-1] *= 3
    b = faktor.hisse_faktorleri(c2, temel, usd)
    pd.testing.assert_frame_equal(a.iloc[:-1], b.iloc[:-1])
    assert a.loc["2020-05-14", "karlilik"] != a.loc["2020-05-14", "karlilik"]      # yayindan once NaN
    assert a.loc["2020-05-15", "karlilik"] == 0.2
    assert a.loc["2020-12-31", "kar_surprizi"] == 0.2                                # yeni aciklama
    assert np.isnan(a.loc[a.index[-1], "kar_surprizi"])                              # 92 gun gecti


def test_siralama_kurallari_20_hissede_2_2_4():
    idx = pd.MultiIndex.from_product([[pd.Timestamp("2026-12-15")], [f"H{i:02d}" for i in range(20)]],
                                     names=["tarih", "kod"])
    skor = pd.Series(np.linspace(-0.5, 0.5, 20), index=idx)
    k = faktor.kararlar(skor).value_counts().to_dict()
    assert k == {Sonuc.BEKLE.value: 12, Sonuc.SAT.value: 4, Sonuc.GUCLU_AL.value: 2,
                 Sonuc.TEMKINLI_AL.value: 2}
    assert faktor.kararlar(skor)[(pd.Timestamp("2026-12-15"), "H19")] == Sonuc.GUCLU_AL.value


def test_skor_ilan_edilen_isareti_kullanir():
    idx = pd.MultiIndex.from_product([[pd.Timestamp("2026-01-02")], list("ABCDEF")], names=["tarih", "kod"])
    p = pd.DataFrame({"momentum": [1, 2, 3, 4, 5, 6], "geri_donus": [1, 2, 3, 4, 5, 6]}, index=idx, dtype=float)
    s, _ = faktor.skorla(p[["momentum"]], 1)
    assert s.idxmax()[1] == "F"
    s, _ = faktor.skorla(p[["geri_donus"]], 1)                                      # isaret -1
    assert s.idxmax()[1] == "A"


def test_aylik_sinav_ileriye_bakmaz_ve_maliyet_duser():
    tarihler = pd.bdate_range("2021-01-01", "2021-06-30")
    kodlar = [f"H{i}" for i in range(10)]
    kapanis = pd.DataFrame({k: 100 * (1 + 0.001 * i) ** np.arange(len(tarihler)) for i, k in enumerate(kodlar)},
                           index=tarihler)
    # skor = hisse no (H9 en yuksek) => AL sepeti en hizli yukselen hisseler
    skor = pd.Series({(t, k): i for t in tarihler for i, k in enumerate(kodlar)}, dtype=float)
    skor.index.names = ["tarih", "kod"]
    piyasa = pd.DataFrame({"XU100": kapanis.mean(axis=1), "USDTRY": 10.0}, index=tarihler)
    a = faktor.aylik_sinav(skor, kapanis, piyasa, "2021-01-01", "2021-06-30", 0.0)
    assert len(a) == 4 and a["ay"].iloc[0] == "2021-02" and (a["al"] > a["evren"]).all() and (a["sat"] < a["evren"]).all()
    assert a["al_hisseler"].iloc[0] == "H8,H9"
    b = faktor.aylik_sinav(skor, kapanis, piyasa, "2021-01-01", "2021-06-30", 0.01)
    assert b["al"].iloc[0] < a["al"].iloc[0] and abs(b["al"].iloc[1] - a["al"].iloc[1]) < 1e-12
    o = faktor.ozet(a)
    assert o["evreni_gecen_ay_orani"] == 1.0 and o["kat"]["usd"] == 1.0


def test_odenmis_sermaye_yoksa_pay_adedi_kullanilir():
    c = _fiyat()
    temel = pd.DataFrame({"net_kar_ttm": [10.0], "ozkaynak": [50.0], "roe": [0.2], "kar_buyume": [0.1]},
                         index=pd.to_datetime(["2020-05-15"]))
    a = faktor.hisse_faktorleri(c, temel, _fiyat(tohum=3))
    assert a["deger_kar"].isna().all()                                               # banka: kalem yok
    b = faktor.hisse_faktorleri(c, temel, _fiyat(tohum=3), pay_adedi=2.0)
    assert abs(b.loc["2020-06-01", "deger_kar"] - 10.0 / (c.loc["2020-06-01"] * 2.0)) < 1e-12


def test_pay_adetleri_dosyasi(gecici_veri, monkeypatch):
    import yfinance

    from mesa import veri

    class Sahte:
        fast_info = {"shares": 5.2e9}

    monkeypatch.setattr(yfinance, "Ticker", lambda k: Sahte())
    assert veri.pay_adetlerini_guncelle(["AKBNK"]) == {"AKBNK": 5.2e9}
    assert veri.pay_adetleri() == {"AKBNK": 5.2e9}


def test_deger_bankalar_icinde_ayri_siralanir(monkeypatch):
    from mesa import temel

    monkeypatch.setattr(temel, "banka_mi", lambda k: k.startswith("B"))
    idx = pd.MultiIndex.from_product([[pd.Timestamp("2026-01-02")], ["B1", "B2", "S1", "S2", "S3", "S4"]],
                                     names=["tarih", "kod"])
    p = pd.DataFrame({"deger_defter": [5.0, 4.0, 0.4, 0.3, 0.2, 0.1]}, index=idx)
    q = faktor._deger_sektor_icinde(p)["deger_defter"]
    assert q.loc[(pd.Timestamp("2026-01-02"), "B1")] == 1.0 and q.loc[(pd.Timestamp("2026-01-02"), "S1")] == 1.0


def test_agirlikli_skor_momentuma_yarim_agirlik_verir():
    """Agirlik verilince bilesik skor agirlikli ortalamadir; verilmezse esit ortalama."""
    import pandas as pd

    idx = pd.MultiIndex.from_product([[pd.Timestamp("2024-01-02")], [f"H{i}" for i in range(6)]],
                                     names=["tarih", "kod"])
    p = pd.DataFrame({"momentum": [1, 2, 3, 4, 5, 6], "deger_defter": [6, 5, 4, 3, 2, 1],
                      "deger_kar": [6, 5, 4, 3, 2, 1]}, index=idx, dtype=float)
    esit, _ = faktor.skorla(p, 1)
    yarim, katki = faktor.skorla(p, 1, {"momentum": 0.5, "deger_defter": 0.25, "deger_kar": 0.25})
    # esitte deger agir basar (2/3): en yuksek momentumlu hisse en dusuk skoru alir
    assert esit.idxmin()[1] == "H5"
    # 1/2-1/2: skor = momentum katkisinin yarisi + iki deger katkisinin ortalamasinin yarisi
    beklenen = 0.5 * katki["momentum"] + 0.25 * katki["deger_defter"] + 0.25 * katki["deger_kar"]
    assert (yarim - beklenen.loc[yarim.index]).abs().max() < 1e-12
    assert set(katki.columns) == {"momentum", "deger_defter", "deger_kar"}


def test_config_agirliklari_okunur():
    w = faktor.agirliklar()
    assert w["momentum"] == 0.5 and w["deger_defter"] + w["deger_kar"] == 0.5
