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
    """Gercek anahtarlar ve .env testlere sizmasin."""
    for a in anahtarlar.ANAHTARLAR:
        monkeypatch.delenv(a.ad, raising=False)
    monkeypatch.setattr(anahtarlar, "ENV_YOLU", tmp_path / ".env")
    monkeypatch.setattr(anahtarlar, "_streamlit_sirri", lambda ad: None)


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
        raise AssertionError(f"beklenmeyen adres {adres}")
    return post


def _anahtarlar(monkeypatch, **degerler):
    for ad, deger in degerler.items():
        monkeypatch.setenv(ad, deger)


# ---------------------------------------------------------------- zincir

def test_deepseek_cevap_vermezse_grok_sorulur(monkeypatch):
    _anahtarlar(monkeypatch, DEEPSEEK_API_KEY="d" * 20, XAI_API_KEY="x" * 20)
    cagrilar = []
    monkeypatch.setattr(llm.requests, "post", _sahte_post(
        {"deepseek": Yanit(503, {"hata": 1}), "x.ai": _openai_yaniti(IYI)}, cagrilar))
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    z = llm.Zincir()
    sonuc = z.siniflandir(BASLIKLAR)
    assert [s.saglayici for s in sonuc] == ["grok", "grok"]
    assert sonuc[0].yon == pytest.approx(0.8) and sonuc[1].olay == "dava_ceza"
    assert cagrilar.count("deepseek") == 2          # 503'te bir kez yeniden denendi
    assert "HTTP 503" in z.gunluk.hata["deepseek"]


def test_gecersiz_json_bir_sonrakine_gecer(monkeypatch):
    _anahtarlar(monkeypatch, DEEPSEEK_API_KEY="d" * 20, GEMINI_API_KEY="g" * 20)
    gemini = Yanit(veri={"candidates": [{"content": {"parts": [{"text": "```json\n" + IYI + "\n```"}]}}]})
    monkeypatch.setattr(llm.requests, "post", _sahte_post(
        {"deepseek": _openai_yaniti("Uzgunum, yardimci olamam."), "googleapis": gemini}, []))
    sonuc = llm.Zincir().siniflandir(BASLIKLAR)
    assert {s.saglayici for s in sonuc} == {"gemini"}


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
    assert z.gunluk.hata["deepseek"] == "anahtar yok"


def test_ag_hatasi_ve_gunluk_sinir(monkeypatch):
    _anahtarlar(monkeypatch, DEEPSEEK_API_KEY="d" * 20, OPENROUTER_API_KEY="o" * 20)
    cagrilar = []
    monkeypatch.setattr(llm.requests, "post", _sahte_post(
        {"deepseek": requests.ConnectionError("yok"), "openrouter": _openai_yaniti(IYI)}, cagrilar))
    z = llm.Zincir(sayac={"openrouter": 10**6})      # gunluk sinir dolu
    sonuc = z.siniflandir(BASLIKLAR)
    assert {s.saglayici for s in sonuc} == {"sozluk"}
    assert "ag hatasi" in z.gunluk.hata["deepseek"] and "sinir" in z.gunluk.hata["openrouter"]
    assert "openrouter" not in cagrilar


def test_paketleme_ve_degerlerin_kirpilmasi(monkeypatch):
    _anahtarlar(monkeypatch, DEEPSEEK_API_KEY="d" * 20)
    asil = llm.ayar()
    monkeypatch.setattr(llm, "ayar", lambda: {**asil, "paket_boyu": 1})

    def post(adres, json=None, headers=None, timeout=None):
        return _openai_yaniti('{"sonuclar":[{"i":0,"yon":7,"siddet":99,"olay":"uydurma"}]}')
    monkeypatch.setattr(llm.requests, "post", post)
    z = llm.Zincir()
    sonuc = z.siniflandir(BASLIKLAR)
    assert z.gunluk.cevap["deepseek"] == 2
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

    # 6 anahtar sirayla sorulur: EVDS'ye deger, digerleri bos (atla)
    sonuc = CliRunner().invoke(app, ["kurulum"], input="evds-anahtar-123\n\n\n\n\n\n")
    assert sonuc.exit_code == 0, sonuc.output
    assert "evds-anahtar-123" not in sonuc.output              # deger ekrana yazilmaz
    assert anahtarlar.al("EVDS_API_KEY") == "evds-anahtar-123"
    assert anahtarlar.al("DEEPSEEK_API_KEY") is None
    assert anahtarlar.maskele("evds-anahtar-123") == "evd…23"


def test_durum_degerleri_sizdirmaz(monkeypatch):
    monkeypatch.setenv("XAI_API_KEY", "gizli-deger-123")
    d = {x["ad"]: x for x in anahtarlar.durum()}
    assert d["XAI_API_KEY"]["tanimli"] is True and d["EVDS_API_KEY"]["tanimli"] is False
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
