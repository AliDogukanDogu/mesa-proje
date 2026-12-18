"""Faktorler sayfasi: veri yokken ve faktor raporu yayinlanmisken hatasiz acilir."""

import json
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

SAYFA = str(Path(__file__).resolve().parents[1] / "pages" / "7_Faktorler.py")


def test_faktorler_bos_ve_dolu(gecici_veri):
    at = AppTest.from_file(SAYFA, default_timeout=60).run()
    assert not at.exception

    yayin = gecici_veri / "yayin"
    yayin.mkdir()
    bugun = pd.Timestamp.today().normalize()
    (yayin / "meta.json").write_text(json.dumps({"son_veri_gunu": bugun.date().isoformat(),
                                                 "sinyal_modeli": "faktor"}))
    pd.DataFrame({"tarih": [bugun] * 2, "kod": ["AKBNK", "THYAO"], "skor": [0.2, -0.1],
                  "ayarli_skor": [0.2, -0.1], "sonuc": ["Güçlü AL", "SAT / azalt"],
                  "katkilar": ['[["momentum", 0.15], ["deger_kar", 0.05]]',
                               '[["momentum", -0.2], ["deger_defter", 0.1]]'],
                  "kaynak": ["canlı"] * 2, "model": ["faktor"] * 2}).to_parquet(yayin / "sinyaller.parquet")
    (yayin / "faktor.json").write_text(json.dumps({
        "agirliklar": {"momentum": 0.5, "deger_defter": 0.25, "deger_kar": 0.25},
        "faktorler": [{"faktor": "momentum", "aciklama": "Son 12 ay", "ay": 100, "ort_ic": 0.05,
                       "t": 2.1, "isabet": 0.58, "karar": "destekleniyor"},
                      {"faktor": "geri_donus", "aciklama": "Son 1 ay", "ay": 100, "ort_ic": -0.02,
                       "t": -1.0, "isabet": 0.45, "karar": "desteklenmiyor"}]}))
    at = AppTest.from_file(SAYFA, default_timeout=60).run()
    assert not at.exception
    metin = " ".join(str(d.value) for d in at.dataframe)
    assert "destekleniyor" in metin and "Momentum" in metin
