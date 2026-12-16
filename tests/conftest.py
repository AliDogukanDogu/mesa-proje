"""Ortak test ayarlari ve sentetik veri. SORUMLU: A.

Testler internete cikmaz: yayinlanmis veri uzaktan okunmaz (MESA_UZAK=0) ve
veritabani her testte gecici klasore yonlendirilebilir.
"""

import os

os.environ.setdefault("MESA_UZAK", "0")
os.environ.setdefault("MESA_PERMUTASYON", "100")
os.environ.setdefault("MESA_RASTGELE", "5")
os.environ.setdefault("MESA_SAMPIYON", "0")   # testler temel ayarlarla calisir

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pytest  # noqa: E402


def ohlcv(gun_sayisi: int, baslangic: float, tohum: int, bas: str = "2019-01-02") -> pd.DataFrame:
    rng = np.random.default_rng(tohum)
    tarihler = pd.bdate_range(bas, periods=gun_sayisi)
    kapanis = baslangic * np.cumprod(1.0 + rng.normal(0.0003, 0.02, gun_sayisi))
    return pd.DataFrame({
        "acilis": kapanis * (1 + rng.normal(0, 0.003, gun_sayisi)),
        "yuksek": kapanis * 1.01,
        "dusuk": kapanis * 0.99,
        "kapanis": kapanis,
        "hacim": rng.integers(1_000_000, 5_000_000, gun_sayisi).astype(float),
    }, index=pd.DatetimeIndex(tarihler, name="tarih"))


@pytest.fixture
def sentetik_piyasa():
    def uret(gun_sayisi: int = 700):
        fiyatlar = {k: ohlcv(gun_sayisi, 50.0 + 10 * i, 10 + i)
                    for i, k in enumerate(["AKBNK", "THYAO", "ASELS"])}
        piyasa = {"XU100": ohlcv(gun_sayisi, 9000.0, 1), "VIX": ohlcv(gun_sayisi, 18.0, 2),
                  "USDTRY": ohlcv(gun_sayisi, 30.0, 3)}
        # VIX'i makul bir bantta tut (rejim bayragi her gun acik olmasin).
        piyasa["VIX"]["kapanis"] = 15 + 5 * np.sin(np.arange(gun_sayisi) / 40)
        return fiyatlar, piyasa
    return uret


@pytest.fixture
def gecici_veri(tmp_path, monkeypatch):
    """Veritabani ve yayin dosyalarini gecici klasore yonlendirir."""
    monkeypatch.setenv("MESA_DB", str(tmp_path / "mesa.db"))
    return tmp_path
