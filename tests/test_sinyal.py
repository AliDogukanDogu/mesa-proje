"""M6 Sinyal motoru birim testleri. SORUMLU: A."""

from datetime import date

import pandas as pd

from mesa import sinyal
from mesa.tipler import Sonuc

GUN = date(2026, 11, 2)


def test_degisken_skoru_sinirlari():
    assert sinyal.degisken_skoru(1.0, 1) == 1.0
    assert sinyal.degisken_skoru(1.0, -1) == -1.0
    assert sinyal.degisken_skoru(0.5, 1) == 0.0
    assert sinyal.degisken_skoru(float("nan"), 1) == 0.0


def test_bilesik_skor_eksik_degisken_sifir_katki():
    assert sinyal.bilesik_skor({"a": 1.0}, {"a": 0.6, "b": 0.4}) == 0.6


def test_risk_ayari_oynaklikla_kuculur():
    assert sinyal.risk_ayari(0.8, 0.01, 0.02) == 0.8            # sakin piyasa: rho = 0
    assert abs(sinyal.risk_ayari(0.8, 0.04, 0.02) - 0.4) < 1e-12  # sigma 2 kat: rho = 1
    assert sinyal.risk_ayari(0.8, float("nan"), 0.02) == 0.8


def _piyasa(vix_son=18.0, xu_dusus=0.0, usd_artis=0.0):
    gunler = pd.bdate_range(end=pd.Timestamp(GUN), periods=10)
    xu = [100.0] * 5 + [100.0 * (1 + xu_dusus)] * 5
    usd = [30.0] * 5 + [30.0 * (1 + usd_artis)] * 5
    return pd.DataFrame({"VIX": [18.0] * 9 + [vix_son], "XU100": xu, "USDTRY": usd}, index=gunler)


def test_rejim_bayragi():
    assert not sinyal.rejim_aktif_mi(_piyasa(), GUN)
    assert sinyal.rejim_aktif_mi(_piyasa(vix_son=35), GUN)
    assert sinyal.rejim_aktif_mi(_piyasa(xu_dusus=-0.06), GUN)
    assert sinyal.rejim_aktif_mi(_piyasa(usd_artis=0.04), GUN)


def _hesapla(yuzdelik, agirlik, isaret=None, s20=0.01, med=0.01, rejim=False, tuzak=False):
    isaret = isaret or {k: 1 for k in agirlik}
    return sinyal.sinyal_hesapla("AKBNK", GUN, yuzdelik, isaret, agirlik, s20, med, rejim, tuzak)


def test_guclu_al_ve_katkilar():
    s = _hesapla({"a": 1.0, "b": 0.95, "c": 0.9}, {"a": 0.4, "b": 0.3, "c": 0.3})
    assert s.sonuc == Sonuc.GUCLU_AL
    assert s.ayarli_skor > 0.5
    assert [k for k, _ in s.katkilar] == ["a", "b", "c"]


def test_yuksek_oynaklikta_temkinli_al():
    s = _hesapla({"a": 1.0, "b": 1.0}, {"a": 0.5, "b": 0.5}, s20=0.016, med=0.01)
    assert s.ayarli_skor > 0.5
    assert s.sonuc == Sonuc.TEMKINLI_AL


def test_kural_sirasi_rejim_tuzak_uyum():
    tam = {"a": 1.0, "b": 1.0}
    w = {"a": 0.5, "b": 0.5}
    assert _hesapla(tam, w, rejim=True).sonuc == Sonuc.DEVRE_DISI
    assert _hesapla(tam, w, tuzak=True).sonuc == Sonuc.TUZAK
    # S = 0,8 - 0,1 - 0,05 = 0,65 > 0,5 ama degiskenlerin yalniz 1/3'u ayni yonde -> BEKLE
    dagnik = _hesapla({"a": 1.0, "b": 0.0, "c": 0.25}, {"a": 0.8, "b": 0.1, "c": 0.1})
    assert dagnik.sonuc == Sonuc.BEKLE


def test_sat_ve_bekle():
    w = {"a": 0.5, "b": 0.5}
    assert _hesapla({"a": 0.0, "b": 0.0}, w).sonuc == Sonuc.SAT
    assert _hesapla({"a": 0.6, "b": 0.5}, w).sonuc == Sonuc.BEKLE


def test_aktif_degisken_yoksa_bekle():
    s = _hesapla({}, {})
    assert (s.skor, s.sonuc, s.katkilar) == (0.0, Sonuc.BEKLE, [])
