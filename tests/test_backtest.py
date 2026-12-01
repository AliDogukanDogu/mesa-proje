"""M7 Backtest birim testleri: pencereler, simulasyon, metrikler, hold-out kilidi. SORUMLU: A."""

import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from mesa import backtest
from mesa.tipler import Islem


def test_pencereler_en_az_17_ve_bitisik():
    p = backtest.pencereler("2014-01-02", "2025-10-31")
    assert len(p) >= 17
    assert p[0][2] == "2017-01-02"
    for onceki, sonraki in zip(p, p[1:]):
        assert pd.Timestamp(sonraki[2]) - pd.Timestamp(onceki[3]) == pd.Timedelta(days=1)
    assert p[-1][3] <= "2025-10-31"


def _fiyat():
    gunler = pd.bdate_range("2026-01-05", periods=30)
    k = 100.0 + np.arange(30)
    return pd.DataFrame({"acilis": k, "yuksek": k + 1, "dusuk": k - 1, "kapanis": k,
                         "hacim": 1e6}, index=gunler)


def _sinyaller(gunler):
    satirlar = [(gunler[15], "Güçlü AL", 0.8)] + [(gunler[i], "BEKLE", 0.3) for i in range(16, 20)]
    satirlar.append((gunler[20], "SAT / azalt", -0.7))
    return pd.DataFrame([{"tarih": t, "kod": "AKBNK", "sonuc": s, "ayarli_skor": v}
                         for t, s, v in satirlar])


def test_sinyal_ertesi_acilista_islenir_ve_sat_ile_cikar():
    f = _fiyat()
    islemler = backtest.islemleri_simule_et(_sinyaller(f.index), {"AKBNK": f})
    assert len(islemler) == 1
    i = islemler[0]
    assert (i.giris_fiyati, i.cikis_fiyati, i.cikis_nedeni) == (116.0, 121.0, "SAT")
    assert abs(i.getiri - (121 * 0.998 / (116 * 1.002) - 1)) < 1e-6
    assert 0 < i.agirlik <= 1.0


def test_zarar_kes():
    f = _fiyat()
    f.loc[f.index[18], "dusuk"] = 100.0     # stop = 116 - 2 x ATR(2) = 112
    i = backtest.islemleri_simule_et(_sinyaller(f.index), {"AKBNK": f})[0]
    assert (i.cikis_nedeni, i.cikis_fiyati) == ("zarar-kes", 112.0)


def test_metrikler():
    egri = pd.Series([100.0, 110.0, 99.0, 121.0], index=pd.bdate_range("2026-01-05", periods=4))
    gun = date(2026, 1, 5)
    islemler = [Islem("A", gun, 1, gun, 1, g, "SAT") for g in (0.1, -0.1, 0.2)]
    m = backtest.metrikleri_hesapla(egri, islemler, None)
    assert m.islem_sayisi == 3
    assert abs(m.isabet_orani - 2 / 3) < 1e-3
    assert abs(m.kar_faktoru - 3.0) < 1e-6
    assert abs(m.max_dusus - (99 / 110 - 1)) < 1e-4


def test_holdout_ikinci_calistirmada_uyarir(gecici_veri):
    kilit = gecici_veri / "holdout_kilit.json"
    kilit.write_text(json.dumps({"tarih": "2026-11-11T10:00:00", "karar": "kullanılmaz",
                                 "metrikler": {"isabet_orani": 0.5, "kar_faktoru": 1.1,
                                               "sharpe": 0.3, "max_dusus": -0.2,
                                               "islem_sayisi": 80}}), encoding="utf-8")
    with pytest.warns(UserWarning, match="zaten calistirildi"):
        m = backtest.holdout_calistir()
    assert m.sharpe == 0.3
    assert len(json.loads(kilit.read_text(encoding="utf-8"))["tekrar_denemeleri"]) == 1
