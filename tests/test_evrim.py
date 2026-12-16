"""Kendini gelistiren MESA: katmanli ayarlar, formul dili, genom, olcut, yaris ve secim."""

import json
import random

import numpy as np
import pandas as pd
import pytest
import yaml

from conftest import ohlcv
from mesa import ayarlar, formul, kayit, veri
from mesa.evrim import depo, dongu, genom as G, golge, kod_onerisi, olcut


@pytest.fixture
def evrim_dizini(gecici_veri, monkeypatch):
    monkeypatch.setenv("MESA_SAMPIYON", "1")
    return gecici_veri


# ---------------------------------------------------------------- katmanlar

def test_sampiyon_ve_aday_katmani(evrim_dizini):
    taban_ufuk = ayarlar.ayarlar()["degerlendirme"]["ufuk"]
    yol = ayarlar.sampiyon_yolu()
    yol.parent.mkdir(parents=True)
    yol.write_text(yaml.safe_dump({
        "id": "s1", "ayarlar": {"degerlendirme": {"ufuk": 10}},
        "ek_hisseler": [{"kod": "VAKBN", "ad": "Vakifbank", "kategori": "finans"}],
        "ek_degiskenler": [{"id": "f_deneme", "kaynak": "formul", "formul": "getiri(kapanis, 3)",
                            "grup": 9, "hesap": "x", "beklenen_yon": "belirsiz", "dalga": 1,
                            "durum": "aday"}],
        "cikarilan_degiskenler": ["rastgele_kontrol"]}))
    assert ayarlar.ayarlar()["degerlendirme"]["ufuk"] == 10
    assert ayarlar.ayarlar()["degerlendirme"]["ic_esik"] == pytest.approx(0.03)   # dokunulmayan
    assert "VAKBN" in ayarlar.hisse_kodlari() and ayarlar.kategori("VAKBN") == "finans"
    idler = {k["id"] for k in kayit.degiskenleri_oku()}
    assert "f_deneme" in idler and "rastgele_kontrol" not in idler
    with ayarlar.ust_katman_ile({"ayarlar": {"degerlendirme": {"ufuk": 20}}}):
        assert ayarlar.ayarlar()["degerlendirme"]["ufuk"] == 20
        assert "VAKBN" not in ayarlar.hisse_kodlari()      # aday katmani sampiyonun yerine gecer
    assert ayarlar.ayarlar()["degerlendirme"]["ufuk"] == 10
    yol.unlink()
    assert ayarlar.ayarlar()["degerlendirme"]["ufuk"] == taban_ufuk


# ---------------------------------------------------------------- formul dili

@pytest.mark.parametrize("kotu", [
    '__import__("os").system("x")', "kapanis.shift(-1)", "getiri(kapanis, -1)",
    "ort(kapanis, 0)", "ort(kapanis, 999)", 'open("x")', "lambda: 1", "gecikme(kapanis, n)",
    "kapanis[0]", "bilinmeyen + 1", "getiri(kapanis)", "'metin'",
    " + ".join(["kapanis"] * 30)])
def test_formul_dili_tehlikeli_ve_gecersizi_reddeder(kotu):
    with pytest.raises(formul.FormulHatasi):
        formul.dogrula(kotu, {"xu100"})


def test_formul_hesabi_ve_gelecege_bakmama():
    f = ohlcv(200, 50.0, 4)
    seriler = {"endeks": f["kapanis"] * 0 + 100.0}
    s = formul.hesapla("getiri(kapanis, 5) - getiri(endeks, 5)", f, seriler)
    pd.testing.assert_series_equal(s, f["kapanis"].pct_change(5), check_names=False)
    g = f.copy()
    g.iloc[-1, g.columns.get_loc("kapanis")] *= 2
    ifade = "zskor(oran(kapanis, enbuyuk(kapanis, 20)), 60)"
    pd.testing.assert_series_equal(formul.hesapla(ifade, f, {}).iloc[:-1],
                                   formul.hesapla(ifade, g, {}).iloc[:-1])


# ---------------------------------------------------------------- genom

def test_mutasyon_sinirlar_icinde_kalir():
    rng = random.Random(1)
    taban = ayarlar._taban_ayarlar()
    g = G.taban_genom()
    for _ in range(200):
        g = G.mutasyon(g, taban, rng)
        for yol, (alt, ust, tur) in G.PARAMETRELER.items():
            v = G._al(g["ayarlar"], yol)
            if v is None:
                continue
            assert (v in alt) if tur == "secim" else (alt <= v <= ust), (yol, v)
    assert set(G._al(g["ayarlar"], "degerlendirme.ek_testler") or []) <= set(G.EK_TESTLER)


def test_dogrula_kotu_formulu_ve_bilinmeyen_ayari_atar():
    g = G.dogrula({"id": "x", "ayarlar": {"sinyal": {"esik": 9.0}, "veri": {"holdout_baslangic": "2030-01-01"}},
                   "ek_degiskenler": [{"id": "f_iyi", "formul": "getiri(kapanis, 5)"},
                                      {"id": "f_kotu", "formul": "__import__('os')"}]})
    assert g["ayarlar"] == {"sinyal": {"esik": 0.8}}           # sinir + hold-out'a dokunulamaz
    assert [d["id"] for d in g["ek_degiskenler"]] == ["f_iyi"]


def test_parmak_izi_ve_caprazlama():
    rng = random.Random(3)
    a = G.formul_ekle(G.taban_genom(), [{"formul": "getiri(kapanis, 5)"}], "formul")
    b = G.mutasyon(G.taban_genom(), ayarlar._taban_ayarlar(), rng)
    assert G.parmak_izi(a) == G.parmak_izi({**a, "id": "baska", "aciklama": "farkli"})
    c = G.caprazla(a, b, rng)
    assert c["ebeveyn"] == [a["id"], b["id"]] and c["ek_degiskenler"][0]["formul"] == "getiri(kapanis, 5)"


# ---------------------------------------------------------------- olcut

def test_bilesik_olcut_ve_karlilik():
    s = {"sharpe": 0.3, "kar_faktoru": 1.1, "isabet": 0.53, "rastgele_yuzdelik": 0.9,
         "max_dusus": -0.3, "istikrar": 0.1, "toplam_getiri": 0.2, "islem_sayisi": 150}
    iyi = {**s, "sharpe": 0.5, "kar_faktoru": 1.3, "max_dusus": -0.2}
    assert olcut.bilesik(iyi, s) > 0 > olcut.bilesik({**s, "sharpe": 0.1}, s)
    assert olcut.karli_mi(iyi)[0] and not olcut.karli_mi({**iyi, "toplam_getiri": -0.1})[0]
    assert not olcut.karli_mi({**iyi, "islem_sayisi": 5})[0]


def test_olcut_ileriyi_dogru_tahmin_edene_kayar(evrim_dizini):
    kayitlar = [{"farklar": {"sharpe": 1.0, "isabet": -1.0}, "ileri_fark": 0.01} for _ in range(8)]
    w = olcut.meta_guncelle(kayitlar)
    assert w["sharpe"] > 1.0 > w["isabet"]


# ---------------------------------------------------------------- yaris (son hakem)

def _fiyat_yaz(kod, kapanislar, gunler):
    df = pd.DataFrame({"acilis": kapanislar, "yuksek": kapanislar, "dusuk": kapanislar,
                       "kapanis": kapanislar, "hacim": 1e6}, index=gunler)
    veri._fiyat_yaz(kod, df)


def _yaris_kur(yeni_iyi: bool):
    from mesa import db

    db.tablolari_olustur()
    gunler = pd.bdate_range("2026-12-01", periods=12)
    _fiyat_yaz("AKBNK", 100 * np.cumprod(np.r_[1, np.full(11, 1.02)]), gunler)   # her gun +%2
    _fiyat_yaz("THYAO", 100 * np.cumprod(np.r_[1, np.full(11, 0.99)]), gunler)   # her gun -%1
    kayit = []
    for t in gunler[:-1]:
        kayit += [{"tarih": t, "genom": "yeni", "kod": "AKBNK" if yeni_iyi else "THYAO",
                   "sonuc": "Güçlü AL", "ayarli_skor": 1.0},
                  {"tarih": t, "genom": "eski", "kod": "AKBNK", "sonuc": "BEKLE", "ayarli_skor": 0.0},
                  {"tarih": t, "genom": "eski", "kod": "THYAO", "sonuc": "BEKLE", "ayarli_skor": 0.0},
                  {"tarih": t, "genom": "yeni", "kod": "AKBNK" if not yeni_iyi else "THYAO",
                   "sonuc": "BEKLE", "ayarli_skor": 0.0}]
    golge._kayit_yaz(pd.DataFrame(kayit))
    depo.populasyon_yaz({"yeni": {"genom": {"id": "yeni", "ayarlar": {"sinyal": {"esik": 0.4}}},
                                  "durum": "sampiyon"},
                         "eski": {"genom": {"id": "eski", "ayarlar": {}}, "durum": "onceki_sampiyon"}})
    ayarlar.sampiyon_yolu().write_text(yaml.safe_dump({"id": "yeni", "ayarlar": {"sinyal": {"esik": 0.4}}}))
    depo.yaz("yaris.json", {"yeni": "yeni", "eski": "eski", "durum": "suruyor",
                            "baslangic": gunler[0].date().isoformat()})


def test_yaris_kaybeden_yeni_sampiyon_geri_alinir(evrim_dizini):
    _yaris_kur(yeni_iyi=False)
    skor = golge.ileri_skorlar()
    assert skor["yeni"].iloc[0] == pytest.approx(-0.015) and skor["eski"].iloc[0] == 0.0
    y = golge.yaris_kontrol()
    assert y["durum"] == "geri_alindi" and y["gun"] >= golge.HAKEM_GUN
    assert yaml.safe_load(ayarlar.sampiyon_yolu().read_text())["id"] == "eski"
    pop = depo.populasyon()
    assert pop["eski"]["durum"] == "sampiyon" and pop["yeni"]["durum"] == "golge"   # silinmedi
    assert depo.oku("gecmis.json")[-1]["olay"] == "geri_alma"


def test_yaris_kazanan_yeni_sampiyon_kalir(evrim_dizini):
    _yaris_kur(yeni_iyi=True)
    y = golge.yaris_kontrol()
    assert y["durum"] == "kazandi" and y["yeni_skor"] > y["eski_skor"]
    assert yaml.safe_load(ayarlar.sampiyon_yolu().read_text())["id"] == "yeni"


def test_yaris_erken_karar_vermez(evrim_dizini):
    _yaris_kur(yeni_iyi=False)
    y = depo.oku("yaris.json")
    y["baslangic"] = "2026-12-14"          # yalniz birkac gun
    depo.yaz("yaris.json", y)
    assert golge.yaris_kontrol()["durum"] == "suruyor"


# ---------------------------------------------------------------- secim

def _sonuc(gid, **m):
    taban = {"sharpe": 0.3, "kar_faktoru": 1.1, "isabet": 0.53, "rastgele_yuzdelik": 0.9,
             "max_dusus": -0.3, "istikrar": 0.1, "toplam_getiri": 0.2, "islem_sayisi": 150,
             "aktif_degisken": 0}
    depo.yaz(f"sonuclar/{gid}.json", {"id": gid, "metrikler": {**taban, **m}, "agirliklar": {},
                                      "isaretler": {}, "karne_ozet": []})


def test_secim_karli_ve_daha_iyiyi_hemen_devreye_alir(evrim_dizini, monkeypatch):
    monkeypatch.setattr(dongu, "yayinla", lambda: {})
    sam = G.taban_genom()
    a1 = {**G.taban_genom(), "id": "a1", "kaynak": "mutasyon", "ayarlar": {"sinyal": {"esik": 0.6}}}
    a2 = {**G.taban_genom(), "id": "a2", "kaynak": "mutasyon", "ayarlar": {"sinyal": {"esik": 0.4}}}
    a3 = {**G.taban_genom(), "id": "a3", "kaynak": "mutasyon", "ayarlar": {"sinyal": {"esik": 0.3}}}
    depo.yaz("adaylar.json", {"tarih": "2026-12-19", "sampiyon": sam, "adaylar": [a1, a2, a3]})
    _sonuc("taban")
    _sonuc("a1", sharpe=0.45, kar_faktoru=1.2)
    _sonuc("a2", sharpe=0.9, kar_faktoru=1.5, toplam_getiri=-0.05)   # daha iyi gorunur ama zararda
    # a3 degerlendirilemedi (sonuc yok)
    ozet = dongu.sec_ve_uygula()
    assert ozet["secilen"] == "a1"
    assert yaml.safe_load(ayarlar.sampiyon_yolu().read_text())["id"] == "a1"
    assert ayarlar.ayarlar()["sinyal"]["esik"] == 0.6
    pop = depo.populasyon()
    assert pop["a1"]["durum"] == "sampiyon" and pop["taban"]["durum"] == "onceki_sampiyon"
    assert pop["a2"]["durum"] == "golge" and "a3" in pop                       # cope atilmaz
    assert depo.oku("yaris.json")["eski"] == "taban"
    kararlar = {t["id"]: t["karar"] for t in ozet["adaylar"]}
    assert kararlar == {"a1": "sampiyon", "a2": "golge", "a3": "degerlendirilemedi"}


def test_secim_daha_iyisi_yoksa_sampiyon_korunur(evrim_dizini, monkeypatch):
    monkeypatch.setattr(dongu, "yayinla", lambda: {})
    sam = G.taban_genom()
    a1 = {**G.taban_genom(), "id": "a1", "kaynak": "mutasyon", "ayarlar": {"sinyal": {"esik": 0.6}}}
    depo.yaz("adaylar.json", {"tarih": "2026-12-19", "sampiyon": sam, "adaylar": [a1]})
    _sonuc("taban")
    _sonuc("a1", sharpe=0.1, kar_faktoru=1.05)
    assert dongu.sec_ve_uygula()["secilen"] is None
    assert not ayarlar.sampiyon_yolu().exists()
    assert depo.oku("gecmis.json")[-1]["olay"] == "degisiklik_yok"


def test_aday_uretimi_yapay_zeka_yokken_sablona_duser(evrim_dizini, monkeypatch):
    monkeypatch.setattr(dongu.llm, "serbest_json", lambda s, i: (None, "anahtar yok"))
    monkeypatch.setattr(dongu, "evren_adaylari", lambda adet: [])
    adaylar = dongu.adaylari_uret(adet=10, indir=False)
    assert 8 <= len(adaylar) <= 10
    assert len({G.parmak_izi(a) for a in adaylar}) == len(adaylar)             # tekrar yok
    assert any(a["kaynak"] == "formul" for a in adaylar)
    assert dongu.matris()[0] == "taban"
    assert "sablon" in depo.oku("adaylar.json")["notlar"]["formul_kaynagi"]


# ---------------------------------------------------------------- kod onerisi

@pytest.mark.parametrize("kod,sorun", [
    ("import os\ndef hesapla(f, p):\n    return os.system('x')", "yasak"),
    ("def hesapla(f, p):\n    return f['kapanis'].shift(-1)", "yasak"),
    ("def baska(f, p):\n    return 1", "hesapla"),
    ("def hesapla(f, p):\n    return f['kapanis'].pct_change(5)", None),
])
def test_kod_onerisi_denetimi(kod, sorun):
    sonuc = kod_onerisi.denetle(kod)
    assert (sonuc is None) if sorun is None else (sorun in sonuc)


def test_evrim_sayfasi(gecici_veri):
    from pathlib import Path

    from streamlit.testing.v1 import AppTest

    sayfa = str(Path(__file__).resolve().parents[1] / "pages" / "6_Evrim.py")
    at = AppTest.from_file(sayfa, default_timeout=60).run()
    assert not at.exception and any("henüz çalışmadı" in i.value for i in at.info)
    (gecici_veri / "yayin").mkdir(exist_ok=True)
    (gecici_veri / "yayin" / "evrim.json").write_text(json.dumps({
        "sampiyon": {"id": "g-1-abcdef", "metrikler": {"sharpe": 0.31, "kar_faktoru": 1.35,
                                                      "islem_sayisi": 91},
                     "genom": {"aciklama": "degerlendirme.ufuk: 5 -> 10"}},
        "yaris": {"yeni": "g-1-abcdef", "eski": "taban", "durum": "suruyor", "gun": 2},
        "olcut_agirliklari": {"sharpe": 1.2, "isabet": 0.8},
        "son_hafta": {"adaylar": [{"id": "g-1-abcdef", "kaynak": "mutasyon", "karar": "sampiyon",
                                   "bilesik": 0.37, "metrikler": {"sharpe": 0.31}}]},
        "ileri_liderlik": [{"genom": "g-1-abcdef", "skor": 0.002, "gun": 2}],
        "gecmis": [{"tarih": "2026-12-19", "olay": "yeni_sampiyon", "yeni": "g-1-abcdef",
                    "eski": "taban"}], "populasyon": []}))
    at = AppTest.from_file(sayfa, default_timeout=60).run()
    assert not at.exception
    assert {m.label: m.value for m in at.metric}["Kâr faktörü"] == "1.35"


def test_saglamlik_kapisi_tutarsiz_ve_maliyete_hassasi_reddeder():
    iyi = {"islem_sayisi": 100, "toplam_getiri": 0.3, "kar_faktoru": 1.5,
           "yari1_getiri": 0.1, "yari2_getiri": 0.15, "yuksek_maliyet_getiri": 0.2,
           "yuksek_maliyet_kf": 1.3}
    assert olcut.karli_mi(iyi) == (True, "karli ve saglam")
    assert not olcut.karli_mi({**iyi, "yari1_getiri": -0.02})[0]
    assert not olcut.karli_mi({**iyi, "yuksek_maliyet_getiri": -0.01})[0]
    assert not olcut.karli_mi({**iyi, "yuksek_maliyet_kf": 0.98})[0]
    eski = {k: v for k, v in iyi.items() if not k.startswith(("yari", "yuksek"))}
    assert olcut.karli_mi(eski)[0]                                    # geriye uyum


def test_canli_agirlik_kapi_yoksa_son_pencereye_duser(monkeypatch):
    from mesa import backtest
    from mesa.tipler import Karar, Karne

    class B:
        z = pd.DataFrame({"x": [1.0, 2.0]}, index=pd.MultiIndex.from_tuples(
            [(pd.Timestamp("2020-01-02"), "A"), (pd.Timestamp("2026-01-02"), "A")],
            names=["tarih", "kod"]))

    cagri = {}

    def sahte(b, egitim, anahtar):
        cagri["egitim"] = egitim
        return {"x": 1.0}, {"x": -1}

    monkeypatch.setattr(backtest, "pencere_agirliklari", sahte)
    w, i, k = backtest.canli_agirliklar(B(), [], "2025-11-01")
    assert (w, i, k) == ({"x": 1.0}, {"x": -1}, "pencere")
    assert cagri["egitim"] == ("2022-10-31", "2025-10-31")              # hold-out'a dokunmaz
    kapi = [Karne("y", ic=-0.1, karar=Karar.AKTIF, agirlik=0.5)]
    assert backtest.canli_agirliklar(B(), kapi, "2025-11-01") == ({"y": 0.5}, {"y": -1}, "kapi")


def test_yaris_sinyalsiz_piyasada_karar_vermez_uzar(evrim_dizini):
    _yaris_kur(yeni_iyi=False)
    k = golge._kayit_oku()
    k["sonuc"] = "BEKLE"                       # hic AL yok: 0-0 kanit degildir
    golge._kayit_yaz(k)
    y = golge.yaris_kontrol()
    assert y["durum"] == "suruyor" and y["kanitli_gun"] == 0 and "uzatildi" in y["not"]
    assert yaml.safe_load(ayarlar.sampiyon_yolu().read_text())["id"] == "yeni"


def test_yaris_max_gunde_kanitsiz_biter(evrim_dizini, monkeypatch):
    _yaris_kur(yeni_iyi=False)
    k = golge._kayit_oku()
    k["sonuc"] = "BEKLE"
    golge._kayit_yaz(k)
    monkeypatch.setattr(golge, "HAKEM_MAX_GUN", 5)
    y = golge.yaris_kontrol()
    assert y["durum"] == "kanit_yok"
    assert yaml.safe_load(ayarlar.sampiyon_yolu().read_text())["id"] == "yeni"
    assert depo.oku("gecmis.json")[-1]["olay"] == "yaris_kanitsiz_bitti"


def test_al_e_en_yakin_hisseler():
    from mesa import servis
    from mesa.tipler import Sinyal, Sonuc as SinyalSonucu

    def s(kod, skor, sonuc=SinyalSonucu.BEKLE):
        return Sinyal(kod=kod, tarih=pd.Timestamp("2026-12-16").date(), skor=skor, ayarli_skor=skor,
                      sonuc=sonuc, katkilar=[("x", skor)])

    liste = [s("A", 0.1), s("B", 0.4), s("C", -0.2), s("D", 0.6)]
    t = servis.yakin_adaylar(liste, 0.5)
    assert list(t["Hisse"]) == ["D", "B", "A"] and t["Eşiğe yakınlık"].tolist() == [1.0, 0.8, 0.2]
    assert servis.yakin_adaylar([s("A", 0.7, SinyalSonucu.GUCLU_AL)], 0.5) is None   # AL varsa gerek yok
    assert servis.yakin_adaylar([s("A", -0.1)], 0.5) is None
