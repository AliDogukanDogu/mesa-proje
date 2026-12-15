"""Haber analizi, LLM saglayici zinciri ve anahtar yonetimi. Testler internete cikmaz:
tum HTTP cagrilari sahte yanitlarla degistirilir."""

import json
from datetime import datetime

import numpy as np
import pandas as pd
import pytest
import requests
from typer.testing import CliRunner

from mesa import anahtarlar, haber, llm, ozellik
from mesa.ayarlar import ISTANBUL

BASLIKLAR = [{"kod": "THYAO", "ad": "Turk Hava Yollari", "baslik": "THY rekor kar acikladi"},
             {"kod": "ASELS", "ad": "Aselsan", "baslik": "Aselsan'a sorusturma acildi"}]


@pytest.fixture(autouse=True)
def yalitim(tmp_path, monkeypatch):
    """Gercek anahtarlar, .env, ag ve yerel model testlere sizmasin."""
    for a in anahtarlar.ANAHTARLAR:
        monkeypatch.delenv(a.ad, raising=False)
    monkeypatch.setattr(anahtarlar, "ENV_YOLU", tmp_path / ".env")
    monkeypatch.setattr(anahtarlar, "_streamlit_sirri", lambda ad: None)

    def ag_yok(*a, **k):
        raise requests.ConnectionError("testte ag yok")
    monkeypatch.setattr(llm.requests, "post", ag_yok)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)

    def model_yok(model):
        raise llm.SaglayiciHatasi("testte yerel model yok")
    monkeypatch.setattr(llm, "_yerel_boru", model_yok)


class Yanit:
    def __init__(self, durum=200, veri=None, metin=None, basliklar=None):
        self.status_code = durum
        self._veri = veri
        self.text = metin if metin is not None else json.dumps(veri)
        self.headers = basliklar or {"content-type": "application/json"}

    def json(self):
        if self._veri is None:
            raise ValueError("json degil")
        return self._veri

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))


def _openai_yaniti(icerik: str) -> Yanit:
    return Yanit(veri={"choices": [{"message": {"content": icerik}}]})


IYI = json.dumps({"sonuclar": [{"i": 0, "yon": 0.8, "siddet": 4, "olay": "bilanco", "ilgili": True},
                               {"i": 1, "yon": -0.7, "siddet": 4, "olay": "dava_ceza", "ilgili": True}]})


def _sahte_post(davranis: dict, cagrilar: list):
    """davranis: adres parcasi -> Yanit ya da Exception."""
    def post(adres, json=None, headers=None, timeout=None):
        for parca, sonuc in davranis.items():
            if parca in adres:
                cagrilar.append(parca)
                if isinstance(sonuc, Exception):
                    raise sonuc
                return sonuc
        raise requests.ConnectionError(f"testte ag yok: {adres}")
    return post


def _anahtarlar(monkeypatch, **degerler):
    for ad, deger in degerler.items():
        monkeypatch.setenv(ad, deger)


# ---------------------------------------------------------------- zincir

def test_gemini_cevap_vermezse_groq_sorulur(monkeypatch):
    _anahtarlar(monkeypatch, GEMINI_API_KEY="g" * 20, GROQ_API_KEY="q" * 20)
    cagrilar = []
    monkeypatch.setattr(llm.requests, "post", _sahte_post(
        {"googleapis": Yanit(503, {"hata": 1}), "groq": _openai_yaniti(IYI)}, cagrilar))
    z = llm.Zincir()
    sonuc = z.siniflandir(BASLIKLAR)
    assert [s.saglayici for s in sonuc] == ["groq", "groq"]
    assert sonuc[0].yon == pytest.approx(0.8) and sonuc[1].olay == "dava_ceza"
    assert cagrilar.count("googleapis") == 2        # 503'te bir kez yeniden denendi
    assert "HTTP 503" in z.gunluk.hata["gemini"]


def test_gecersiz_json_bir_sonrakine_gecer(monkeypatch):
    _anahtarlar(monkeypatch, GROQ_API_KEY="q" * 20, ZAI_API_KEY="z" * 20)
    monkeypatch.setattr(llm.requests, "post", _sahte_post(
        {"groq": _openai_yaniti("Uzgunum, yardimci olamam."),
         "z.ai": _openai_yaniti("```json\n" + IYI + "\n```")}, []))
    sonuc = llm.Zincir().siniflandir(BASLIKLAR)
    assert {s.saglayici for s in sonuc} == {"zai"}


def test_gemini_bicimi_cozulur(monkeypatch):
    _anahtarlar(monkeypatch, GEMINI_API_KEY="g" * 20)
    gemini = Yanit(veri={"candidates": [{"content": {"parts": [{"text": IYI}]}}]})
    monkeypatch.setattr(llm.requests, "post", _sahte_post({"googleapis": gemini}, []))
    assert {s.saglayici for s in llm.Zincir().siniflandir(BASLIKLAR)} == {"gemini"}


def test_cloudflare_hesap_kimligi_adrese_girer(monkeypatch):
    _anahtarlar(monkeypatch, CLOUDFLARE_API_TOKEN="t" * 20)
    z = llm.Zincir(sira=["cloudflare"])
    assert z.siniflandir(BASLIKLAR)[0].saglayici == "sozluk"
    assert "CLOUDFLARE_ACCOUNT_ID yok" in z.gunluk.hata["cloudflare"]
    _anahtarlar(monkeypatch, CLOUDFLARE_ACCOUNT_ID="hesap123")
    adresler = []

    def post(adres, json=None, headers=None, timeout=None):
        adresler.append(adres)
        return _openai_yaniti(IYI)
    monkeypatch.setattr(llm.requests, "post", post)
    assert llm.Zincir(sira=["cloudflare"]).siniflandir(BASLIKLAR)[0].saglayici == "cloudflare"
    assert adresler == ["https://api.cloudflare.com/client/v4/accounts/hesap123/ai/v1/chat/completions"]


def test_anahtarsiz_saglayici_yetki_basligi_gondermez(monkeypatch):
    basliklar = []

    def post(adres, json=None, headers=None, timeout=None):
        basliklar.append(headers)
        return _openai_yaniti(IYI)
    monkeypatch.setattr(llm.requests, "post", post)
    sonuc = llm.Zincir(sira=["pollinations"]).siniflandir(BASLIKLAR)
    assert sonuc[0].saglayici == "pollinations" and "Authorization" not in basliklar[0]


def test_yerel_model_sonucu(monkeypatch):
    def boru(metinler):
        return [[{"label": "positive", "score": 0.9}, {"label": "neutral", "score": 0.07},
                 {"label": "negative", "score": 0.03}],
                [{"label": "LABEL_0", "score": 0.8}, {"label": "LABEL_1", "score": 0.15},
                 {"label": "LABEL_2", "score": 0.05}]]
    monkeypatch.setattr(llm, "_yerel_boru", lambda model: boru)
    sonuc = llm.Zincir(sira=["finturkbert"]).siniflandir(BASLIKLAR)
    assert [s.saglayici for s in sonuc] == ["finturkbert", "finturkbert"]
    assert sonuc[0].yon == pytest.approx(0.87) and sonuc[0].siddet == 4
    assert sonuc[1].yon == pytest.approx(-0.75) and sonuc[1].olay == "dava_ceza"
    notr = llm.yerel_sonuc([{"label": "neutral", "score": 0.9}, {"label": "positive", "score": 0.1}], "x")
    assert notr.siddet == 1


def test_eksik_cevap_paketi_reddedilir(monkeypatch):
    _anahtarlar(monkeypatch, GROQ_API_KEY="q" * 20)
    yarim = json.dumps({"sonuclar": [{"i": 0, "yon": 0.5, "siddet": 2}]})
    monkeypatch.setattr(llm.requests, "post", _sahte_post({"groq": _openai_yaniti(yarim)}, []))
    sonuc = llm.Zincir().siniflandir(BASLIKLAR)
    assert {s.saglayici for s in sonuc} == {"sozluk"}


def test_hic_anahtar_yoksa_sozluk_calisir():
    z = llm.Zincir()
    sonuc = z.siniflandir(BASLIKLAR)
    assert len(sonuc) == 2 and {s.saglayici for s in sonuc} == {"sozluk"}
    assert sonuc[0].yon > 0 > sonuc[1].yon
    assert z.gunluk.hata["gemini"] == "anahtar yok"
    assert "ag hatasi" in z.gunluk.hata["pollinations"]        # anahtarsiz ama ulasilamadi
    assert "yerel model" in z.gunluk.hata["finturkbert"]


def test_zincirde_ucretli_saglayici_yok():
    c = llm.ayar()
    assert not {"deepseek", "grok", "xai"} & (set(c["llm_sirasi"]) | set(c["saglayicilar"]))
    assert not {"DEEPSEEK_API_KEY", "XAI_API_KEY"} & {a.ad for a in anahtarlar.ANAHTARLAR}


def test_ag_hatasi_ve_gunluk_sinir(monkeypatch):
    _anahtarlar(monkeypatch, NVIDIA_API_KEY="n" * 20, OPENROUTER_API_KEY="o" * 20)
    cagrilar = []
    monkeypatch.setattr(llm.requests, "post", _sahte_post(
        {"nvidia": requests.ConnectionError("yok"), "openrouter": _openai_yaniti(IYI)}, cagrilar))
    z = llm.Zincir(sira=["openrouter", "nvidia", "sozluk"], sayac={"openrouter": 10**6})
    sonuc = z.siniflandir(BASLIKLAR)
    assert {s.saglayici for s in sonuc} == {"sozluk"}
    assert "ag hatasi" in z.gunluk.hata["nvidia"] and "sinir" in z.gunluk.hata["openrouter"]
    assert "openrouter" not in cagrilar


def test_paketleme_ve_degerlerin_kirpilmasi(monkeypatch):
    _anahtarlar(monkeypatch, GROQ_API_KEY="q" * 20)
    asil = llm.ayar()
    monkeypatch.setattr(llm, "ayar", lambda: {**asil, "paket_boyu": 1})

    def post(adres, json=None, headers=None, timeout=None):
        return _openai_yaniti('{"sonuclar":[{"i":0,"yon":7,"siddet":99,"olay":"uydurma"}]}')
    monkeypatch.setattr(llm.requests, "post", post)
    z = llm.Zincir()
    sonuc = z.siniflandir(BASLIKLAR)
    assert z.gunluk.cevap["groq"] == 2
    assert sonuc[0].yon == 1.0 and sonuc[0].siddet == 5 and sonuc[0].olay == "diger"


@pytest.mark.parametrize("baslik,isaret", [
    ("Ereğli'den rekor temettü kararı", 1), ("Şirket İFLAS erteleme başvurusu yaptı", -1),
    ("Genel kurul toplantısı yapıldı", 0), ("Kredi notu düşürüldü", -1)])
def test_sozluk_turkce_karakterler(baslik, isaret):
    s = llm.sozluk_siniflandir(baslik)
    assert np.sign(s.yon) == isaret


# ---------------------------------------------------------------- kaynaklar ve zaman

RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Aselsan yeni ihracat sözleşmesi imzaladı - Dünya</title><link>https://ornek/1</link>
<pubDate>Mon, 14 Dec 2026 12:30:00 GMT</pubDate><source url="x">Dünya</source></item>
<item><title>Bozuk tarihli haber</title><pubDate>dun</pubDate></item>
</channel></rss>"""


def test_rss_cozumleme():
    ogeler = haber.rss_coz(RSS)
    assert len(ogeler) == 1
    assert ogeler[0]["baslik"] == "Aselsan yeni ihracat sözleşmesi imzaladı"
    assert ogeler[0]["kaynak"] == "Dünya"
    assert haber.rss_coz("<html>") == []


@pytest.mark.parametrize("zaman,beklenen", [
    ("2026-12-14 17:59", "2026-12-14"),   # pazartesi, kapanistan once
    ("2026-12-14 18:05", "2026-12-15"),   # kapanistan sonra -> sali
    ("2026-12-18 19:00", "2026-12-21"),   # cuma aksami -> pazartesi
    ("2026-12-19 10:00", "2026-12-21"),   # cumartesi -> pazartesi
])
def test_etki_tarihi_lookahead(zaman, beklenen):
    t = datetime.fromisoformat(zaman).replace(tzinfo=ISTANBUL)
    assert haber.etki_tarihi(t).isoformat() == beklenen


def test_gdelt_ton_cozumleme():
    veri = {"timeline": [{"series": "Average Tone", "data": [
        {"date": "20261201T000000Z", "value": -2.5}, {"date": "20261202T000000Z", "value": 1.0},
        {"date": "bozuk", "value": 3}]}]}
    s = haber.gdelt_ton_coz(veri)
    assert list(s.round(2)) == [-2.5, 1.0]
    assert haber.gdelt_ton_coz({"hata": "x"}).empty


def test_haberler_bir_kez_analiz_edilir_ve_tablo_kurulur(gecici_veri):
    ham = {"ASELS": haber.rss_coz(RSS), "THYAO": [
        {"baslik": "THY'ye ceza", "kaynak": "AA", "url": "u",
         "yayin_zamani": datetime(2026, 12, 14, 19, 0, tzinfo=ISTANBUL)}]}
    ilk = haber.haberleri_isle(ham)
    assert len(ilk) == 2 and set(ilk["saglayici"]) == {"sozluk"}
    assert haber.haberleri_isle(ham).empty                  # ikinci calismada yeniden analiz yok
    tablolar = haber.gunluk_tablolar(kodlar=["ASELS", "THYAO", "AKBNK"])
    assert tablolar["THYAO"].index[0] == pd.Timestamp("2026-12-15")   # 19:00 -> ertesi gun
    assert tablolar["THYAO"]["skor"].iloc[0] < 0 < tablolar["ASELS"]["skor"].iloc[0]
    assert tablolar["AKBNK"]["adet"].sum() == 0              # izlenen ama haberi yok
    assert tablolar["AKBNK"].attrs["baslangic"] == pd.Timestamp("2026-12-14")


def test_haber_degiskeni_toplama_oncesi_nan_sonrasi_sifir():
    gunler = pd.bdate_range("2026-11-02", "2026-12-31")
    tablo = pd.DataFrame({"skor": [0.8], "adet": [1]}, index=pd.DatetimeIndex(["2026-12-05"]))  # cumartesi
    tablo.attrs["baslangic"] = pd.Timestamp("2026-12-01")
    fiyat = pd.DataFrame({"kapanis": np.linspace(10, 11, len(gunler))}, index=gunler)
    s = ozellik.ham_degisken("haber_skoru", fiyat, {}, haber=tablo)
    assert s[:"2026-11-30"].isna().all()
    assert s["2026-12-01"] == 0.0 and s["2026-12-04"] == 0.0
    assert s["2026-12-07"] > 0                                # hafta sonu haberi pazartesiye
    assert s["2026-12-08"] < s["2026-12-07"]                  # sonum
    bos = ozellik.ham_degisken("haber_ton", fiyat, {}, haber=None)
    assert bos.isna().all()


# ---------------------------------------------------------------- anahtarlar ve CLI

def test_env_yaz_korur_ve_gunceller(tmp_path):
    yol = tmp_path / ".env"
    yol.write_text("# yorum\nMESA_DB=x.db\nEVDS_API_KEY=eski\n", encoding="utf-8")
    anahtarlar.env_yaz({"EVDS_API_KEY": "yeni123456", "GROQ_API_KEY": "gq"}, yol)
    metin = yol.read_text(encoding="utf-8")
    assert "# yorum" in metin and "MESA_DB=x.db" in metin
    assert "EVDS_API_KEY=yeni123456" in metin and "eski" not in metin and "GROQ_API_KEY=gq" in metin
    anahtarlar.env_yaz({"GROQ_API_KEY": ""}, yol)
    assert "GROQ_API_KEY" not in yol.read_text(encoding="utf-8")


def test_kurulum_sihirbazi_sorar_ve_yazar():
    from mesa.cli import app

    # anahtarlar sirayla sorulur: EVDS'ye deger, digerleri bos (atla)
    girdi = "evds-anahtar-123\n" + "\n" * (len(anahtarlar.ANAHTARLAR) - 1)
    sonuc = CliRunner().invoke(app, ["kurulum"], input=girdi)
    assert sonuc.exit_code == 0, sonuc.output
    assert "evds-anahtar-123" not in sonuc.output              # deger ekrana yazilmaz
    assert anahtarlar.al("EVDS_API_KEY") == "evds-anahtar-123"
    assert anahtarlar.al("GEMINI_API_KEY") is None
    assert "UCRETSIZ" in sonuc.output
    assert anahtarlar.maskele("evds-anahtar-123") == "evd…23"


def test_durum_degerleri_sizdirmaz(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gizli-deger-123")
    d = {x["ad"]: x for x in anahtarlar.durum()}
    assert d["GROQ_API_KEY"]["tanimli"] is True and d["EVDS_API_KEY"]["tanimli"] is False
    assert "gizli-deger-123" not in json.dumps(d)


def test_kisa_gecmisli_degisken_red_degil_veri_bekleniyor(sentetik_piyasa):
    from mesa import degerlendirme, kayit
    from mesa.tipler import Karar

    fiyatlar, piyasa = sentetik_piyasa(700)
    gunler = fiyatlar["AKBNK"].index[-120:]
    rng = np.random.default_rng(3)
    tablolar = {}
    for kod in fiyatlar:
        t = pd.DataFrame({"skor": rng.normal(0, 0.4, len(gunler)), "adet": rng.integers(0, 3, len(gunler))},
                         index=gunler)
        t.attrs["baslangic"] = gunler[0]
        tablolar[kod] = t
    secili = [k for k in kayit.dogrula(kayit.degiskenleri_oku())
              if k["id"] in ("z_sapma_5", "haber_skoru", "haber_ton")]
    b = degerlendirme.baglam_olustur(fiyatlar=fiyatlar, piyasa=piyasa, makro={},
                                     degisken_listesi=secili, haber_tablolari=tablolar)
    k = {x.degisken_id: x for x in degerlendirme.karneleri_uret(b)}
    assert k["haber_skoru"].veri_durumu == "birikiyor" and 0 < k["haber_skoru"].gozlem_gun < 504
    assert k["haber_skoru"].karar == Karar.VERI_BEKLENIYOR
    assert k["haber_ton"].veri_durumu == "yok" and k["haber_ton"].karar == Karar.VERI_BEKLENIYOR
    assert k["z_sapma_5"].veri_durumu == "yeterli" and k["z_sapma_5"].karar != Karar.VERI_BEKLENIYOR


def test_gdelt_gecmis_bos_dilimlerde_durur(gecici_veri, monkeypatch):
    from datetime import date as _date

    cagrilar = []

    def sahte(kod, oturum=None, bas=None, bit=None):
        cagrilar.append((bas, bit))
        if len(cagrilar) == 1:                     # yalniz en yeni dilim dolu
            return pd.Series([1.5, -0.5], index=pd.DatetimeIndex([bit - pd.Timedelta(days=1), bit]))
        return pd.Series(dtype=float)

    monkeypatch.setattr(haber, "gdelt_ton_cek", sahte)
    monkeypatch.setattr(haber.time, "sleep", lambda s: None)
    sonuc = haber.gdelt_gecmis_doldur(_date(2017, 6, 1), kodlar=["ASELS"])
    assert sonuc == {"ASELS": 2} and len(cagrilar) == 3     # 1 dolu + 2 bos dilim, sonra dur
    assert all(b < a for (_, a), (b, _) in zip(cagrilar, cagrilar[1:]))   # geriye dogru
    assert len(haber.ton_oku()) == 2


# ---------------------------------------------------------------- ucretsiz haber kaynaklari

API_ORNEKLERI = {
    "newsdata": {"results": [{"title": "Aselsan yeni sözleşme imzaladı", "link": "https://a",
                              "pubDate": "2026-12-14 09:00:00", "source_name": "AA"}]},
    "gnews": {"articles": [{"title": "Aselsan ihracat rekoru", "url": "https://b",
                            "publishedAt": "2026-12-14T16:30:00Z", "source": {"name": "Dünya"}}]},
    "currents": {"news": [{"title": "Aselsan hisseleri yükseldi", "url": "https://c",
                           "published": "2026-12-14 08:00:00 +0000", "author": "NTV"}]},
    "marketaux": {"data": [{"title": "Aselsan wins contract", "url": "https://d",
                            "published_at": "2026-12-14T10:00:00.000000Z", "source": "reuters.com"},
                           {"title": "", "url": "x", "published_at": "2026-12-14T10:00:00Z"}]},
}


@pytest.mark.parametrize("kaynak", list(API_ORNEKLERI))
def test_api_yanitlari_ortak_bicime_cevrilir(kaynak):
    ogeler = haber.api_coz(kaynak, API_ORNEKLERI[kaynak])
    assert len(ogeler) == 1 and ogeler[0]["baslik"].startswith("Aselsan")
    assert ogeler[0]["yayin_zamani"].tzinfo is not None
    assert haber.api_coz(kaynak, {}) == []


def test_gnews_utc_saati_istanbula_cevrilir():
    o = haber.api_coz("gnews", API_ORNEKLERI["gnews"])[0]
    # 16:30 UTC = 19:30 Istanbul -> kapanistan sonra -> ertesi islem gunu
    assert haber.etki_tarihi(o["yayin_zamani"]).isoformat() == "2026-12-15"


@pytest.mark.parametrize("kod,baslik,beklenen", [
    ("THYAO", "THY yeni uçak siparişi verdi", True),
    ("THYAO", "Pythyon kütüphanesi", False),
    ("ASELS", "ASELSAN'dan yeni teslimat", True),
    ("AKBNK", "Garanti BBVA faiz indirdi", False),
])
def test_baslik_hisse_eslesmesi(kod, baslik, beklenen):
    assert haber._ilgili_mi(kod, baslik) is beklenen


def test_uctan_uca_ucretsiz_kaynaklar(gecici_veri, monkeypatch):
    monkeypatch.setenv("NEWSDATA_API_KEY", "nd-anahtar")
    istenen = []

    class Y:
        def __init__(self, metin=None, veri=None):
            self.text, self._v, self.status_code = metin or "", veri, 200

        def raise_for_status(self):
            pass

        def json(self):
            return self._v

    ortak = '<rss><channel><item><title>Aselsan yeni sözleşme imzaladı - AA</title><link>u</link>' \
            '<pubDate>Mon, 14 Dec 2026 09:00:00 GMT</pubDate><source>AA</source></item></channel></rss>'

    def get(self, adres, params=None, headers=None, timeout=None):
        istenen.append(adres)
        if "newsdata" in adres:
            assert params["apikey"] == "nd-anahtar" and params["country"] == "tr"
            return Y(veri=API_ORNEKLERI["newsdata"] if "Aselsan" in params["q"] else {"results": []})
        if "gdeltproject" in adres:
            return Y(veri={"timeline": [{"data": [{"date": "20261214T000000Z", "value": 1.2}]}]})
        if "news.google" in adres:
            return Y(metin=ortak if "Aselsan" in adres else "<rss/>")
        if "aa.com.tr" in adres:
            return Y(metin=ortak)
        raise requests.ConnectionError("kapali")

    monkeypatch.setattr(haber.requests.Session, "get", get)
    monkeypatch.setattr(haber.time, "sleep", lambda s: None)
    from mesa import yayin
    monkeypatch.setattr(yayin, "yayin_dizini", lambda: gecici_veri / "yayin")
    ozet = haber.haberleri_guncelle(["ASELS", "THYAO"])
    assert ozet["kaynak_basina"]["newsdata"] == 1 and ozet["kaynak_basina"]["rss"] == 1
    assert ozet["yeni_analiz"] == 1                  # ayni baslik uc kaynaktan geldi: bir kez
    assert not any("gnews" in a or "marketaux" in a for a in istenen)   # anahtarsiz: istek yok
    assert any(k.startswith("rss:") for k in ozet["kaynak_hatalari"])
    assert ozet["gdelt_ton_gun"] == 2
