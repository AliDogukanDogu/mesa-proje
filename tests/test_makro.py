"""TCMB EVDS 3 makro verisi ve backtest nakit getirisi. Internete cikilmaz."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from mesa import anahtarlar, backtest, makro, veri
from mesa.tipler import Islem


@pytest.fixture(autouse=True)
def yalitim(tmp_path, monkeypatch):
    monkeypatch.delenv("EVDS_API_KEY", raising=False)
    monkeypatch.setattr(anahtarlar, "ENV_YOLU", tmp_path / ".env")
    monkeypatch.setattr(anahtarlar, "_streamlit_sirri", lambda ad: None)


def test_evds_gunluk_ve_aylik_cozumleme():
    gunluk = {"items": [{"Tarih": "02-01-2026", "TP_APIFON4": "38.0"},
                        {"Tarih": "05-01-2026", "TP_APIFON4": None},
                        {"Tarih": "06-01-2026", "TP_APIFON4": "37,5"}]}
    s = makro.evds_coz(gunluk, "TP.APIFON4")
    assert list(s) == [38.0, 37.5] and s.index[0] == pd.Timestamp("2026-01-02")
    aylik = makro.evds_coz({"items": [{"Tarih": "2025-11", "TP_FG_J0": "100"}]}, "TP.FG.J0")
    assert aylik.index[0] == pd.Timestamp("2025-11-01")
    with pytest.raises(makro.EvdsHatasi):
        makro.evds_coz({"hata": 1}, "TP.FG.J0")


def test_yillik_yuzde_donusumu():
    endeks = pd.Series(np.r_[np.full(12, 100.0), 150.0],
                       index=pd.date_range("2024-01-01", periods=13, freq="MS"))
    y = makro.donustur(endeks, "yillik_yuzde")
    assert len(y) == 1 and y.iloc[0] == pytest.approx(50.0)


def test_anahtarsiz_evds_acik_hata_verir():
    with pytest.raises(makro.EvdsHatasi, match="EVDS_API_KEY"):
        makro.evds_cek("TP.FG.J0", date(2026, 1, 1), date(2026, 2, 1))


def test_makro_guncelle_baslikta_anahtar_ve_yayin_gecikmesi(gecici_veri, monkeypatch):
    monkeypatch.setenv("EVDS_API_KEY", "evds-test-anahtari")
    istekler = []

    class Yanit:
        status_code = 200
        headers = {"content-type": "application/json"}
        text = "{}"

        def __init__(self, veri_):
            self._v = veri_

        def json(self):
            return self._v

        def raise_for_status(self):
            pass

    def get(adres, headers=None, timeout=None):
        istekler.append((adres, headers))
        assert "key=" not in adres and headers["key"] == "evds-test-anahtari"
        assert adres.startswith("https://evds3.tcmb.gov.tr/igmevdsms-dis/series=")
        if "TP.APIFON4" in adres:
            return Yanit({"items": [{"Tarih": "01-12-2026", "TP_APIFON4": "38"}]})
        if "TP.FG.J0" in adres:
            return Yanit({"items": [{"Tarih": f"{2025 + (m // 12)}-{m % 12 + 1}", "TP_FG_J0": str(100 + m)}
                                    for m in range(13)]})
        return Yanit({"items": [{"Tarih": "2026-11", "TP_TG2_Y01": "84.8"}]})

    monkeypatch.setattr(makro.requests.Session, "get", lambda self, *a, **k: get(*a, **k))
    sonuc = makro.makro_guncelle(date(2025, 1, 1))
    assert sonuc == {"politika_faizi": 1, "tufe": 1, "tuketici_guven": 1}
    # TUFE Ocak 2026 degeri ancak 34 gun sonra (4 Subat) kullanilabilir
    assert veri.makro_oku("tufe", date(2026, 2, 3)).empty
    assert veri.makro_oku("tufe", date(2026, 2, 4)).iloc[0] == pytest.approx(12.0)
    assert veri.makro_oku("politika_faizi", date(2026, 12, 2)).iloc[0] == 38.0


def test_html_donerse_acik_hata(monkeypatch):
    monkeypatch.setenv("EVDS_API_KEY", "x" * 10)

    class Html:
        status_code = 200
        headers = {"content-type": "text/html"}
        text = "<!doctype html><html></html>"

        def raise_for_status(self):
            pass

    monkeypatch.setattr(makro.requests, "get", lambda *a, **k: Html())
    with pytest.raises(makro.EvdsHatasi, match="HTML"):
        makro.evds_cek("TP.FG.J0", date(2026, 1, 1), date(2026, 2, 1))


def test_nakit_getirisi_bos_sermayeye_islenir():
    gunler = pd.bdate_range("2025-01-01", periods=252)
    faiz = pd.Series(0.40, index=gunler)
    bos = backtest.ozsermaye_egrisi([], gunler=gunler, nakit_faiz=faiz)
    assert bos.iloc[-1] / bos.iloc[0] == pytest.approx(1.40, rel=0.01)
    # Sermayenin tamami pozisyondayken nakit faizi islemez
    islem = Islem(kod="X", giris_tarihi=gunler[0].date(), giris_fiyati=1, cikis_tarihi=gunler[-1].date(),
                  cikis_fiyati=1, getiri=0.0, cikis_nedeni="sure", agirlik=1.0)
    dolu = backtest.ozsermaye_egrisi([islem], gunler=gunler, nakit_faiz=faiz)
    assert dolu.iloc[-1] / dolu.iloc[0] == pytest.approx(1.0, abs=0.01)
    # Nakit verilmezse eski davranis
    assert backtest.ozsermaye_egrisi([], gunler=gunler).nunique() == 1


def test_sharpe_risksize_gore_hesaplanir():
    gunler = pd.bdate_range("2025-01-01", periods=252)
    faiz = pd.Series(0.40, index=gunler)
    egri = backtest.ozsermaye_egrisi([], gunler=gunler, nakit_faiz=faiz)
    m = backtest.metrikleri_hesapla(egri, [], backtest.risksiz_gunluk(faiz))
    assert abs(m.sharpe) < 1e-6        # yalniz faiz kazanan strateji beceri gostermez
