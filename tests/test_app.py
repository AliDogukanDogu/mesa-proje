"""Pano (app.py) arayuz testleri: ornek mod ve yayinlanmis veri modu."""

import json
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")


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
