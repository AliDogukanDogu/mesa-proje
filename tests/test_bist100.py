"""BIST 100 motoru, takvimi, sahiplik ayristirmasi ve sayfasi. SORUMLU: A."""

import json
import time
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from conftest import ohlcv
from mesa import bist100, bist100_takvim, gosterge, sahiplik
from mesa import bist100_grafik as gr
from mesa.gosterge import GRUPLAR, KAYIT

SAYFA = str(Path(__file__).resolve().parents[1] / "v2" / "app.py")
IST = bist100_takvim.ISTANBUL


@pytest.fixture(autouse=True)
def onbellek_temiz():
    st.cache_data.clear()


# ---------------------------------------------------------------- evren ve takvim

def test_evren_her_iki_ceyrekte_tam_100_hisse():
    eski, yeni = bist100.evren(date(2026, 12, 31)), bist100.evren(date(2027, 1, 1))
    assert len(eski) == len(yeni) == 100
    a, b = {h["kod"] for h in eski}, {h["kod"] for h in yeni}
    assert "ASTOR" in a - b and "SARKY" in b - a and len(a - b) == len(b - a) == 9


def test_resmi_liste_dosyasi_okunur():
    metin = "BILESEN KODU;BULTEN ADI;ENDEKS KODU;ENDEKS ADI\nAKBNK.E;AKBANK;XU100;BIST 100\nAKBNK.E;AKBANK;XU030;BIST 30\nXYZ.E;X;XU030;B"
    assert bist100.resmi_liste_coz(metin) == ["AKBNK"]


@pytest.mark.parametrize("an, beklenen", [
    ((2026, 12, 28, 10, 31), (date(2026, 12, 28), "sabah")),
    ((2026, 12, 28, 10, 29), (date(2026, 12, 25), "aksam")),   # pazartesi erken: cuma aksami
    ((2026, 12, 28, 15, 0), (date(2026, 12, 28), "ogle")),
    ((2026, 12, 29, 0, 40), (date(2026, 12, 28), "aksam")),    # gece yarisini gecen gecikmis is
    ((2026, 12, 27, 12, 0), (date(2026, 12, 25), "aksam")),
])
def test_dilim(an, beklenen):
    assert bist100_takvim.son_yayin_dilimi(datetime(*an, tzinfo=IST)) == beklenen


def test_yayinlanmis_dilim_tekrar_calismaz():
    an = datetime(2026, 12, 28, 14, 30, tzinfo=IST)
    assert bist100_takvim.gerekli_dilim(None, an) == "ogle"
    assert bist100_takvim.gerekli_dilim({"dilimler": {"ogle": "2026-12-25"}}, an) == "ogle"
    assert bist100_takvim.gerekli_dilim({"dilimler": {"ogle": "2026-12-28"}}, an) is None


def test_saat_eski_dilimi_yeniden_baslatmaz():
    assert bist100_takvim.gerekli_dilim(None, datetime(2026, 12, 28, 16, 59, tzinfo=IST), 180) == "ogle"
    assert bist100_takvim.gerekli_dilim(None, datetime(2026, 12, 28, 17, 1, tzinfo=IST), 180) is None


def test_takvim_saatleri_config_ile_ayni():
    assert bist100.ayar()["guncellemeler"] == bist100_takvim.SAATLER


# ---------------------------------------------------------------- gostergeler

def _piyasa(n=700):
    return {k: ohlcv(n, 100, i)["kapanis"] for i, k in enumerate(("XU100", "USDTRY", "BRENT", "ALTIN"), start=50)}


def test_gostergeler_ileriye_bakmaz():
    df, p = ohlcv(700, 50, 7), _piyasa()
    tam = gosterge.hesapla(df, p)
    kes = df.index[599]
    kisa = gosterge.hesapla(df.iloc[:600], {k: s[s.index <= kes] for k, s in p.items()})
    assert list(tam) == gosterge.FIYAT_DEGISKENLERI
    pd.testing.assert_series_equal(tam.loc[kes], kisa.loc[kes], rtol=1e-6)
    assert tam.iloc[-1].notna().all()


def test_gosterge_yonleri_yukselen_seride_dogru():
    n = 320
    c = pd.Series(np.linspace(100, 200, n), index=pd.bdate_range("2024-01-01", periods=n, name="tarih"))
    df = pd.DataFrame({"acilis": c - 0.1, "yuksek": c + 0.2, "dusuk": c - 0.2, "kapanis": c, "hacim": 1e6})
    s = gosterge.hesapla(df, {}).iloc[-1]
    for ad in ("supertrend", "psar", "ichimoku"):
        assert s[ad] == 1
    assert s["aroon"] == 100 and s["r2_60"] > 0.99 and s["obv_egim"] == 1 and s["mfi14"] == 100
    assert s["dusus_1y"] == 0 and s["beta"] != s["beta"]        # endeks yoksa beta bos


def test_kisa_gecmis_cokmez():
    s = gosterge.hesapla(ohlcv(15, 50, 1), _piyasa(15))
    assert len(s) == 15 and s["sma200_fark"].isna().all()
    assert gosterge.olaylar(ohlcv(15, 50, 1), s) == []


def test_kayit_tutarli():
    assert set(bist100.ayar()["grup_agirliklari"]) == set(GRUPLAR)
    assert sum(bist100.ayar()["grup_agirliklari"].values()) == pytest.approx(1)
    assert {d.grup for d in KAYIT.values()} == set(GRUPLAR) and len(KAYIT) >= 120


# ---------------------------------------------------------------- puan

def _tablo(n=100, tohum=0):
    rng = np.random.default_rng(tohum)
    return pd.DataFrame(rng.normal(size=(n, len(KAYIT))), columns=list(KAYIT), index=[f"H{i:03d}" for i in range(n)])


def test_puan_yonu_ve_karar_dagilimi():
    t = _tablo()
    finans = pd.Series(False, index=t.index)
    for k in gosterge.PUANLANAN:                 # H000 her olcude en iyi
        t.loc["H000", k] = 99.0 * KAYIT[k].yon
    q = bist100.yuzdelikler(t, finans)
    assert (q.loc["H000"] == 99.5).all()
    puan = bist100.birlestir(bist100.grup_puanlari(q))
    k = bist100.karar_ver(puan)
    assert k["H000"] == "Güçlü AL"
    assert k.value_counts().to_dict() == {"BEKLE": 60, "SAT / azalt": 20, "Güçlü AL": 10, "Temkinli AL": 10}


def test_bos_grup_agirligi_dagilir_az_veri_puanlanmaz():
    g = pd.DataFrame(np.nan, index=["A", "B"], columns=list(GRUPLAR))
    g.loc["A", ["trend", "momentum", "hacim", "risk"]] = 80.0
    g.loc["B", ["trend"]] = 90.0
    p = bist100.birlestir(g)
    assert p["A"] == pytest.approx(80) and np.isnan(p["B"])
    assert bist100.karar_ver(p)["B"] == "Veri yetersiz"


def test_deger_finans_icinde_ayri_siralanir():
    t = _tablo(40)
    finans = pd.Series([True] * 10 + [False] * 30, index=t.index)
    t["defter_getirisi"] = [10.0 + i for i in range(10)] + [0.1 * i for i in range(30)]
    q = bist100.yuzdelikler(t, finans)["defter_getirisi"]
    assert q[finans].median() == pytest.approx(q[~finans].median(), abs=1)


# ---------------------------------------------------------------- veri kaynaklari

def test_bilanco_yayin_tarihinden_once_kullanilmaz():
    idx = pd.bdate_range("2025-01-01", periods=200, name="tarih")
    t = pd.DataFrame({"net_kar_ttm": [100.0, 200.0], "ozkaynak": [1000.0, 1000.0], "odenmis_sermaye": [100.0, 100.0],
                      "satis_ttm": [1000.0, 1000.0], "toplam_varlik": [2000.0, 2000.0]},
                     index=pd.DatetimeIndex(["2025-02-03", "2025-06-02"], name="tarih"))
    f = bist100.bilanco_degiskenleri(t, pd.Series(10.0, index=idx))
    assert f["fk"].loc[:"2025-01-31"].isna().all()
    assert f.at[pd.Timestamp("2025-05-30"), "fk"] == 10 and f.at[pd.Timestamp("2025-06-02"), "fk"] == 5
    assert f["roe"].iloc[-1] == pytest.approx(0.2) and f["pd_dd"].iloc[-1] == 1


def test_yarim_kalmis_eski_bilancodan_carpan_cikmaz():
    idx = pd.bdate_range("2026-01-01", periods=60, name="tarih")
    t = pd.DataFrame({"net_kar_ttm": [1.0], "ozkaynak": [10.0], "odenmis_sermaye": [1.0]},
                     index=pd.DatetimeIndex(["2020-03-16"], name="tarih"))
    f = bist100.bilanco_degiskenleri(t, pd.Series(10.0, index=idx), pay=500.0)
    assert f["fk"].isna().all() and f["piyasa_degeri"].iloc[-1] == 5000


def test_para_akisi_ve_bugunun_mumu():
    idx = pd.date_range("2026-12-28 10:00", periods=8, freq="5min", name="tarih")
    c = np.array([10, 11, 12, 13, 14, 15, 16, 17.0])
    g = pd.DataFrame({"acilis": c - 1, "yuksek": c, "dusuk": c - 1, "kapanis": c, "hacim": 100.0}, index=idx)
    d = bist100.para_akisi(g)
    assert d["para_gun"] == 1 and d["para_gun_tl"] == pytest.approx((c * 100).sum()) and d["gunici_vwap"] > 0
    gunluk = ohlcv(5, 10, 1, bas="2026-12-21")
    b = bist100.bugunu_ekle(gunluk, g)
    assert len(b) == 6 and b["hacim"].iloc[-1] == 800 and b["kapanis"].iloc[-1] == 17
    assert len(bist100.bugunu_ekle(b, g)) == 6


def test_yahoo_dovizli_tabloda_carpan_alinmaz():
    i = {"financialCurrency": "USD", "enterpriseToEbitda": 5.0, "debtToEquity": 80.0, "trailingAnnualDividendRate": 2.0}
    d = bist100.yahoo_ayikla(i, 100.0)
    assert "fd_favok" not in d and d["borc_ozkaynak"] == 0.8 and d["temettu"] == 0.02
    assert bist100.yahoo_ayikla({**i, "financialCurrency": "TRY"}, 100.0)["fd_favok"] == 5.0


def test_sahiplik_ayristirma():
    r = sahiplik.arama_coz([{"Hisse": "THYAO - Türk Hava Yolları", "40": "35.5", "44": "-0.2", "45": "1.5", "11": "50.4"}])
    assert r["THYAO"] == {"yabanci_oran": 0.355, "yabanci_1h": -0.2, "yabanci_1a": 1.5, "halka_acik": pytest.approx(0.504)}
    o = sahiplik.ortaklik_coz("var OrtaklikYapisidata = [{name: 'Diğer', y: 50.88},{name: 'T&#252;rkiye Varl&#305;k Fonu', y: 49.12}];")
    assert o[1] == {"ad": "Türkiye Varlık Fonu", "pay": pytest.approx(0.4912)}
    assert sahiplik.ortaklik_coz("<html></html>") == []
    uye = sahiplik.kap_uyeleri_coz(r'{\"mkkMemberOid\":\"abc\",\"kapMemberTitle\":\"X\",\"stockCode\":\"GARAN, TGB\"}')
    assert uye == {"GARAN": "abc", "TGB": "abc"}
    b = sahiplik.kap_coz(r'{\"publishDate\":\"25.12.2026 18:10:11\",\"disclosureIndex\":123,\"title\":\"Payların Geri Alınmasına İlişkin Bildirim\"}')
    assert b[0]["tur"] == "geri_alim" and b[0]["url"].endswith("/123") and b[0]["zaman"] == "2026-12-25T18:10"


def test_yabanci_degisim_birimi_denetlenir():
    oran = {f"H{i}": {"yabanci_oran": 0.31, "yabanci_1h": 1.0} for i in range(60)}
    gecmis = {k: {"2026-12-20": 0.30} for k in oran}
    assert sahiplik.birim_denetle(gecmis, oran, "2026-12-28") is None
    assert sahiplik.birim_denetle({}, oran, "2026-12-28") is None
    baz = {k: {**d, "yabanci_1h": 100.0} for k, d in oran.items()}
    assert "şüpheli" in sahiplik.birim_denetle(gecmis, baz, "2026-12-28")


def test_haber_degiskenleri():
    simdi = datetime(2026, 12, 28, 12, tzinfo=IST)
    h = pd.DataFrame({"kod": ["A"] * 3, "zaman": ["2026-12-28T09:00+03:00", "2026-12-23T09:00+03:00", "2026-12-10T09:00+03:00"],
                      "yon": [1.0, -1.0, -1.0], "siddet": [3, 1, 5], "ilgili": [True] * 3})
    s = bist100.haber_degiskenleri(h, simdi).loc["A"]
    assert s["haber_sayisi"] == 2 and s["haber_skoru"] == 0.5 and s["haber_degisim"] == 2


def test_cevap_vermeyen_servis_iki_kez_denenir_kalani_sozluk(monkeypatch):
    from mesa import llm
    z, denenen = llm.Zincir(sira=["bozuk", "saglam"]), []

    def dene(ad, b):
        denenen.append((ad, len(b)))
        if ad == "bozuk":
            raise llm.SaglayiciHatasi("yok")
        return [llm.Sonuc(0.5, 2, "diger", True, ad)] * len(b)

    monkeypatch.setattr(z, "_dene", dene)
    s = bist100.haberleri_siniflandir([{"kod": "A", "ad": "A", "baslik": f"b{i}"} for i in range(300)], z)
    assert len(s) == 300 and [x.saglayici for x in s].count("saglam") == 120
    assert sum(ad == "bozuk" for ad, _ in denenen) == 2 and s[-1].saglayici == "sozluk"


def test_bilanco_butcesi_bitince_durur_eksik_hisse_once(monkeypatch):
    cagri = []
    sahte = SimpleNamespace(_kayitli_donemler=lambda k: {"d"} if k < "H50" else set(),
                            temel_guncelle=lambda k, son_donem_tekrar: cagri.append(k) or {"donem": {}, "hatalar": {}})
    monkeypatch.setattr(bist100, "butce", lambda ad: lambda: len(cagri) >= 2)
    bist100.bilanco_guncelle([f"H{i:02d}" for i in range(100)], sahte)
    assert len(cagri) == 2 and all(k >= "H50" for p in cagri for k in p)
    # hata alan hisse ayni calismada bir kez daha denenir, sonsuza kadar degil
    cagri.clear()
    monkeypatch.setattr(bist100, "butce", lambda ad: lambda: False)
    sahte.temel_guncelle = lambda k, son_donem_tekrar: cagri.append(k) or {
        "donem": {}, "hatalar": {x: "ConnectionError" for x in k if x == "H07"}}
    bist100.bilanco_guncelle([f"H{i:02d}" for i in range(20)], sahte)
    assert sum("H07" in p for p in cagri) == 2


# ---------------------------------------------------------------- uctan uca

@pytest.fixture
def yayin(tmp_path, monkeypatch):
    """Agsiz tam calisma: sahte indirme ile butun hat, sonra sayfa bu yayini okur."""
    monkeypatch.setenv("MESA_BIST100", str(tmp_path / "b"))
    monkeypatch.setenv("MESA_DB", str(tmp_path / "b" / "mesa.db"))
    bugun = pd.Timestamp.now(tz=IST).tz_localize(None).normalize()
    bas = str(pd.bdate_range(end=bugun, periods=1500)[0].date())

    def indir(semboller, **secenek):
        d = {}
        for i, (ad, _) in enumerate(semboller.items()):
            if ad == "ZOREN":
                continue
            if "interval" in secenek:
                f = ohlcv(200, 50 + i, i)
                f.index = pd.date_range(pd.bdate_range(end=bugun, periods=1)[0] + pd.Timedelta(hours=10), periods=200,
                                        freq="1min", name="tarih")
            else:
                f = ohlcv(1500, 50 + i, 100 + i, bas=bas)
            d[ad] = f
        for ad in ("XU100", "USDTRY", "VIX"):       # sakin piyasa: risk filtresi kapali kalsin
            if ad in d and "interval" not in secenek:
                d[ad].loc[:, ["acilis", "yuksek", "dusuk", "kapanis"]] = 18.0 + np.arange(len(d[ad]))[:, None] * 1e-4
        return d

    from mesa import temel
    monkeypatch.setattr(bist100, "indir", indir)
    monkeypatch.setattr(bist100, "resmi_liste", lambda: None)
    monkeypatch.setattr(temel, "temel_guncelle", lambda *a, **k: {"donem": {}, "hatalar": {}})
    monkeypatch.setattr(bist100, "yahoo_bilgi", lambda kodlar, f, eski: {k: {"brut_marj": 0.1 + i / 1000, "_hedef": f[k] * 1.2,
                                                                          "_pay": 1e9} for i, k in enumerate(kodlar)})
    monkeypatch.setattr(sahiplik, "yabanci_oranlari", lambda: {h["kod"]: {
        "yabanci_oran": 0.3, "yabanci_1h": i - 50.0, "yabanci_1a": 1.0, "halka_acik": 0.4} for i, h in enumerate(bist100.evren())})
    monkeypatch.setattr(sahiplik, "ortaklar", lambda k, o: [{"ad": "Koç Holding", "pay": 0.6}, {"ad": "Diğer", "pay": 0.4}])
    monkeypatch.setattr(sahiplik, "kap_uyeleri", lambda o: {"AKBNK": "x"})
    monkeypatch.setattr(sahiplik, "kap_bildirimleri", lambda u, g, o: [
        {"zaman": "2026-12-24T18:00", "no": 1, "baslik": "Pay geri alımı", "tur": "geri_alim", "url": "https://kap.org.tr/1"}])
    monkeypatch.setattr(bist100, "time", SimpleNamespace(sleep=lambda s: None, monotonic=time.monotonic))
    monkeypatch.setattr(bist100, "haberleri_topla", lambda h, e: pd.DataFrame({
        "kod": ["AKBNK"], "zaman": [pd.Timestamp.now(tz=IST).isoformat()], "baslik": ["Akbank rekor"], "kaynak": ["AA"],
        "url": ["https://a"], "yon": [0.8], "siddet": [3], "olay": ["diger"], "ilgili": [True], "saglayici": ["sozluk"]}))
    meta = bist100.calistir("aksam")
    return tmp_path, meta


def test_hat_ve_sayfanin_butun_bolumleri(yayin):
    _, meta = yayin
    assert meta["hisse"] == 99 and meta["puanlanan"] == 99 and meta["eksik"] == ["ZOREN"] and not meta["rejim"]
    t = bist100.oku("tablo.parquet").set_index("kod")
    assert (t["karar"] == "Güçlü AL").sum() == 10 and t["puan"].between(0, 100).all()
    assert t.at["AKBNK", "kap_geri_alim"] == 1 and t.at["AKBNK", "ana_ortak"] == 0.6
    json.loads((bist100.dizin() / "yayin" / "meta.json").read_text(), parse_constant=lambda x: pytest.fail(x))
    r = bist100.oku("sinav.json")
    assert r["ozet"]["ay_sayisi"] > 20 and all(s["q"] >= s["p"] - 1e-12 for s in r["degiskenler"])

    at = AppTest.from_file(SAYFA, default_timeout=60).run()
    assert not at.exception
    # acilis: sinyaller sayiyla ve kartla gorunur, secilen hisse acilir
    kart = " ".join(str(h.proto.body) for h in at.get("html"))
    assert kart.count('class="v2-kart"') == (t["karar"].isin(["Güçlü AL", "Temkinli AL"])).sum() and "MESA v2" in kart
    at.selectbox(key="sinyal_hisse").select_index(1).run()
    assert not at.exception and at.session_state["bolum"] == "Hisse"
    bolumler = ["Genel bakış", "Tarayıcı", "Hisse", "Kimde, kim alıyor?", "Karşılaştır", "Geçmiş sınavı", "Rehber"]
    for b in bolumler:
        at.session_state["bolum"] = b
        at.run()
        assert not at.exception, b
    # kendi agirligi: yalniz momentum
    at.session_state["bolum"] = "Tarayıcı"
    for g in GRUPLAR:
        at.session_state[f"w_{g}"] = 50 if g == "momentum" else 0
    at.run()
    assert not at.exception and any("Kendi ağırlıkların" in i.value for i in at.info)
    # hisse sayfasinda her katman ve panel
    df = bist100.oku("mumlar.parquet").query("kod == 'AKBNK'").set_index("tarih")[bist100.SUTUNLAR].astype(float)
    assert gr.mum_grafigi(df, gr.KATMANLAR, gr.PANELLER, 120, json.loads(t.at["AKBNK", "seviyeler"])).data


def test_eksik_kapsamda_eski_yayin_korunur(yayin, monkeypatch):
    once = bist100.oku("meta.json")
    monkeypatch.setattr(bist100, "indir", lambda s, **k: {})
    with pytest.raises(RuntimeError, match="korunuyor"):
        bist100.calistir("sabah")
    assert bist100.oku("meta.json") == once


def test_sayfa_veri_yokken_aciklar(tmp_path, monkeypatch):
    monkeypatch.setenv("MESA_BIST100", str(tmp_path))
    at = AppTest.from_file(SAYFA, default_timeout=60).run()
    assert not at.exception and any("henüz yayınlanmadı" in i.value for i in at.info)


def test_bicimler():
    assert gr.sayi(1234.5) == "1.234,50" and gr.yuzde(-0.0123) == "−%1,2" and gr.buyuk(2.5e9) == "2,5 mr"
    assert gr.sayi(float("nan")) == "—" and gr.deger("fk", None) == "—"
