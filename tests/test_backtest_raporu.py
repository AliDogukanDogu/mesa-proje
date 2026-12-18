"""Backtest raporu sayfasi (Plan gorev D-7) icin birim testleri."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pandas as pd


def _sayfa_modulunu_yukle():
    """pages/ altindaki backtest raporu modulunu dosya adindan bagimsiz yukler."""
    pages_dizini = Path(__file__).resolve().parent.parent / "pages"
    adaylar = sorted(pages_dizini.glob("*[Bb]acktest*.py"))
    assert adaylar, "pages/ klasorunde backtest raporu dosyasi bulunamadi."
    spec = importlib.util.spec_from_file_location("backtest_raporu_sayfasi", adaylar[0])
    modul = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(modul)
    return modul


def test_xu100_karsilastirma_grafigi_izleri():
    """Strateji ve XU100 endeks serilerinin ayni bazda grafige eklendigini dogrular."""
    modul = _sayfa_modulunu_yukle()
    egri = pd.DataFrame(
        {
            "tarih": ["2026-01-01", "2026-06-01", "2026-11-01"],
            "strateji": [100.0, 118.0, 135.0],
            "xu100": [100.0, 108.0, 115.0],
        }
    )
    metrik = SimpleNamespace(
        isabet_orani=0.6, kar_faktoru=1.5, sharpe=1.2, max_dusus=0.1, islem_sayisi=40
    )

    fig = modul.xu100_karsilastirma_grafigi(egri, metrik)
    iz_adlari = [t.name for t in fig.data]

    assert "MESA Stratejisi (Baz=100)" in iz_adlari
    assert "XU100 Endeksi (Baz=100)" in iz_adlari
    assert list(fig.data[0].y) == [100.0, 118.0, 135.0]


def test_eski_model_ozeti_kat_ve_bos_gun():
    modul = _sayfa_modulunu_yukle()
    egri = pd.DataFrame({"tarih": ["2020-01-01", "2020-01-02", "2020-01-03", "2021-01-04"],
                         "strateji": [100.0, 100.0, 110.0, 200.0], "xu100": [10.0, 11.0, 12.0, 40.0]})
    o = modul.eski_model_ozeti(egri)
    assert round(o["strateji_kat"], 2) == 2.0 and round(o["xu100_kat"], 2) == 4.0
    assert o["bos_gun"] == 0.5 and (o["bas"], o["bit"]) == (2020, 2021)

