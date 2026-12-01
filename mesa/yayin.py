"""Yayin dosyalari. SORUMLU: A.

GitHub Actions her is gunu veriyi gunceller, sinyalleri uretir ve ozet dosyalari `veri` dalina
yazar (data/yayin/). Arayuz (Streamlit Cloud) bu dosyalari once yerel klasorden, yoksa
config/ayarlar.yaml -> yayin.url adresinden okur. MESA_UZAK=0 uzaktan okumayi kapatir (testler).

Dosyalar: meta.json, sinyaller.parquet, fiyatlar.parquet, karneler.json, agirliklar.json,
backtest.json, backtest_egri.parquet, holdout.json
"""

import io
import json
import os
import time
import urllib.request
from pathlib import Path

import pandas as pd

from mesa import db
from mesa.ayarlar import ayarlar

TTL_SANIYE = 900
_onbellek: dict[str, tuple[float, bytes | None]] = {}


def veri_dizini() -> Path:
    return db.veritabani_yolu().parent


def yayin_dizini() -> Path:
    return veri_dizini() / "yayin"


def uzak_url() -> str | None:
    if os.getenv("MESA_UZAK", "1") == "0":
        return None
    return os.getenv("MESA_VERI_URL") or (ayarlar().get("yayin") or {}).get("url")


def _ham(ad: str, yerel: bool = False) -> bytes | None:
    dosya = yayin_dizini() / ad
    if dosya.exists():
        return dosya.read_bytes()
    url = None if yerel else uzak_url()
    if not url:
        return None
    simdi = time.time()
    kayit = _onbellek.get(ad)
    if kayit and simdi - kayit[0] < TTL_SANIYE:
        return kayit[1]
    try:
        with urllib.request.urlopen(f"{url.rstrip('/')}/{ad}", timeout=10) as yanit:
            icerik = yanit.read()
    except Exception:
        icerik = kayit[1] if kayit else None
    # Bulunamayan dosya yalniz ~1 dakika hatirlanir; yeni yayin cabuk gorunsun.
    _onbellek[ad] = (simdi if icerik is not None else simdi - TTL_SANIYE + 60, icerik)
    return icerik


def oku_json(ad: str, varsayilan=None, yerel: bool = False):
    icerik = _ham(ad, yerel)
    if icerik is None:
        return varsayilan
    try:
        return json.loads(icerik.decode("utf-8"))
    except ValueError:
        return varsayilan


def oku_tablo(ad: str, yerel: bool = False) -> pd.DataFrame | None:
    icerik = _ham(ad, yerel)
    if icerik is None:
        return None
    try:
        return pd.read_parquet(io.BytesIO(icerik))
    except Exception:
        return None


def yaz_json(ad: str, nesne) -> None:
    yayin_dizini().mkdir(parents=True, exist_ok=True)
    (yayin_dizini() / ad).write_text(json.dumps(nesne, ensure_ascii=False, indent=2, default=str),
                                     encoding="utf-8")


def yaz_tablo(ad: str, df: pd.DataFrame) -> None:
    yayin_dizini().mkdir(parents=True, exist_ok=True)
    df.to_parquet(yayin_dizini() / ad, index=False)


def mevcut_mu() -> bool:
    """Yayinlanmis gercek veri var mi (yerel ya da uzak)?"""
    return oku_json("meta.json") is not None
