"""Teknik gostergeler ve temel analiz (Is Yatirim MaliTablo). Internete cikilmaz."""

from datetime import date

import numpy as np
import pandas as pd
import pytest
import requests

from mesa import ozellik, teknik, temel
from tests.conftest import ohlcv


# ---------------------------------------------------------------- teknik

def test_gostergeler_aralik_ve_gecmise_bakar():
    f = ohlcv(400, 50.0, 7)
    st = teknik.stokastik(f)["k"].dropna()
    assert ((st >= 0) & (st <= 100)).all()
    a = teknik.adx(f)["adx"].dropna()
    assert ((a >= 0) & (a <= 100)).all()
    assert (teknik.atr(f).dropna() > 0).all()
    # t+1'deki sok t ve oncesini degistirmez
    g = f.copy()
    g.iloc[-1, g.columns.get_loc("kapanis")] *= 3
    for fn in (lambda x: teknik.macd(x["kapanis"])["histogram"], lambda x: teknik.adx(x)["adx"],
               lambda x: teknik.stokastik(x)["k"], lambda x: teknik.sma_kesisim(x["kapanis"])):
        pd.testing.assert_series_equal(fn(f).iloc[:-1], fn(g).iloc[:-1], check_names=False)


def test_rsi_tek_yonlu_seri():
    yukselen = pd.Series(np.arange(1.0, 60.0))
    assert teknik.rsi(yukselen).iloc[-1] == 100.0


def test_teknik_ozet_yorumlari():
    f = ohlcv(300, 50.0, 3)
    satirlar = {s["gosterge"]: s for s in teknik.ozet(f)}
    assert set(satirlar) == {"RSI (14)", "Stokastik %K", "MACD histogram", "ADX (14)",
                             "SMA50 / SMA200", "Bollinger konumu", "ATR / fiyat"}
    assert all(s["yorum"] for s in satirlar.values())
    assert teknik.ozet(f.iloc[:1]) == []
    kisa = {s["gosterge"]: s for s in teknik.ozet(f.iloc[:30])}
    assert kisa["SMA50 / SMA200"]["yorum"] == "veri yetersiz" and kisa["SMA50 / SMA200"]["deger"] is None


# ---------------------------------------------------------------- temel: cozumleme

def _oge(kod, ad, *degerler):
    return {"itemCode": kod, "itemDescTr": ad,
            **{f"value{i + 1}": v for i, v in enumerate(degerler)}}


SANAYI_YANIT = {"ok": True, "value": [
    _oge("1BL", "TOPLAM VARLIKLAR", "1000", "1100", "1200", "1300"),
    _oge("2N", " Ana Ortaklığa Ait Özkaynaklar", "400", "420", "440", "460"),
    _oge("2NA", "Ödenmiş Sermaye", "100", "100", "100", "100"),
    _oge("3C", "Satış Gelirleri", "250", "500", "800", "1100"),
    _oge("3DF", "FAALİYET KARI (ZARARI)", "25", "50", "80", "100"),
    _oge("3L", "DÖNEM KARI (ZARARI)", "12", "24", "36", "48"),
    _oge("3Z", "Ana Ortaklık Payları", "10", "20", "30", "40"),
    _oge("4A", "Ana Ortaklık Payları", "999", "999", "999", "999"),     # nakit akis: karismasin
]}


def test_kalemler_ayiklanir_ve_ana_ortaklik_tercih_edilir():
    d = temel.kalemleri_ayikla(SANAYI_YANIT["value"], banka=False)
    assert d[0] == {"toplam_varlik": 1000, "ozkaynak": 400, "odenmis_sermaye": 100, "satis": 250,
                    "faaliyet_kari": 25, "net_kar": 10}
    assert d[3]["net_kar"] == 40


def test_banka_etiketleri():
    ogeler = [_oge("1Z", "AKTİF TOPLAMI", "5000", None, "", "x"),
              _oge("2O", "XVI. ÖZKAYNAKLAR", "600", "610", "620", "630"),
              _oge("3A", "I. FAİZ GELİRLERİ", "90", "180", "270", "360"),
              _oge("3W", "XXIII. NET DÖNEM KARI/ZARARI (XVII+XXII)", "30", "60", "90", "120")]
    d = temel.kalemleri_ayikla(ogeler, banka=True)
    assert d[0]["toplam_varlik"] == 5000 and "toplam_varlik" not in d[1]
    assert d[2]["net_kar"] == 90 and d[3]["satis"] == 360


def test_malitablo_bos_grupta_digerini_dener(monkeypatch):
    istekler = []

    class Y:
        status_code = 200

        def __init__(self, v):
            self.v = v

        def json(self):
            return self.v

        def raise_for_status(self):
            pass

    def get(adres, params=None, headers=None, timeout=None):
        istekler.append(params)
        assert headers["X-Requested-With"] == "XMLHttpRequest"
        return Y({"ok": True, "value": []} if params["financialGroup"] == "XI_29" else SANAYI_YANIT)

    monkeypatch.setattr(temel.requests, "get", get)
    sonuc = temel.malitablo_cek("ASELS", [(2025, 3), (2025, 6)])
    assert [p["financialGroup"] for p in istekler] == ["XI_29", "UFRS"]
    assert istekler[0]["year1"] == 2025 and istekler[0]["period2"] == 6 and istekler[0]["period4"] == 6
    assert set(sonuc) == {(2025, 3), (2025, 6)}
    with pytest.raises(ValueError):
        temel.malitablo_cek("ASELS", [(2025, 3)] * 5)


# ---------------------------------------------------------------- temel: zaman ve turetme

def test_yayin_gecikmesi_ve_donemler():
    assert temel.yayin_tarihi(2025, 3) == date(2025, 5, 20)      # 31 Mart + 50 gun
    assert temel.yayin_tarihi(2025, 12) == date(2026, 3, 16)     # 31 Aralik + 75 gun
    d = temel.donemler(2025, date(2026, 1, 5))
    assert d[0] == (2025, 3) and d[-1] == (2025, 12)


def test_kumulatiften_ceyreklige():
    idx = pd.to_datetime(["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31",
                          "2025-03-31", "2025-09-30"])
    kum = pd.Series([10, 25, 30, 50, 12, 40], index=idx, dtype=float)
    q = temel.ceyreklik(kum)
    assert list(q.iloc[:5]) == [10, 15, 5, 20, 12]
    assert np.isnan(q.iloc[5])                                 # 2025-06 eksik: hesaplanamaz


def _kaydet_ornek(gecici_veri):
    veriler = {}
    for yil in (2023, 2024, 2025):
        for i, ay in enumerate((3, 6, 9, 12), start=1):
            carpan = 1.0 if yil < 2025 else 0.5                # 2025'te kar yariya dusuyor
            veriler[(yil, ay)] = {"net_kar": 10.0 * i * carpan, "satis": 100.0 * i,
                                  "ozkaynak": 400.0, "odenmis_sermaye": 100.0}
    temel.kaydet("ASELS", veriler)


def test_seriler_ttm_buyume_roe(gecici_veri):
    _kaydet_ornek(gecici_veri)
    t = temel.tablolar()["ASELS"]
    son = t.iloc[-1]
    assert son["net_kar_ttm"] == pytest.approx(20.0) and son["kar_buyume"] == pytest.approx(-0.5)
    assert son["roe"] == pytest.approx(0.05) and son["satis_buyume"] == pytest.approx(0.0)
    assert t.index[-1] == pd.Timestamp("2026-03-16")           # yayin tarihine gore indeks
    oz = temel.ozet(t, son_fiyat=2.0)
    assert oz["fk"] == pytest.approx(10.0) and oz["pd_dd"] == pytest.approx(0.5)
    assert temel.ozet(None, 2.0) == {}


def test_kesim_ve_degiskenlerde_gelecege_bakilmaz(gecici_veri):
    _kaydet_ornek(gecici_veri)
    # 2025 yillik tablosu 16.03.2026'dan once kullanilamaz
    assert temel.tablolar(date(2026, 3, 1))["ASELS"].index.max() < pd.Timestamp("2026-03-01")
    t = temel.tablolar()["ASELS"]
    gunler = pd.bdate_range("2026-02-02", "2026-04-30")
    kapanis = pd.Series(2.0, index=gunler)
    fiyat = pd.DataFrame({"kapanis": kapanis})
    kb = ozellik.ham_degisken("kar_buyume", fiyat, {}, temel=t)
    assert kb["2026-03-13"] != pytest.approx(-0.5) and kb["2026-03-16"] == pytest.approx(-0.5)
    ep = ozellik.ham_degisken("kar_getirisi", fiyat, {}, temel=t)
    assert ep["2026-04-30"] == pytest.approx(20.0 / 200.0)
    assert ozellik.ham_degisken("roe", fiyat, {}, temel=None).isna().all()


def test_temel_guncelle_eksik_donemleri_ister_ve_hatada_durmaz(gecici_veri, monkeypatch):
    istenen = []

    def cek(kod, donemler, oturum=None):
        istenen.append((kod, tuple(donemler)))
        if kod == "THYAO":
            raise requests.ConnectionError("kapali")
        return {d: {"net_kar": 1.0} for d in donemler}

    monkeypatch.setattr(temel, "malitablo_cek", cek)
    monkeypatch.setattr(temel.time, "sleep", lambda s: None)
    monkeypatch.setattr(temel, "donemler", lambda bas: [(2025, 3), (2025, 6), (2025, 9), (2025, 12),
                                                         (2026, 3)])
    sonuc = temel.temel_guncelle(["ASELS", "THYAO"])
    assert sonuc["donem"]["ASELS"] == 5 and sonuc["hatalar"] == {"THYAO": "ConnectionError"}
    istenen.clear()
    temel.temel_guncelle(["ASELS"])                            # ikinci kez: yalniz son 2 donem
    assert istenen == [("ASELS", ((2025, 12), (2026, 3)))]


def test_tuzak_bayragi_al_sinyalini_durdurur(sentetik_piyasa):
    from mesa import backtest, degerlendirme, kayit

    fiyatlar, piyasa = sentetik_piyasa(600)
    secili = [k for k in kayit.dogrula(kayit.degiskenleri_oku()) if k["id"] in ("z_sapma_5", "kar_buyume")]
    b = degerlendirme.baglam_olustur(fiyatlar=fiyatlar, piyasa=piyasa, makro={},
                                     degisken_listesi=secili, temel_tablolari={})
    tarih = b.z.index.get_level_values("tarih").max()
    b.yuzdelik.loc[(tarih, "AKBNK"), "z_sapma_5"] = 0.0       # isaret -1 ile guclu AL
    b.z.loc[(tarih, "AKBNK"), "kar_buyume"] = -2.0            # kar olagan disi kotulesiyor
    tablo = backtest.sinyal_tablosu(b, {"z_sapma_5": 1.0}, {"z_sapma_5": -1}, tarih, tarih)
    sonuc = tablo.set_index("kod")["sonuc"]
    assert sonuc["AKBNK"] in ("Tuzak uyarısı", "Sistem devre dışı")
    if sonuc["AKBNK"] != "Sistem devre dışı":
        b.z.loc[(tarih, "AKBNK"), "kar_buyume"] = 0.0
        tablo2 = backtest.sinyal_tablosu(b, {"z_sapma_5": 1.0}, {"z_sapma_5": -1}, tarih, tarih)
        assert tablo2.set_index("kod")["sonuc"]["AKBNK"] != "Tuzak uyarısı"
