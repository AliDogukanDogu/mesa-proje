"""Teknik analiz gostergeleri. SORUMLU: C (degiskenler), D (arayuz ozeti).

Hepsi gunluk OHLCV'den hesaplanir; t gunundeki deger yalniz t ve onceki gunleri kullanir.
Kaynak fiyat verisi zaten ucretsiz (Yahoo Finance, veri.py); ek API gerekmez.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _wilder(seri: pd.Series, n: int) -> pd.Series:
    return seri.ewm(alpha=1.0 / n, min_periods=n, adjust=False).mean()


def rsi(kapanis: pd.Series, n: int = 14) -> pd.Series:
    fark = kapanis.diff()
    kazanc, kayip = _wilder(fark.clip(lower=0.0), n), _wilder((-fark).clip(lower=0.0), n)
    rs = kazanc / kayip.replace(0.0, np.nan)
    return (100.0 - 100.0 / (1.0 + rs)).where(kayip != 0.0, 100.0)


def macd(kapanis: pd.Series, hizli: int = 12, yavas: int = 26, sinyal: int = 9) -> pd.DataFrame:
    """MACD cizgisi, sinyal cizgisi ve histogram (fiyata bolunmus: hisseler arasi kiyaslanabilir)."""
    m = (kapanis.ewm(span=hizli, adjust=False, min_periods=hizli).mean()
         - kapanis.ewm(span=yavas, adjust=False, min_periods=yavas).mean())
    s = m.ewm(span=sinyal, adjust=False, min_periods=sinyal).mean()
    return pd.DataFrame({"macd": m, "sinyal": s, "histogram": m - s,
                         "histogram_oran": (m - s) / kapanis})


def atr(fiyat: pd.DataFrame, n: int = 14) -> pd.Series:
    onceki = fiyat["kapanis"].shift(1)
    gercek_aralik = pd.concat([fiyat["yuksek"] - fiyat["dusuk"], (fiyat["yuksek"] - onceki).abs(),
                               (fiyat["dusuk"] - onceki).abs()], axis=1).max(axis=1)
    return _wilder(gercek_aralik, n)


def stokastik(fiyat: pd.DataFrame, n: int = 14, d: int = 3) -> pd.DataFrame:
    en_dusuk = fiyat["dusuk"].rolling(n, min_periods=n).min()
    en_yuksek = fiyat["yuksek"].rolling(n, min_periods=n).max()
    k = 100.0 * (fiyat["kapanis"] - en_dusuk) / (en_yuksek - en_dusuk).replace(0.0, np.nan)
    return pd.DataFrame({"k": k, "d": k.rolling(d, min_periods=d).mean()})


def adx(fiyat: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    """Wilder ADX: trend gucu (yon degil). +DI / -DI yonu gosterir."""
    yukari = fiyat["yuksek"].diff()
    asagi = -fiyat["dusuk"].diff()
    arti_dm = yukari.where((yukari > asagi) & (yukari > 0), 0.0)
    eksi_dm = asagi.where((asagi > yukari) & (asagi > 0), 0.0)
    a = atr(fiyat, n).replace(0.0, np.nan)
    arti_di = 100.0 * _wilder(arti_dm, n) / a
    eksi_di = 100.0 * _wilder(eksi_dm, n) / a
    dx = 100.0 * (arti_di - eksi_di).abs() / (arti_di + eksi_di).replace(0.0, np.nan)
    return pd.DataFrame({"adx": _wilder(dx, n), "arti_di": arti_di, "eksi_di": eksi_di})


def sma_kesisim(kapanis: pd.Series, kisa: int = 50, uzun: int = 200) -> pd.Series:
    """SMA50 / SMA200 - 1: pozitif = 'altin kesisim' bolgesi."""
    return (kapanis.rolling(kisa, min_periods=kisa).mean()
            / kapanis.rolling(uzun, min_periods=uzun).mean() - 1.0)


def bollinger(kapanis: pd.Series, n: int = 20, k: float = 2.0) -> pd.Series:
    ort = kapanis.rolling(n, min_periods=n).mean()
    std = kapanis.rolling(n, min_periods=n).std(ddof=1)
    return (kapanis - (ort - k * std)) / (2 * k * std).replace(0.0, np.nan)


# ---------------------------------------------------------------- arayuz ozeti

def _yorum(ad: str, deger: float, ek: dict) -> str:
    if not np.isfinite(deger):
        return "veri yetersiz"
    if ad == "RSI (14)":
        return "aşırı alım" if deger >= 70 else "aşırı satım" if deger <= 30 else "nötr"
    if ad == "Stokastik %K":
        return "aşırı alım" if deger >= 80 else "aşırı satım" if deger <= 20 else "nötr"
    if ad == "MACD histogram":
        return "yükselen ivme" if deger > 0 else "düşen ivme"
    if ad == "ADX (14)":
        yon = "yukarı" if ek.get("arti_di", 0) > ek.get("eksi_di", 0) else "aşağı"
        return f"güçlü trend ({yon})" if deger >= 25 else "zayıf trend / yatay"
    if ad == "SMA50 / SMA200":
        return "altın kesişim bölgesi" if deger > 0 else "ölüm kesişimi bölgesi"
    if ad == "Bollinger konumu":
        return "üst banda yakın" if deger >= 0.8 else "alt banda yakın" if deger <= 0.2 else "bant içi"
    if ad == "ATR / fiyat":
        return "yüksek oynaklık" if deger >= 0.04 else "normal oynaklık"
    return ""


def ozet(fiyat: pd.DataFrame) -> list[dict]:
    """Son gun icin gosterge tablosu: [{gosterge, deger, yorum}]. Yatirim tavsiyesi degildir."""
    if fiyat is None or fiyat.empty or len(fiyat) < 2:
        return []
    k = fiyat["kapanis"].astype(float)
    d = adx(fiyat).iloc[-1]
    satirlar = {
        "RSI (14)": float(rsi(k).iloc[-1]),
        "Stokastik %K": float(stokastik(fiyat)["k"].iloc[-1]),
        "MACD histogram": float(macd(k)["histogram"].iloc[-1]),
        "ADX (14)": float(d["adx"]),
        "SMA50 / SMA200": float(sma_kesisim(k).iloc[-1]),
        "Bollinger konumu": float(bollinger(k).iloc[-1]),
        "ATR / fiyat": float((atr(fiyat) / k).iloc[-1]),
    }
    ek = {"arti_di": float(d["arti_di"]), "eksi_di": float(d["eksi_di"])}
    return [{"gosterge": ad, "deger": round(v, 4) if np.isfinite(v) else None,
             "yorum": _yorum(ad, v, ek)} for ad, v in satirlar.items()]
