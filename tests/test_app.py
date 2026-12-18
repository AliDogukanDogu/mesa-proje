"""Pano (app.py) arayuz testleri: ornek mod ve yayinlanmis veri modu."""

import json
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "pages" / "0_Pano.py")


def test_pano_ornek_modda_acilir(gecici_veri):
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert any("Örnek veri" in i.value for i in at.info)
    assert at.dataframe


def test_pano_aktif_degisken_yokken_golge_modu_aciklar(gecici_veri):
    yayin = gecici_veri / "yayin"
    yayin.mkdir()
    bugun = pd.Timestamp.today().normalize()
    (yayin / "meta.json").write_text(json.dumps({
        "son_veri_gunu": bugun.date().isoformat(), "aktif_degisken_sayisi": 0,
        "rejim_nedeni": "", "askidaki_seriler": [], "agirlik_kesimi": "2025-11-01"}))
    pd.DataFrame({"tarih": [bugun] * 2, "kod": ["AKBNK", "THYAO"], "skor": [0.0, 0.0],
                  "ayarli_skor": [0.0, 0.0], "sonuc": ["BEKLE", "BEKLE"],
                  "katkilar": ["[]", "[]"], "kaynak": ["canlı"] * 2}).to_parquet(yayin / "sinyaller.parquet")
    pd.DataFrame({"tarih": [bugun] * 2, "kod": ["AKBNK", "THYAO"], "golge_skor": [0.4, -0.3],
                  "katkilar": ["[]", "[]"]}).to_parquet(yayin / "golge.parquet")
    (yayin / "karneler.json").write_text(json.dumps([
        {"degisken_id": "getiri_5g", "ic": -0.04, "karar": "RED", "golge": True, "bozulma": True}]))
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert any("Neden her hisse BEKLE" in h.value for h in at.subheader)
    assert any("bozulma" in w.value for w in at.warning)


SAYFA5 = str(Path(__file__).resolve().parents[1] / "pages" / "5_Veri_kaynaklari.py")


def test_veri_kaynaklari_bos_ve_dolu(gecici_veri, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gizli-anahtar-degeri")
    at = AppTest.from_file(SAYFA5, default_timeout=60).run()
    assert not at.exception
    assert any("Henüz haber toplanmadı" in i.value for i in at.info)

    yayin = gecici_veri / "yayin"
    yayin.mkdir()
    (yayin / "haber_ozet.json").write_text(json.dumps({
        "tarih": "2026-12-15T19:05:00+03:00", "toplanan": 120, "yeni_analiz": 30,
        "saglayici_paket": {"groq": 2}, "atlanan_saglayici": {"gemini": "HTTP 429"},
        "gdelt_ton_gun": 1500, "kaynak_hatalari": {},
        "anahtarlar": [{"ad": "GROQ_API_KEY", "baslik": "Groq", "grup": "llm", "tanimli": True}]}))
    pd.DataFrame({"kod": ["THYAO"], "yayin_zamani": ["2026-12-15T10:00+03:00"],
                  "etki_tarihi": ["2026-12-15"], "baslik": ["THY rekor"], "kaynak": ["AA"],
                  "url": ["https://ornek"], "yon": [0.7], "siddet": [3], "olay": ["diger"],
                  "ilgili": [1], "saglayici": ["groq"]}).to_parquet(yayin / "haberler.parquet")
    at = AppTest.from_file(SAYFA5, default_timeout=60).run()
    assert not at.exception
    assert any("groq: 2" in m.value for m in at.markdown)
    tum_metin = " ".join(str(df.value) for df in at.dataframe)
    assert "gizli-anahtar-degeri" not in tum_metin


SAYFA1 = str(Path(__file__).resolve().parents[1] / "pages" / "1_Hisse_detayi.py")


def test_hisse_detayi_teknik_ve_temel_bolumu(gecici_veri):
    at = AppTest.from_file(SAYFA1, default_timeout=60).run()
    assert not at.exception
    assert any("Teknik analiz" in h.value for h in at.subheader)
    assert any("mali tablo verisi henüz yok" in i.value for i in at.info)

    yayin = gecici_veri / "yayin"
    yayin.mkdir()
    (yayin / "analiz.json").write_text(json.dumps({"AKBNK": {
        "tarih": "2026-12-15", "fiyat": 60.0,
        "teknik": [{"gosterge": "RSI (14)", "deger": 72.1, "yorum": "aşırı alım"}],
        "temel": {"donem": "2026-09-30", "kullanilabilir_tarih": "2026-11-29", "fk": 5.2,
                  "pd_dd": 0.9, "roe": 0.25, "kar_buyume": -0.12, "satis_buyume": 0.4}}}))
    at = AppTest.from_file(SAYFA1, default_timeout=60).run()
    assert not at.exception
    degerler = {m.label: m.value for m in at.metric}
    assert degerler["F/K"] == "5.2" and degerler["Kâr büyümesi"] == "−%12.0"


def test_pano_seans_ici_on_sinyal(gecici_veri):
    from mesa.ayarlar import bugun

    yayin = gecici_veri / "yayin"
    yayin.mkdir(exist_ok=True)
    g = bugun().isoformat()
    (yayin / "canli.json").write_text(json.dumps({
        "gun": g, "zaman": g + "T14:30+03:00", "kaynak": "Yahoo Finance (BIST en az 15 dk gecikmeli)",
        "eksik_hisse": ["PGSUS"]}))
    pd.DataFrame({"kod": ["AKBNK"], "sonuc": ["BEKLE"], "fiyat": [61.2], "gun_degisim": [-0.012],
                  "ayarli_skor": [0.1]}).to_parquet(yayin / "canli.parquet")
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert any("Seans içi ön sinyal · 14:30" in h.value for h in at.subheader)
