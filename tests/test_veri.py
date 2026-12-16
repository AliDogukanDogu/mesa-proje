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


def test_yedek_kaynak_parse_ve_yahoo_bosken_devreye_girer(gecici_veri, monkeypatch):
    from datetime import date

    import pandas as pd
    from sqlalchemy import text

    from mesa import db, veri

    kayit = [{"HGDG_HS_KODU": "THYAO", "HGDG_TARIH": "02-12-2026", "HGDG_KAPANIS": 300.5,
              "HGDG_AOF": 299.0, "HGDG_MIN": 295.0, "HGDG_MAX": 303.0, "HGDG_HACIM": 1.2e9},
             {"HGDG_HS_KODU": "THYAO", "HGDG_TARIH": "01-12-2026", "HGDG_KAPANIS": 298.0,
              "HGDG_AOF": None, "HGDG_MIN": None, "HGDG_MAX": None, "HGDG_HACIM": None},
             {"HGDG_TARIH": "bozuk", "HGDG_KAPANIS": 1}]
    df = veri.yedek_parse(kayit)
    assert list(df.index.strftime("%Y-%m-%d")) == ["2026-12-01", "2026-12-02"]
    assert df.loc["2026-12-02", "acilis"] == 299.0 and df.loc["2026-12-01", "yuksek"] == 298.0
    assert veri.yedek_parse([]).empty

    monkeypatch.setattr(veri, "fiyat_indir", lambda *a, **k: veri._bos_fiyat())
    monkeypatch.setattr(veri, "yedek_fiyat_indir", lambda kod, bas: df)
    monkeypatch.setattr(veri, "bugun", lambda: date(2026, 12, 3))
    monkeypatch.setattr(veri.time, "sleep", lambda s: None)
    sonuc = veri.kodlari_guncelle(["THYAO"], date(2026, 11, 1))
    assert sonuc["THYAO"] == 2
    with db.baglanti().connect() as b:
        n = b.execute(text("SELECT COUNT(*) FROM kalite WHERE seri='THYAO' AND sorun_turu='yedek_kaynak'")).scalar()
    assert n == 2
    assert isinstance(pd.Timestamp(veri.son_is_gunu()), pd.Timestamp)


def test_seans_bitmeden_bugunun_yarim_mumu_atilir(monkeypatch):
    from datetime import date

    import pandas as pd

    from mesa import veri

    df = pd.DataFrame({"kapanis": [1.0, 2.0]},
                      index=pd.DatetimeIndex(["2026-12-15", "2026-12-16"], name="tarih"))
    monkeypatch.setattr(veri, "bugun", lambda: date(2026, 12, 16))
    monkeypatch.setattr(veri, "gun_kapandi", lambda: False)
    assert list(veri.yarim_gunu_at(df).index.strftime("%Y-%m-%d")) == ["2026-12-15"]
    monkeypatch.setattr(veri, "gun_kapandi", lambda: True)
    assert len(veri.yarim_gunu_at(df)) == 2


def test_seans_icinde_eski_yarim_mum_silinir(gecici_veri, monkeypatch):
    from datetime import date

    import pandas as pd
    from sqlalchemy import text

    from mesa import db, veri

    db.tablolari_olustur()
    veri._fiyat_yaz("THYAO", pd.DataFrame({"acilis": [1.0, 1.0], "yuksek": [1.0, 1.0], "dusuk": [1.0, 1.0],
                                           "kapanis": [1.0, 1.1], "hacim": [1.0, 1.0]},
                                          index=pd.DatetimeIndex(["2026-12-15", "2026-12-16"])))
    monkeypatch.setattr(veri, "bugun", lambda: date(2026, 12, 16))
    monkeypatch.setattr(veri, "gun_kapandi", lambda: False)
    monkeypatch.setattr(veri, "fiyat_indir", lambda *a, **k: veri._bos_fiyat())
    monkeypatch.setattr(veri, "yedek_fiyat_indir", lambda *a, **k: veri._bos_fiyat())
    veri.kodlari_guncelle(["THYAO"], date(2026, 1, 1))
    with db.baglanti().connect() as b:
        assert b.execute(text("SELECT MAX(tarih) FROM fiyat WHERE kod='THYAO'")).scalar() == "2026-12-15"
