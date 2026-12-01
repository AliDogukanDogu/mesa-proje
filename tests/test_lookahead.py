"""Gelecege bakma regresyon testi (SRS FG-03, kabul olcutu B4). SORUMLU: A.

Veriye yeni gunler eklendiginde gecmis gunlerin sinyali degismemelidir. Degisirse ozellik,
yuzdelik, oynaklik ya da rejim hesaplarindan biri gelecegi goruyor demektir.
"""

import pandas as pd

from mesa import backtest, degerlendirme, kayit

DEGISKENLER = ("z_sapma_20", "rsi_14", "vix_seviye", "beta_60")


def test_yeni_veri_eski_sinyalleri_degistirmez(sentetik_piyasa):
    fiyatlar, piyasa = sentetik_piyasa(700)
    liste = [k for k in kayit.degiskenleri_oku() if k["id"] in DEGISKENLER]
    kesim = fiyatlar["AKBNK"].index[600]
    kisa = degerlendirme.baglam_olustur(
        {k: v.loc[:kesim] for k, v in fiyatlar.items()},
        {k: v.loc[:kesim] for k, v in piyasa.items()}, makro={}, degisken_listesi=liste)
    uzun = degerlendirme.baglam_olustur(fiyatlar, piyasa, makro={}, degisken_listesi=liste)

    agirlik = {"z_sapma_20": 0.4, "rsi_14": 0.3, "beta_60": 0.3}
    isaret = {"z_sapma_20": -1, "rsi_14": -1, "beta_60": 1}
    bas = fiyatlar["AKBNK"].index[400]
    a = backtest.sinyal_tablosu(kisa, agirlik, isaret, bas, kesim)
    b = backtest.sinyal_tablosu(uzun, agirlik, isaret, bas, kesim)
    assert len(a) == 3 * 201
    pd.testing.assert_frame_equal(a.reset_index(drop=True), b.reset_index(drop=True))
