"""Seans ici on sinyal: gecici cubuk resmi veriyi bozmaz, bayat on sinyal gosterilmez."""

import json
from datetime import datetime

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import text

from mesa import canli, db, servis, veri, yayin
from mesa.ayarlar import ISTANBUL
from tests.conftest import ohlcv


def test_gun_ici_ozet_istanbul_gunune_gore():
    idx = pd.DatetimeIndex(["2026-12-15 14:55", "2026-12-16 07:00", "2026-12-16 07:05",
                            "2026-12-16 11:40"], tz="UTC")
    df = pd.DataFrame({"Open": [9, 10, 10.5, 11], "High": [9, 10.2, 10.9, 11.4],
                       "Low": [9, 9.8, 10.4, 10.9], "Close": [9, 10.1, 10.8, 11.2],
                       "Volume": [5, 100, 200, 300]}, index=idx)
    o = canli.gun_ici_ozet(df, pd.Timestamp("2026-12-16"))
    assert o["acilis"] == 10 and o["yuksek"] == 11.4 and o["dusuk"] == 9.8
    assert o["kapanis"] == 11.2 and o["hacim"] == 600
    assert o["zaman"].startswith("2026-12-16T14:40")          # UTC 11:40 = Istanbul 14:40
    assert canli.gun_ici_ozet(df, pd.Timestamp("2026-12-17")) is None


def test_gecici_cubuk_bugunu_degistirir_gecmisi_korur():
    g = ohlcv(10, 50.0, 1, bas="2026-12-03")
    bugun = g.index[-1]
    cubuk = {"acilis": 1, "yuksek": 2, "dusuk": 1, "kapanis": 1.5, "hacim": 9, "zaman": "x"}
    yeni = canli.gecici_ekle(g, cubuk, bugun)
    assert len(yeni) == len(g) and yeni["kapanis"].iloc[-1] == 1.5
    pd.testing.assert_frame_equal(yeni.iloc[:-1], g.iloc[:-1], check_freq=False)
    assert canli.gecici_ekle(g, None, bugun) is g


def test_seans_saati():
    assert canli.seans_acik_mi(datetime(2026, 12, 16, 11, 0, tzinfo=ISTANBUL))
    assert not canli.seans_acik_mi(datetime(2026, 12, 16, 9, 0, tzinfo=ISTANBUL))
    assert not canli.seans_acik_mi(datetime(2026, 12, 19, 11, 0, tzinfo=ISTANBUL))   # cumartesi


def test_canli_on_sinyal_veritabanina_yazmaz(gecici_veri, monkeypatch):
    db.tablolari_olustur()
    for i, kod in enumerate(["AKBNK", "THYAO", "ASELS"]):
        veri._fiyat_yaz(kod, ohlcv(500, 40.0 + i, 20 + i, bas="2025-01-01"))
    for i, kod in enumerate(["XU100", "VIX", "USDTRY"]):
        veri._fiyat_yaz(kod, ohlcv(500, [9000.0, 18.0, 30.0][i], 30 + i, bas="2025-01-01"))
    yayin.yaz_json("agirliklar.json", {"agirliklar": {"z_sapma_5": 0.15}, "isaretler": {"z_sapma_5": -1}})
    with db.baglanti().connect() as b:
        once = b.execute(text("SELECT COUNT(*), MAX(tarih) FROM fiyat")).fetchone()
    son_gun = veri.fiyat_oku("AKBNK").index[-1]
    simdi = datetime(son_gun.year, son_gun.month, son_gun.day, 14, 0, tzinfo=ISTANBUL)
    dunku = float(veri.fiyat_oku("AKBNK")["kapanis"].iloc[-2])
    cubuklar = {"AKBNK": {"acilis": dunku, "yuksek": dunku, "dusuk": dunku * 0.9,
                          "kapanis": dunku * 0.9, "hacim": 1.0, "zaman": "t"}}
    ozet = canli.canli_calistir(haber_yenile=False, simdi=simdi, cubuklar=cubuklar)
    assert ozet["guncel_hisse"] == 1 and "THYAO" in ozet["eksik_hisse"] and ozet["seans_acik"]
    tablo = yayin.oku_tablo("canli.parquet", yerel=True).set_index("kod")
    assert tablo.loc["AKBNK", "gun_degisim"] == pytest.approx(-0.10)
    assert bool(tablo.loc["AKBNK", "guncel"]) and not bool(tablo.loc["THYAO", "guncel"])
    with db.baglanti().connect() as b:
        assert b.execute(text("SELECT COUNT(*), MAX(tarih) FROM fiyat")).fetchone() == once


def test_bayat_on_sinyal_gosterilmez(gecici_veri, monkeypatch):
    yayin.yaz_json("canli.json", {"gun": "2020-01-02", "zaman": "2020-01-02T11:00"})
    yayin.yaz_tablo("canli.parquet", pd.DataFrame({"kod": ["AKBNK"], "sonuc": ["BEKLE"]}))
    meta, tablo = servis.canli_durum()
    assert meta == {} and tablo.empty
    bugun = servis.bugun().isoformat()
    (gecici_veri / "yayin" / "canli.json").write_text(json.dumps({"gun": bugun, "zaman": bugun + "T11:00"}))
    meta, tablo = servis.canli_durum()
    assert meta["gun"] == bugun and len(tablo) == 1


def test_degisken_envanteri_her_degiskeni_kapsar():
    from mesa import degisken_raporu, kayit

    s = degisken_raporu.satirlar()
    assert len(s) == len(kayit.degiskenleri_oku())
    harita = {r["id"]: r for r in s}
    assert harita["fin_net_faiz_marji"]["kapsam"].startswith("Finans")
    assert "Is Yatirim" in harita["roe"]["kaynak"] and harita["roe"]["seans_ici"].startswith("hayir")
    assert harita["ulas_brent_20g"]["seans_ici"] == "evet"
    assert np.all([r["kaynak"] for r in s])
