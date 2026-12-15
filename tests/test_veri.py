"""M2 Veri katmani birim testleri (ag gerektirmez). SORUMLU: B; entegrasyon: A."""

from datetime import date

import numpy as np
import pandas as pd
from sqlalchemy import inspect

from mesa import db, veri


def _ohlcv(n=200):
    rng = np.random.default_rng(5)
    gunler = pd.bdate_range("2025-01-02", periods=n)
    kapanis = 100 * np.cumprod(1 + rng.normal(0, 0.02, n))
    return pd.DataFrame({"acilis": kapanis, "yuksek": kapanis * 1.01, "dusuk": kapanis * 0.99,
                         "kapanis": kapanis, "hacim": 1e6}, index=pd.DatetimeIndex(gunler, name="tarih"))


def test_temizle_tekrar_bosluk_ve_aykiri():
    df = _ohlcv()
    df.iloc[50, df.columns.get_loc("kapanis")] = np.nan
    df.iloc[60, df.columns.get_loc("hacim")] = 0.0
    df.iloc[100:, df.columns.get_loc("kapanis")] *= 1.5          # tek gunluk %50 sicrama
    df = pd.concat([df, df.iloc[[10]]])                          # tekrar eden gun
    temiz, sorunlar = veri.temizle(df)
    assert temiz.index.is_unique and temiz.index.is_monotonic_increasing
    assert temiz["kapanis"].isna().sum() == 0
    assert temiz.iloc[50]["kapanis"] == temiz.iloc[49]["kapanis"]  # yalniz ileri doldurma
    turler = {s["sorun_turu"] for s in sorunlar}
    assert {"eksik", "sifir_hacim", "aykiri"} <= turler


def test_tablolar_olusur(gecici_veri):
    """SRS 5.4 tablolari + haber, haber_ton (Dalga 3) ve temel (Grup 3)."""
    db.tablolari_olustur()
    tablolar = set(inspect(db.baglanti()).get_table_names())
    assert tablolar == {"hisse", "fiyat", "makro", "degisken", "ozellik", "karne", "sinyal",
                        "backtest_calisma", "islem", "kalite", "haber", "haber_ton", "temel"}


def test_fiyat_yaz_ve_oku(gecici_veri):
    assert veri.fiyat_oku("AKBNK").empty
    db.tablolari_olustur()
    veri._fiyat_yaz("AKBNK", _ohlcv(30))
    df = veri.fiyat_oku("AKBNK")
    assert len(df) == 30
    assert list(df.columns) == veri.SUTUNLAR


def test_makro_dosyasi_yoksa_bos_seri():
    assert veri.makro_oku("tufe", date(2026, 1, 1)).empty


def test_yahoo_kodlari():
    assert veri.yahoo_kodu("AKBNK") == "AKBNK.IS"
    assert veri.yahoo_kodu("VIX") == "^VIX"
