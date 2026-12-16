"""Config dosyalarini okur.

Katmanlar (alttan uste):
  1. config/*.yaml                 - elle yazilan temel ayarlar (depoda)
  2. <veri>/evrim/sampiyon.yaml    - evrim dongusunun secip devreye aldigi "sampiyon" genom
  3. ust_katman_ile(genom) blogu   - degerlendirilen aday genom (yalniz o blok icinde)
Genom yalniz ust katmandaki anahtarlari degistirir: ayarlar (derin birlesim), ek_hisseler,
ek_degiskenler, cikarilan_degiskenler. Bkz. mesa/evrim/genom.py.
"""

from __future__ import annotations

import contextvars
import copy
import os
from contextlib import contextmanager
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

KOK = Path(__file__).resolve().parent.parent
CONFIG = KOK / "config"
ISTANBUL = ZoneInfo("Europe/Istanbul")

_UST: contextvars.ContextVar[dict | None] = contextvars.ContextVar("mesa_ust_katman", default=None)
_SAMPIYON_ONBELLEK: dict = {"anahtar": None, "veri": {}}
_BIRLESIK: dict = {}


def bugun() -> date:
    """Istanbul saatine gore bugunun tarihi. date.today() yerine bunu kullan."""
    return datetime.now(tz=ISTANBUL).date()


# ---------------------------------------------------------------- katmanlar

def derin_birlestir(taban: dict, ust: dict) -> dict:
    sonuc = copy.deepcopy(taban)
    for k, v in (ust or {}).items():
        if isinstance(v, dict) and isinstance(sonuc.get(k), dict):
            sonuc[k] = derin_birlestir(sonuc[k], v)
        else:
            sonuc[k] = copy.deepcopy(v)
    return sonuc


def sampiyon_yolu() -> Path:
    return Path(os.getenv("MESA_DB", "data/mesa.db")).parent / "evrim" / "sampiyon.yaml"


def sampiyon_genomu() -> dict:
    """Devredeki sampiyon genom (yoksa bos). Dosya degisince yeniden okunur.
    MESA_SAMPIYON=0 ile kapatilir (testler, temel ayarlarla calisma)."""
    if os.getenv("MESA_SAMPIYON", "1") == "0":
        return {}
    yol = sampiyon_yolu()
    try:
        anahtar = (str(yol), yol.stat().st_mtime_ns)
    except OSError:
        return {}
    if _SAMPIYON_ONBELLEK["anahtar"] != anahtar:
        _SAMPIYON_ONBELLEK["veri"] = yaml.safe_load(yol.read_text(encoding="utf-8")) or {}
        _SAMPIYON_ONBELLEK["anahtar"] = anahtar
    return _SAMPIYON_ONBELLEK["veri"]


def etkin_genom() -> dict:
    """Su an gecerli genom: aday blogu icindeysek aday, degilse sampiyon."""
    ust = _UST.get()
    return ust if ust is not None else sampiyon_genomu()


def _genom_anahtari() -> tuple:
    ust = _UST.get()
    if ust is not None:
        return ("ust", id(ust))
    return ("sampiyon", _SAMPIYON_ONBELLEK["anahtar"] if sampiyon_genomu() else None)


@contextmanager
def ust_katman_ile(genom: dict | None):
    """Blok icinde ayarlar/hisseler/degiskenler verilen genomla okunur (sampiyonun yerine)."""
    belirtec = _UST.set(genom or {})
    try:
        yield
    finally:
        _UST.reset(belirtec)


# ---------------------------------------------------------------- temel dosyalar

@lru_cache
def _taban_ayarlar() -> dict:
    return yaml.safe_load((CONFIG / "ayarlar.yaml").read_text(encoding="utf-8"))


@lru_cache
def _taban_hisseler() -> dict:
    return yaml.safe_load((CONFIG / "hisseler.yaml").read_text(encoding="utf-8"))


@lru_cache
def _taban_sektorler() -> dict:
    yol = CONFIG / "sektorler.yaml"
    if not yol.exists():
        return {"kategoriler": {}, "sektor_serileri": {}}
    return yaml.safe_load(yol.read_text(encoding="utf-8"))


def _onbellekli(ad: str, uret):
    anahtar = (ad, _genom_anahtari())
    if anahtar not in _BIRLESIK:
        if len(_BIRLESIK) > 256:
            _BIRLESIK.clear()
        _BIRLESIK[anahtar] = uret()
    return _BIRLESIK[anahtar]


# ---------------------------------------------------------------- herkese acik okuyucular

def ayarlar() -> dict:
    """config/ayarlar.yaml + etkin genomun 'ayarlar' ust katmani."""
    return _onbellekli("ayarlar", lambda: derin_birlestir(_taban_ayarlar(),
                                                          etkin_genom().get("ayarlar") or {}))


def hisseler() -> dict:
    """config/hisseler.yaml + genomun eklemis oldugu hisseler (ek_hisseler)."""
    def uret():
        h = copy.deepcopy(_taban_hisseler())
        mevcut = {x["kod"] for x in h["hisseler"]}
        for ek in etkin_genom().get("ek_hisseler") or []:
            if ek["kod"] not in mevcut:
                h["hisseler"].append({k: ek[k] for k in ("kod", "ad", "sektor") if k in ek})
                mevcut.add(ek["kod"])
        return h
    return _onbellekli("hisseler", uret)


def hisse_kodlari() -> list[str]:
    """Evrendeki hisselerin kodlari, ornek: ['AKBNK', 'GARAN', ...]."""
    return [h["kod"] for h in hisseler()["hisseler"]]


def sektorler() -> dict:
    """config/sektorler.yaml + ek hisselerin kategorileri."""
    def uret():
        s = copy.deepcopy(_taban_sektorler())
        for ek in etkin_genom().get("ek_hisseler") or []:
            kat = (s.get("kategoriler") or {}).get(ek.get("kategori"))
            if kat is not None and ek["kod"] not in kat.setdefault("hisseler", []):
                kat["hisseler"].append(ek["kod"])
        return s
    return _onbellekli("sektorler", uret)


def kategori(kod: str | None) -> str | None:
    """Hissenin sektor kategorisi (or. 'finans'); tanimsizsa None."""
    for ad, k in (sektorler().get("kategoriler") or {}).items():
        if kod in (k.get("hisseler") or []):
            return ad
    return None


def tum_piyasa_serileri() -> dict:
    """Cekirdek 8 piyasa serisi + kategori degiskenlerinin kullandigi sektor serileri."""
    return {**hisseler()["piyasa_serileri"], **(sektorler().get("sektor_serileri") or {})}
