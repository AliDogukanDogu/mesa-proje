"""API anahtarlari: hangi anahtar ne ise yarar, nereden ucretsiz alinir, su an tanimli mi.

Anahtarlar koda ve depoya YAZILMAZ. Okuma sirasi:
  1. Ortam degiskeni (GitHub Actions'ta "Secrets" buradan gelir)
  2. Proje kokundeki .env dosyasi (yerel calisma; .gitignore'da)
  3. Streamlit Cloud'da st.secrets
Hicbiri yoksa ilgili ozellik kapanir; sistem calismaya devam eder.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from mesa.ayarlar import KOK

ENV_YOLU = KOK / ".env"


@dataclass(frozen=True)
class Anahtar:
    ad: str            # ortam degiskeni adi
    baslik: str
    amac: str
    nereden: str       # anahtarin ucretsiz alindigi adres
    ucret: str
    grup: str          # makro | llm | haber


ANAHTARLAR: tuple[Anahtar, ...] = (
    Anahtar("EVDS_API_KEY", "TCMB EVDS",
            "Politika faizi, TUFE ve tuketici guveni (makro degiskenler, nakit getirisi)",
            "https://evds3.tcmb.gov.tr -> Kayit Ol -> Benim Sayfam > Profilim > API Key Kopyala",
            "Ucretsiz", "makro"),
    Anahtar("DEEPSEEK_API_KEY", "DeepSeek",
            "Haber basliklarinin yon/siddet analizi (1. sira)",
            "https://platform.deepseek.com/api_keys",
            "Cok ucuz, kucuk bakiye gerekir", "llm"),
    Anahtar("XAI_API_KEY", "xAI Grok",
            "Haber analizi (DeepSeek cevap vermezse 2. sira)",
            "https://console.x.ai -> API Keys",
            "Ucretli; promosyon kredisi olabilir", "llm"),
    Anahtar("GEMINI_API_KEY", "Google Gemini",
            "Haber analizi (3. sira)",
            "https://aistudio.google.com/apikey",
            "Ucretsiz katman var (dusuk hiz siniri)", "llm"),
    Anahtar("GROQ_API_KEY", "Groq",
            "Haber analizi (4. sira)",
            "https://console.groq.com/keys",
            "Ucretsiz katman var", "llm"),
    Anahtar("OPENROUTER_API_KEY", "OpenRouter",
            "Haber analizi, ':free' modeller (5. sira)",
            "https://openrouter.ai/keys",
            "Ucretsiz modeller (gunluk ~50 istek)", "llm"),
)

ADLAR = {a.ad: a for a in ANAHTARLAR}


def _env_dosyasi(yol: Path | None = None) -> dict[str, str]:
    yol = yol or ENV_YOLU
    if not yol.exists():
        return {}
    sonuc = {}
    for satir in yol.read_text(encoding="utf-8").splitlines():
        satir = satir.strip()
        if not satir or satir.startswith("#") or "=" not in satir:
            continue
        ad, deger = satir.split("=", 1)
        sonuc[ad.strip()] = deger.strip().strip('"').strip("'")
    return sonuc


def _streamlit_sirri(ad: str) -> str | None:
    try:
        import streamlit as st

        return str(st.secrets[ad]) if ad in st.secrets else None
    except Exception:   # streamlit yok, secrets.toml yok ya da Streamlit disinda calisiyor
        return None


def al(ad: str) -> str | None:
    """Anahtarin degeri; tanimli degilse None. Bos dizi tanimsiz sayilir."""
    deger = os.getenv(ad) or _env_dosyasi().get(ad) or _streamlit_sirri(ad)
    return deger.strip() if deger and deger.strip() else None


def maskele(deger: str | None) -> str:
    if not deger:
        return "—"
    return deger[:3] + "…" + deger[-2:] if len(deger) > 8 else "•••"


def durum() -> list[dict]:
    """Arayuz ve CLI icin: her anahtarin tanimli olup olmadigi (deger GOSTERILMEZ)."""
    return [{"ad": a.ad, "baslik": a.baslik, "grup": a.grup, "amac": a.amac,
             "nereden": a.nereden, "ucret": a.ucret, "tanimli": al(a.ad) is not None}
            for a in ANAHTARLAR]


def env_yaz(degerler: dict[str, str], yol: Path | None = None) -> Path:
    """.env dosyasina anahtarlari yazar/gunceller; diger satirlar korunur. Bos deger = silme."""
    yol = yol or ENV_YOLU
    mevcut_satirlar = yol.read_text(encoding="utf-8").splitlines() if yol.exists() else []
    kalan = dict(degerler)
    yeni = []
    for satir in mevcut_satirlar:
        ad = satir.split("=", 1)[0].strip() if "=" in satir and not satir.lstrip().startswith("#") else None
        if ad in kalan:
            deger = kalan.pop(ad)
            if deger:
                yeni.append(f"{ad}={deger}")
            continue
        yeni.append(satir)
    yeni += [f"{ad}={deger}" for ad, deger in kalan.items() if deger]
    yol.write_text("\n".join(yeni).strip() + "\n", encoding="utf-8")
    try:
        yol.chmod(0o600)
    except OSError:
        pass
    return yol
