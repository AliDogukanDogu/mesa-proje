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
    # --- Makro ---
    Anahtar("EVDS_API_KEY", "TCMB EVDS",
            "Politika faizi, TUFE ve tuketici guveni (makro degiskenler, nakit getirisi)",
            "https://evds3.tcmb.gov.tr -> Kayit Ol -> Benim Sayfam > Profilim > API Key Kopyala",
            "Ucretsiz", "makro"),
    # --- Haber analizi (yapay zeka; hepsi ucretsiz, kartsiz) ---
    Anahtar("GEMINI_API_KEY", "Google Gemini", "Haber analizi (1. sira)",
            "https://aistudio.google.com/apikey", "Ucretsiz katman", "llm"),
    Anahtar("GROQ_API_KEY", "Groq", "Haber analizi (2. sira)",
            "https://console.groq.com/keys", "Ucretsiz katman (~1.000 istek/gun)", "llm"),
    Anahtar("CLOUDFLARE_API_TOKEN", "Cloudflare Workers AI (token)", "Haber analizi (3. sira)",
            "https://dash.cloudflare.com/profile/api-tokens -> 'Workers AI' sablonu",
            "Ucretsiz (10.000 neuron/gun)", "llm"),
    Anahtar("CLOUDFLARE_ACCOUNT_ID", "Cloudflare hesap kimligi", "Workers AI icin token ile birlikte",
            "https://dash.cloudflare.com -> sag paneldeki Account ID", "Ucretsiz", "llm"),
    Anahtar("OPENROUTER_API_KEY", "OpenRouter", "Haber analizi, ':free' modeller (4. sira)",
            "https://openrouter.ai/keys", "Ucretsiz modeller (~50 istek/gun)", "llm"),
    Anahtar("ZAI_API_KEY", "Z.ai (GLM)", "Haber analizi, GLM Flash (5. sira)",
            "https://z.ai/manage-apikey/apikey-list", "Ucretsiz Flash modeller", "llm"),
    Anahtar("NVIDIA_API_KEY", "NVIDIA NIM", "Haber analizi (6. sira)",
            "https://build.nvidia.com -> Get API Key", "Gelistirici erisimi ucretsiz", "llm"),
    Anahtar("COHERE_API_KEY", "Cohere", "Haber analizi (7. sira)",
            "https://dashboard.cohere.com/api-keys (Trial key)", "Deneme anahtari ucretsiz (1.000/ay)", "llm"),
    Anahtar("HF_TOKEN", "Hugging Face", "Haber analizi (8. sira); FinTurkBERT indirmesini hizlandirir",
            "https://huggingface.co/settings/tokens (Read)", "Ucretsiz", "llm"),
    # --- Haber kaynaklari (ucretsiz plan) ---
    Anahtar("NEWSDATA_API_KEY", "NewsData.io", "Turkce haber basliklari",
            "https://newsdata.io/register", "Ucretsiz (200 kredi/gun)", "haber"),
    Anahtar("GNEWS_API_KEY", "GNews", "Haber basliklari", "https://gnews.io/register",
            "Ucretsiz (100 istek/gun, ticari olmayan)", "haber"),
    Anahtar("CURRENTS_API_KEY", "Currents", "Haber basliklari",
            "https://currentsapi.services/en/register", "Ucretsiz plan", "haber"),
    Anahtar("MARKETAUX_API_KEY", "Marketaux", "Finans haberleri",
            "https://www.marketaux.com/register", "Ucretsiz (100 istek/gun)", "haber"),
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
