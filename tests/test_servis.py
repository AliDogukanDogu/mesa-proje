"""Servis katmani ve yayin dosyalari birim testleri. SORUMLU: A."""

import pandas as pd

from mesa import servis, yayin
from mesa.tipler import Karar, Karne, Sonuc


def test_karne_json_gidis_donus():
    k = Karne("rsi_14", ic=-0.04, karar=Karar.AKTIF, marjinal_guven_araligi=(0.1, 0.3),
              testler={"Test 1": True, "Test 7": None}, ic_bozunma={"5G": -0.04})
    assert servis._karne_nesne(servis._karne_sozluk(k)) == k


def test_yayinlanmis_dosyalardan_okur(gecici_veri):
    gun = pd.Timestamp("2026-11-02")
    yayin.yaz_tablo("sinyaller.parquet", pd.DataFrame({
        "tarih": [gun - pd.Timedelta(days=3), gun, gun],
        "kod": ["AKBNK", "AKBNK", "GARAN"],
        "skor": [0.1, 0.9, -0.8], "ayarli_skor": [0.1, 0.8, -0.7],
        "sonuc": ["BEKLE", "Güçlü AL", "SAT / azalt"],
        "katkilar": ["[]", '[["rsi_14", 0.2]]', "[]"],
        "kaynak": ["canlı"] * 3}))
    yayin.yaz_tablo("fiyatlar.parquet", pd.DataFrame({
        "tarih": [gun - pd.Timedelta(days=3), gun], "kod": ["AKBNK", "AKBNK"],
        "kapanis": [50.0, 51.0]}))

    sinyaller = servis._gercek_sinyaller()
    assert [s.kod for s in sinyaller] == ["AKBNK", "GARAN"]
    assert sinyaller[0].sonuc == Sonuc.GUCLU_AL
    assert sinyaller[0].katkilar == [("rsi_14", 0.2)]

    fiyat, gecmis = servis._gercek_gecmis("AKBNK")
    assert list(fiyat["kapanis"]) == [50.0, 51.0]
    assert list(gecmis["sinyal"]) == ["BEKLE", "AL"]


def test_backtest_ozeti_bos_yayinda_cokmez(gecici_veri):
    egri, m = servis._gercek_backtest()
    assert egri.empty
    assert m.islem_sayisi == 0


def test_ornek_mod_yayin_gelince_kendiliginden_kapanir(gecici_veri):
    assert servis.ORNEK_MOD is True
    yayin.yaz_json("meta.json", {"son_veri_gunu": "2026-11-02"})
    assert servis.ORNEK_MOD is False
