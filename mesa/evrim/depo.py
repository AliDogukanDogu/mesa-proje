"""Evrim kayitlari: <veri>/evrim/ altinda (veri dalinda saklanir)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import yaml


def kok() -> Path:
    yol = Path(os.getenv("MESA_DB", "data/mesa.db")).parent / "evrim"
    yol.mkdir(parents=True, exist_ok=True)
    return yol


def oku(ad: str, varsayilan=None):
    yol = kok() / ad
    if not yol.exists():
        return varsayilan
    metin = yol.read_text(encoding="utf-8")
    return (yaml.safe_load(metin) if ad.endswith((".yaml", ".yml")) else json.loads(metin)) \
        if metin.strip() else varsayilan


def yaz(ad: str, nesne) -> Path:
    yol = kok() / ad
    yol.parent.mkdir(parents=True, exist_ok=True)
    if ad.endswith((".yaml", ".yml")):
        yol.write_text(yaml.safe_dump(nesne, allow_unicode=True, sort_keys=False), encoding="utf-8")
    else:
        yol.write_text(json.dumps(nesne, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return yol


def populasyon() -> dict[str, dict]:
    """id -> kayit {genom, durum, agirliklar, isaretler, metrikler, ...}"""
    return oku("populasyon.json", {}) or {}


def populasyon_yaz(p: dict) -> None:
    yaz("populasyon.json", p)


def gecmis_ekle(olay: dict) -> None:
    g = oku("gecmis.json", []) or []
    g.append(olay)
    yaz("gecmis.json", g[-500:])
