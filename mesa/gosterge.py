"""BIST 100 sayfasinin gosterge kutuphanesi. SORUMLU: C (degiskenler), A (motor).

`hesapla` bir hissenin gunluk OHLCV tablosundan butun fiyat tabanli degiskenleri uretir. Kural:
t gunundeki deger yalniz t ve onceki gunleri kullanir (tests/test_bist100.py bunu sinar).
Temel gostergeler (RSI, MACD, ADX ...) mesa/teknik.py'den gelir; burada tekrar yazilmaz.

KAYIT: her degiskenin okunur adi, grubu, ilan edilen yonu ve aciklamasi. yon: +1 yuksek deger iyi,
-1 dusuk deger iyi, 0 yalniz bilgi (puana girmez). Yonler test sonucuna bakilmadan yazildi.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from mesa import teknik

GUN = 252


@dataclass(frozen=True)
class Degisken:
    ad: str
    grup: str
    yon: int
    bicim: str          # yuzde | puan | sayi | oran | tl | isaret | adet
    aciklama: str
    kaynak: str = "fiyat"   # fiyat | gunici | bilanco | yahoo | sahiplik | haber


GRUPLAR = {
    "trend": "Trend", "momentum": "Momentum", "hacim": "Hacim ve para akışı", "risk": "Risk",
    "sahiplik": "Sahiplik",
    "deger": "Değer", "kalite": "Kalite", "buyume": "Büyüme", "analist": "Analist", "haber": "Haber",
}

D = Degisken
KAYIT: dict[str, Degisken] = {
    # ------------------------------------------------------------------ trend
    "sma20_fark": D("20 günlük ortalamaya uzaklık", "trend", 1, "yuzde", "Fiyat / SMA20 − 1"),
    "sma50_fark": D("50 günlük ortalamaya uzaklık", "trend", 1, "yuzde", "Fiyat / SMA50 − 1"),
    "sma100_fark": D("100 günlük ortalamaya uzaklık", "trend", 1, "yuzde", "Fiyat / SMA100 − 1"),
    "sma200_fark": D("200 günlük ortalamaya uzaklık", "trend", 1, "yuzde", "Fiyat / SMA200 − 1"),
    "sma50_200": D("Altın kesişim (SMA50 / SMA200)", "trend", 1, "yuzde", "Pozitifse 50 günlük ortalama 200 günlüğün üstünde"),
    "ema12_26": D("EMA12 / EMA26", "trend", 1, "yuzde", "Kısa vadeli ortalamanın uzun vadeliye farkı"),
    "adx": D("ADX (14)", "trend", 0, "sayi", "Trendin gücü; 25 üstü güçlü. Yönü göstermez"),
    "adx_yon": D("Yönlü trend gücü", "trend", 1, "sayi", "ADX × (+DI − −DI) / 100: güçlü yükseliş trendi pozitif"),
    "supertrend": D("Supertrend (10, 3)", "trend", 1, "isaret", "+1 yükseliş, −1 düşüş"),
    "psar": D("Parabolik SAR", "trend", 1, "isaret", "+1 fiyat SAR'ın üstünde, −1 altında"),
    "ichimoku": D("Ichimoku bulutu", "trend", 1, "isaret", "+1 bulutun üstünde, 0 içinde, −1 altında"),
    "aroon": D("Aroon osilatörü (25)", "trend", 1, "sayi", "Son zirvenin son dibe göre tazeliği (−100..100)"),
    "vortex": D("Vortex farkı (14)", "trend", 1, "oran", "VI+ − VI−"),
    "egim60": D("60 günlük trend eğimi", "trend", 1, "yuzde", "Logaritmik fiyat doğrusunun yıllık eğimi"),
    "r2_60": D("Trend düzgünlüğü (R²)", "trend", 0, "oran", "1'e yakınsa fiyat düz bir trend izliyor"),
    "zirve_uzaklik": D("52 hafta zirvesine uzaklık", "trend", 1, "yuzde", "0'a yakınsa zirvede"),
    "dip_uzaklik": D("52 hafta dibinden yükseliş", "trend", 0, "yuzde", "Fiyat / 52 hafta dibi − 1"),
    "donchian": D("Donchian konumu (20)", "trend", 1, "oran", "20 günlük bant içindeki yer (0 dip, 1 zirve)"),
    # ------------------------------------------------------------------ momentum
    "getiri_1g": D("1 günlük getiri", "momentum", 0, "yuzde", "Son gün değişimi"),
    "getiri_5g": D("1 haftalık getiri", "momentum", 0, "yuzde", "Son 5 işlem günü"),
    "getiri_1a": D("1 aylık getiri", "momentum", 0, "yuzde", "Son 21 işlem günü"),
    "getiri_3a": D("3 aylık getiri", "momentum", 1, "yuzde", "Son 63 işlem günü"),
    "getiri_6a": D("6 aylık getiri", "momentum", 1, "yuzde", "Son 126 işlem günü"),
    "getiri_1y": D("1 yıllık getiri", "momentum", 0, "yuzde", "Son 252 işlem günü"),
    "momentum_12_1": D("Momentum (12 ay, son ay hariç)", "momentum", 1, "yuzde", "Akademik momentum ölçüsü"),
    "goreli_1a": D("Endekse göre 1 ay", "momentum", 1, "yuzde", "Hisse getirisi − BIST 100 getirisi"),
    "goreli_3a": D("Endekse göre 3 ay", "momentum", 1, "yuzde", "Hisse getirisi − BIST 100 getirisi"),
    "goreli_1y": D("Endekse göre 1 yıl", "momentum", 1, "yuzde", "Hisse getirisi − BIST 100 getirisi"),
    "momentum_risk": D("Riske göre momentum", "momentum", 1, "oran", "12-1 momentum / yıllık oynaklık"),
    "ivme": D("Momentum ivmesi", "momentum", 1, "yuzde", "Son 3 ay getirisi − önceki 3 ay getirisi"),
    "rsi14": D("RSI (14)", "momentum", 0, "sayi", "70 üstü aşırı alım, 30 altı aşırı satım"),
    "rsi2": D("RSI (2)", "momentum", 0, "sayi", "Çok kısa vadeli aşırılık"),
    "stoch_k": D("Stokastik %K", "momentum", 0, "sayi", "80 üstü aşırı alım, 20 altı aşırı satım"),
    "stoch_rsi": D("Stokastik RSI", "momentum", 0, "oran", "RSI'nin son 14 gün bandındaki yeri"),
    "williams": D("Williams %R", "momentum", 0, "sayi", "−20 üstü aşırı alım, −80 altı aşırı satım"),
    "cci20": D("CCI (20)", "momentum", 0, "sayi", "±100 dışı olağan dışı sapma"),
    "macd_hist": D("MACD histogramı", "momentum", 1, "yuzde", "Histogram / fiyat"),
    "ppo": D("PPO", "momentum", 1, "yuzde", "Yüzde cinsinden MACD"),
    "trix": D("TRIX (15)", "momentum", 1, "yuzde", "Üç kez yumuşatılmış ortalamanın günlük değişimi"),
    "tsi": D("TSI (25, 13)", "momentum", 1, "sayi", "Gerçek güç endeksi (−100..100)"),
    "nihai_osilator": D("Nihai osilatör", "momentum", 0, "sayi", "7, 14 ve 28 günün birleşik alım baskısı"),
    "muhtesem_osilator": D("Muhteşem osilatör", "momentum", 1, "yuzde", "(SMA5 − SMA34) / fiyat, orta fiyattan"),
    # ------------------------------------------------------------------ hacim
    "hacim_tl": D("Ortalama işlem hacmi (TL)", "hacim", 0, "tl", "Son 20 gün, fiyat × adet"),
    "hacim_orani": D("Hacim oranı", "hacim", 0, "oran", "Bugünkü hacim / 20 günlük ortalama"),
    "hacim_z": D("Hacim sıçraması (z)", "hacim", 0, "sayi", "Hacmin 60 günlük ortalamadan sapması"),
    "hacim_trend": D("Hacim trendi", "hacim", 1, "yuzde", "20 günlük / 60 günlük ortalama hacim − 1"),
    "obv_egim": D("OBV eğilimi", "hacim", 1, "oran", "20 günde biriken yönlü hacim / toplam hacim"),
    "cmf20": D("Chaikin para akışı (20)", "hacim", 1, "oran", "Pozitifse gün içi kapanışlar üst yarıda"),
    "mfi14": D("Para akışı endeksi (14)", "hacim", 1, "sayi", "Hacim ağırlıklı RSI; 50 üstü para girişi"),
    "kuvvet": D("Kuvvet endeksi (13)", "hacim", 1, "oran", "Değişim × hacim, ortalama hacme bölünmüş"),
    "yukselen_hacim": D("Yükselen gün hacim payı", "hacim", 1, "yuzde", "50 günlük hacmin artış günlerindeki payı"),
    "vwap_fark": D("20 günlük VWAP'a uzaklık", "hacim", 1, "yuzde", "Fiyat / hacim ağırlıklı ortalama fiyat − 1"),
    "kolay_hareket": D("Hareket kolaylığı (14)", "hacim", 1, "oran", "Az hacimle yükseliş pozitif"),
    "likitlik": D("Fiyat etkisi (Amihud)", "hacim", -1, "oran", "100 milyon TL'lik işlem başına ortalama % hareket; düşük = likit"),
    "para_gun": D("Net para akışı (bugün)", "hacim", 1, "yuzde", "5 dakikalık mumlarda artışla geçen TL hacim − düşüşle geçen, toplam hacme oranı", "gunici"),
    "para_5g": D("Net para akışı (5 gün)", "hacim", 1, "yuzde", "Aynı ölçü, son 5 seans", "gunici"),
    "para_gun_tl": D("Net para akışı (bugün, TL)", "hacim", 0, "tl", "Tahmindir; emir defterinden gelmez", "gunici"),
    "gunici_vwap": D("Bugünkü VWAP'a uzaklık", "hacim", 0, "yuzde", "Pozitifse gün içi alıcılar ortalamada kârda", "gunici"),
    "devir": D("Pay devir hızı (20 gün)", "hacim", 0, "yuzde", "Günlük işlem adedi / halka açık pay", "yahoo"),
    # ------------------------------------------------------------------ sahiplik (kimde, kim aliyor)
    "yabanci_oran": D("Yabancı payı", "sahiplik", 0, "yuzde", "Halka açık kısımda yabancı yatırımcı payı", "sahiplik"),
    "yabanci_1h": D("Yabancı payı değişimi (1 hafta)", "sahiplik", 1, "puan", "Yüzde puan; pozitifse yabancı alıyor", "sahiplik"),
    "yabanci_1a": D("Yabancı payı değişimi (1 ay)", "sahiplik", 1, "puan", "Yüzde puan; pozitifse yabancı alıyor", "sahiplik"),
    "halka_acik": D("Halka açıklık", "sahiplik", 0, "yuzde", "Borsada dolaşabilen pay oranı", "sahiplik"),
    "ana_ortak": D("En büyük ortağın payı", "sahiplik", 0, "yuzde", "Şirketin bildirdiği ortaklık yapısı", "sahiplik"),
    "kurumsal_pay": D("Kurumsal sahiplik", "sahiplik", 0, "yuzde", "Yahoo'nun izlediği fon ve kurumlar", "yahoo"),
    "kap_geri_alim": D("Pay geri alımı bildirimi (30 gün)", "sahiplik", 1, "adet", "Şirketin kendi payını aldığını bildiren KAP açıklamaları", "sahiplik"),
    "kap_islem": D("İçeriden işlem bildirimi (30 gün)", "sahiplik", 0, "adet", "Ortak ve yöneticilerin KAP'a bildirdiği alım/satımlar", "sahiplik"),
    # ------------------------------------------------------------------ risk
    "oynaklik20": D("Oynaklık (20 gün)", "risk", -1, "yuzde", "Yıllıklandırılmış"),
    "oynaklik60": D("Oynaklık (60 gün)", "risk", -1, "yuzde", "Yıllıklandırılmış"),
    "oynaklik1y": D("Oynaklık (1 yıl)", "risk", -1, "yuzde", "Yıllıklandırılmış"),
    "parkinson": D("Gün içi oynaklık (Parkinson)", "risk", -1, "yuzde", "En yüksek ve en düşükten, 20 gün"),
    "atr_oran": D("ATR / fiyat", "risk", -1, "yuzde", "Tipik günlük hareket"),
    "asagi_oynaklik": D("Aşağı yönlü oynaklık", "risk", -1, "yuzde", "Yalnız düşüş günleri, 1 yıl"),
    "beta": D("Beta (BIST 100)", "risk", -1, "oran", "1 üstü endeksten sert hareket eder"),
    "korelasyon": D("Endeksle korelasyon", "risk", 0, "oran", "1 yıl"),
    "ozgun_oynaklik": D("Şirkete özgü oynaklık", "risk", -1, "yuzde", "Endeksle açıklanmayan kısım, 1 yıl"),
    "dusus_1y": D("En büyük düşüş (1 yıl)", "risk", 1, "yuzde", "Zirveden en derin geri çekilme"),
    "dusus_simdi": D("Zirveden şu anki düşüş", "risk", 0, "yuzde", "Son 1 yılın zirvesine göre"),
    "var95": D("Günlük VaR (%95)", "risk", 1, "yuzde", "20 günde bir bundan kötü gün beklenir"),
    "cvar95": D("Günlük CVaR (%95)", "risk", 1, "yuzde", "En kötü %5 günün ortalaması"),
    "sharpe": D("Sharpe (1 yıl)", "risk", 1, "oran", "Getiri / oynaklık; faiz düşülmemiştir"),
    "sortino": D("Sortino (1 yıl)", "risk", 1, "oran", "Getiri / aşağı yönlü oynaklık"),
    "carpiklik": D("Çarpıklık", "risk", 0, "oran", "Pozitifse ani yükseliş, negatifse ani düşüş kuyruğu"),
    "basiklik": D("Basıklık", "risk", 0, "oran", "Yüksekse uç günler sık"),
    "bollinger_yer": D("Bollinger konumu", "risk", 0, "oran", "0 alt bant, 1 üst bant"),
    "bollinger_gen": D("Bollinger genişliği", "risk", 0, "yuzde", "Darsa sıkışma"),
    "sikisma": D("Sıkışma derecesi", "risk", 0, "yuzde", "Bant genişliğinin 1 yıldaki yüzdeliği; düşük = sıkışık"),
    "usd_beta": D("Dolar duyarlılığı", "risk", 0, "oran", "USD/TRY %1 artınca beklenen hareket (%)"),
    "brent_beta": D("Petrol duyarlılığı", "risk", 0, "oran", "Brent %1 artınca beklenen hareket (%)"),
    "altin_beta": D("Altın duyarlılığı", "risk", 0, "oran", "Ons altın %1 artınca beklenen hareket (%)"),
    # ------------------------------------------------------------------ deger (bilanco: Is Yatirim)
    "fk": D("F/K", "deger", 0, "oran", "Piyasa değeri / son 12 ay net kâr", "bilanco"),
    "kar_getirisi": D("Kâr getirisi (F/K'nin tersi)", "deger", 1, "yuzde", "Son 12 ay net kâr / piyasa değeri", "bilanco"),
    "pd_dd": D("PD/DD", "deger", 0, "oran", "Piyasa değeri / özkaynak", "bilanco"),
    "defter_getirisi": D("Defter / piyasa", "deger", 1, "oran", "Özkaynak / piyasa değeri", "bilanco"),
    "satis_getirisi": D("Satış / piyasa değeri", "deger", 1, "oran", "Bankalarda faiz geliri kullanılır", "bilanco"),
    "faaliyet_getirisi": D("Faaliyet kârı / piyasa değeri", "deger", 1, "yuzde", "Bankalarda net faiz geliri", "bilanco"),
    "fd_favok": D("FD/FAVÖK", "deger", -1, "oran", "Yalnız mali tablosu TL olan şirketler", "yahoo"),
    "temettu": D("Temettü verimi", "deger", 1, "yuzde", "Son 12 ay", "yahoo"),
    "sektor_fk": D("Sektöre göre F/K", "deger", 0, "yuzde", "Sektör ortancasına göre; negatif = ucuz", "bilanco"),
    "piyasa_degeri": D("Piyasa değeri", "deger", 0, "tl", "Fiyat × ödenmiş sermaye", "bilanco"),
    # ------------------------------------------------------------------ kalite
    "roe": D("Özkaynak kârlılığı (ROE)", "kalite", 1, "yuzde", "Son 12 ay net kâr / özkaynak", "bilanco"),
    "roa": D("Aktif kârlılığı (ROA)", "kalite", 1, "yuzde", "Son 12 ay net kâr / toplam varlık", "bilanco"),
    "net_marj": D("Net kâr marjı", "kalite", 1, "yuzde", "Net kâr / satış", "bilanco"),
    "faaliyet_marj": D("Faaliyet kâr marjı", "kalite", 1, "yuzde", "Faaliyet kârı / satış", "bilanco"),
    "varlik_devir": D("Varlık devir hızı", "kalite", 1, "oran", "Satış / toplam varlık", "bilanco"),
    "kaldirac": D("Varlık / özkaynak", "kalite", -1, "oran", "Yüksekse borçluluk yüksek", "bilanco"),
    "brut_marj": D("Brüt kâr marjı", "kalite", 1, "yuzde", "Brüt kâr / satış", "yahoo"),
    "cari_oran": D("Cari oran", "kalite", 1, "oran", "Dönen varlık / kısa vadeli borç", "yahoo"),
    "borc_ozkaynak": D("Borç / özkaynak", "kalite", -1, "yuzde", "Finansal borç", "yahoo"),
    # ------------------------------------------------------------------ buyume
    "kar_buyume": D("Kâr büyümesi (yıllık)", "buyume", 1, "yuzde", "Son 12 ay, önceki 12 aya göre", "bilanco"),
    "satis_buyume": D("Satış büyümesi (yıllık)", "buyume", 1, "yuzde", "Son 12 ay, önceki 12 aya göre", "bilanco"),
    "faaliyet_buyume": D("Faaliyet kârı büyümesi", "buyume", 1, "yuzde", "Son 12 ay, önceki 12 aya göre", "bilanco"),
    "ozkaynak_buyume": D("Özkaynak büyümesi", "buyume", 1, "yuzde", "Son 1 yıl", "bilanco"),
    "marj_degisim": D("Net marj değişimi", "buyume", 1, "yuzde", "Net marj − bir yıl önceki net marj", "bilanco"),
    # ------------------------------------------------------------------ analist
    "hedef_potansiyel": D("Hedef fiyat potansiyeli", "analist", 1, "yuzde", "Ortalama analist hedefi / fiyat − 1", "yahoo"),
    "tavsiye": D("Analist görüşü", "analist", -1, "oran", "1 güçlü al, 5 sat", "yahoo"),
    "analist_sayisi": D("Analist sayısı", "analist", 0, "adet", "Hedef fiyat veren kurum", "yahoo"),
    # ------------------------------------------------------------------ haber
    "haber_skoru": D("Haber tonu (7 gün)", "haber", 1, "oran", "−1 çok olumsuz, +1 çok olumlu", "haber"),
    "haber_sayisi": D("Haber sayısı (7 gün)", "haber", 0, "adet", "Google News başlıkları", "haber"),
    "haber_degisim": D("Haber tonu değişimi", "haber", 1, "oran", "Son 3 gün − önceki 4 gün", "haber"),
}
del D

FIYAT_DEGISKENLERI = [k for k, d in KAYIT.items() if d.kaynak == "fiyat"]
PUANLANAN = [k for k, d in KAYIT.items() if d.yon != 0]


# ---------------------------------------------------------------- yardimcilar

def _bol(a, b):
    return a / b.replace(0.0, np.nan) if isinstance(b, pd.Series) else a / (b or np.nan)


def _ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def _sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def _beta(g: pd.Series, x: pd.Series, n: int = GUN, en_az: int = 120) -> pd.Series:
    """Yalniz ikisinin de dolu oldugu gunlerden kayan beta."""
    x = x.where(g.notna())
    g = g.where(x.notna())
    return g.rolling(n, min_periods=en_az).cov(x) / x.rolling(n, min_periods=en_az).var().replace(0.0, np.nan)


def _dogru(y: pd.Series, n: int) -> tuple[pd.Series, pd.Series]:
    """Son n gunun en kucuk kareler dogrusu: (gunluk egim, R2)."""
    egim = pd.Series(np.nan, index=y.index)
    r2 = egim.copy()
    if len(y) < n:
        return egim, r2
    p = np.lib.stride_tricks.sliding_window_view(y.to_numpy(float), n)
    x = np.arange(n) - (n - 1) / 2.0
    ort = p.mean(axis=1, keepdims=True)
    b = (p - ort) @ x / (x @ x)
    toplam = ((p - ort) ** 2).sum(axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = np.where(toplam > 0, b**2 * (x @ x) / toplam, np.nan)
    egim.iloc[n - 1:], r2.iloc[n - 1:] = b, r
    return egim, r2


def supertrend(df: pd.DataFrame, n: int = 10, k: float = 3.0) -> pd.DataFrame:
    """Supertrend cizgisi ve yonu (+1/-1)."""
    a = teknik.atr(df, n).to_numpy(float)
    orta = ((df["yuksek"] + df["dusuk"]) / 2).to_numpy(float)
    c = df["kapanis"].to_numpy(float)
    ust, alt = orta + k * a, orta - k * a
    cizgi, yon = np.full(len(c), np.nan), np.full(len(c), np.nan)
    u = d = np.nan
    y = 1
    for i in range(len(c)):
        if not np.isfinite(a[i]):
            continue
        onceki = c[i - 1] if i else c[i]
        u = ust[i] if not np.isfinite(u) or ust[i] < u or onceki > u else u
        d = alt[i] if not np.isfinite(d) or alt[i] > d or onceki < d else d
        if y == 1 and c[i] < d:
            y, u = -1, ust[i]
        elif y == -1 and c[i] > u:
            y, d = 1, alt[i]
        cizgi[i], yon[i] = (d if y == 1 else u), y
    return pd.DataFrame({"cizgi": cizgi, "yon": yon}, index=df.index)


def psar(df: pd.DataFrame, adim: float = 0.02, en_cok: float = 0.2) -> pd.Series:
    """Wilder Parabolik SAR seviyesi."""
    h, lo = df["yuksek"].to_numpy(float), df["dusuk"].to_numpy(float)
    n = len(h)
    s = np.full(n, np.nan)
    if n < 2:
        return pd.Series(s, index=df.index)
    yukari = True
    sar, uc, af = lo[0], h[0], adim
    for i in range(1, n):
        sar = sar + af * (uc - sar)
        if yukari:
            sar = min(sar, lo[i - 1], lo[max(i - 2, 0)])
            if lo[i] < sar:
                yukari, sar, uc, af = False, uc, lo[i], adim
            elif h[i] > uc:
                uc, af = h[i], min(af + adim, en_cok)
        else:
            sar = max(sar, h[i - 1], h[max(i - 2, 0)])
            if h[i] > sar:
                yukari, sar, uc, af = True, uc, h[i], adim
            elif lo[i] < uc:
                uc, af = lo[i], min(af + adim, en_cok)
        s[i] = sar
    return pd.Series(s, index=df.index)


def ichimoku(df: pd.DataFrame) -> pd.DataFrame:
    """Tenkan, kijun ve o gun gecerli bulut (26 gun once hesaplanmis; ileriye bakis yok)."""
    def orta(n):
        return (df["yuksek"].rolling(n, min_periods=n).max() + df["dusuk"].rolling(n, min_periods=n).min()) / 2
    tenkan, kijun = orta(9), orta(26)
    return pd.DataFrame({"tenkan": tenkan, "kijun": kijun, "bulut_a": ((tenkan + kijun) / 2).shift(26),
                         "bulut_b": orta(52).shift(26)})


def _aroon(df: pd.DataFrame, n: int = 25) -> pd.Series:
    s = pd.Series(np.nan, index=df.index)
    if len(df) <= n:
        return s
    pencere = np.lib.stride_tricks.sliding_window_view
    # Ters cevrilen pencerede argmax, en son gorulen zirveyi verir.
    h = pencere(df["yuksek"].to_numpy(float), n + 1)[:, ::-1].argmax(axis=1)
    lo = pencere(df["dusuk"].to_numpy(float), n + 1)[:, ::-1].argmin(axis=1)
    s.iloc[n:] = 100.0 * (lo - h) / n
    return s


def _en_buyuk_dusus(c: pd.Series, n: int = GUN) -> pd.Series:
    """Son n gunluk pencerenin KENDI icindeki en buyuk dusus."""
    s = pd.Series(np.nan, index=c.index)
    if len(c) < n:
        return s
    p = np.lib.stride_tricks.sliding_window_view(c.to_numpy(float), n)
    s.iloc[n - 1:] = (p / np.maximum.accumulate(p, axis=1) - 1.0).min(axis=1)
    return s


# ---------------------------------------------------------------- ana hesap

def hesapla(df: pd.DataFrame, piyasa: dict[str, pd.Series] | None = None) -> pd.DataFrame:
    """Butun fiyat tabanli degiskenler (index = tarih). piyasa: XU100, USDTRY, BRENT, ALTIN kapanislari."""
    df = df[["acilis", "yuksek", "dusuk", "kapanis", "hacim"]].astype(float)
    c, h, lo, v = df["kapanis"], df["yuksek"], df["dusuk"], df["hacim"].fillna(0.0)
    idx, g = df.index, c.pct_change(fill_method=None)
    f: dict[str, pd.Series] = {}

    def piy(ad):
        s = (piyasa or {}).get(ad)
        if s is None or not len(s):
            return pd.Series(np.nan, index=idx)
        s = s[~s.index.duplicated(keep="last")].sort_index().dropna()
        return s.reindex(s.index.union(idx)).ffill(limit=5).reindex(idx)

    # trend
    for n in (20, 50, 100, 200):
        f[f"sma{n}_fark"] = c / _sma(c, n) - 1
    f["sma50_200"] = teknik.sma_kesisim(c)
    f["ema12_26"] = _ema(c, 12) / _ema(c, 26) - 1
    dmi = teknik.adx(df)
    f["adx"] = dmi["adx"]
    f["adx_yon"] = dmi["adx"] * (dmi["arti_di"] - dmi["eksi_di"]) / 100
    f["supertrend"] = supertrend(df)["yon"]
    sar = psar(df)
    f["psar"] = np.sign(c - sar)
    ich = ichimoku(df)
    ust, alt = ich[["bulut_a", "bulut_b"]].max(axis=1, skipna=False), ich[["bulut_a", "bulut_b"]].min(axis=1, skipna=False)
    f["ichimoku"] = ((c > ust).astype(float) - (c < alt).astype(float)).where(ust.notna())
    f["aroon"] = _aroon(df)
    oc = c.shift(1)
    tr = pd.concat([h - lo, (h - oc).abs(), (lo - oc).abs()], axis=1).max(axis=1)
    trt = tr.rolling(14, min_periods=14).sum()
    f["vortex"] = _bol((h - lo.shift(1)).abs().rolling(14, min_periods=14).sum()
                       - (lo - h.shift(1)).abs().rolling(14, min_periods=14).sum(), trt)
    egim, r2 = _dogru(np.log(c.where(c > 0)), 60)
    f["egim60"], f["r2_60"] = np.expm1((egim * GUN).clip(-5, 5)), r2
    f["zirve_uzaklik"] = c / h.rolling(GUN, min_periods=120).max() - 1
    f["dip_uzaklik"] = c / lo.rolling(GUN, min_periods=120).min() - 1
    ku, ka = h.rolling(20, min_periods=20).max(), lo.rolling(20, min_periods=20).min()
    f["donchian"] = _bol(c - ka, ku - ka)

    # momentum
    for ad, n in (("1g", 1), ("5g", 5), ("1a", 21), ("3a", 63), ("6a", 126), ("1y", GUN)):
        f[f"getiri_{ad}"] = c / c.shift(n) - 1
    x = piy("XU100")
    for ad, n in (("1a", 21), ("3a", 63), ("1y", GUN)):
        f[f"goreli_{ad}"] = f[f"getiri_{ad}"] - (x / x.shift(n) - 1)
    f["momentum_12_1"] = c.shift(21) / c.shift(GUN) - 1
    yillik = g.rolling(GUN, min_periods=120).std() * math.sqrt(GUN)
    f["momentum_risk"] = _bol(f["momentum_12_1"], yillik)
    f["ivme"] = f["getiri_3a"] - f["getiri_3a"].shift(63)
    f["rsi14"], f["rsi2"] = teknik.rsi(c), teknik.rsi(c, 2)
    f["stoch_k"] = teknik.stokastik(df)["k"]
    r = f["rsi14"]
    rmin, rmax = r.rolling(14, min_periods=14).min(), r.rolling(14, min_periods=14).max()
    f["stoch_rsi"] = _bol(r - rmin, rmax - rmin)
    f["williams"] = f["stoch_k"] - 100
    tp = (h + lo + c) / 3
    ort = _sma(tp, 20)
    if len(tp) >= 20:
        p = np.lib.stride_tricks.sliding_window_view(tp.to_numpy(float), 20)
        sapma = pd.Series(np.nan, index=idx)
        sapma.iloc[19:] = np.abs(p - p.mean(axis=1, keepdims=True)).mean(axis=1)
        f["cci20"] = _bol(tp - ort, 0.015 * sapma)
    else:
        f["cci20"] = pd.Series(np.nan, index=idx)
    f["macd_hist"] = teknik.macd(c)["histogram_oran"]
    f["ppo"] = _ema(c, 12) / _ema(c, 26) - 1
    f["trix"] = _ema(_ema(_ema(c, 15), 15), 15).pct_change(fill_method=None)
    fark = c.diff()
    f["tsi"] = 100 * _bol(_ema(_ema(fark, 25), 13), _ema(_ema(fark.abs(), 25), 13))
    ap = c - pd.concat([lo, oc], axis=1).min(axis=1)

    def alim(n):
        return _bol(ap.rolling(n, min_periods=n).sum(), tr.rolling(n, min_periods=n).sum())
    f["nihai_osilator"] = 100 * (4 * alim(7) + 2 * alim(14) + alim(28)) / 7
    orta = (h + lo) / 2
    f["muhtesem_osilator"] = (_sma(orta, 5) - _sma(orta, 34)) / c

    # hacim
    v20 = _sma(v, 20)
    f["hacim_tl"] = _sma(c * v, 20)
    f["hacim_orani"] = _bol(v, v20)
    f["hacim_z"] = _bol(v - _sma(v, 60), v.rolling(60, min_periods=60).std())
    f["hacim_trend"] = _bol(v20, _sma(v, 60)) - 1
    yonlu = np.sign(fark).fillna(0.0) * v
    f["obv_egim"] = _bol(yonlu.rolling(20, min_periods=20).sum(), v.rolling(20, min_periods=20).sum())
    carpan = _bol((c - lo) - (h - c), h - lo).fillna(0.0)
    f["cmf20"] = _bol((carpan * v).rolling(20, min_periods=20).sum(), v.rolling(20, min_periods=20).sum())
    akis = tp * v
    arti = akis.where(tp.diff() > 0, 0.0).rolling(14, min_periods=14).sum()
    eksi = akis.where(tp.diff() < 0, 0.0).rolling(14, min_periods=14).sum()
    f["mfi14"] = 100 * _bol(arti, arti + eksi)
    f["kuvvet"] = 100 * _ema(_bol(g * v, v20).dropna(), 13).reindex(idx)
    f["yukselen_hacim"] = _bol(v.where(fark > 0, 0.0).rolling(50, min_periods=50).sum(),
                               v.rolling(50, min_periods=50).sum())
    f["vwap_fark"] = c / _bol(akis.rolling(20, min_periods=20).sum(), v.rolling(20, min_periods=20).sum()) - 1
    f["kolay_hareket"] = 100 * _sma(_bol(orta.pct_change(fill_method=None) * _bol(h - lo, c), _bol(v, v20)), 14)
    f["likitlik"] = 100 * _sma(_bol(g.abs(), c * v / 1e8), 60)

    # risk
    kok = math.sqrt(GUN)
    f["oynaklik20"] = g.rolling(20, min_periods=20).std() * kok
    f["oynaklik60"] = g.rolling(60, min_periods=40).std() * kok
    f["oynaklik1y"] = yillik
    f["parkinson"] = np.sqrt((np.log(_bol(h, lo)) ** 2).rolling(20, min_periods=20).mean() / (4 * math.log(2))) * kok
    f["atr_oran"] = teknik.atr(df) / c
    f["asagi_oynaklik"] = np.sqrt((g.clip(upper=0) ** 2).rolling(GUN, min_periods=120).mean()) * kok
    xg = x.pct_change(fill_method=None)
    f["beta"] = _beta(g, xg)
    f["korelasyon"] = g.rolling(GUN, min_periods=120).corr(xg)
    f["ozgun_oynaklik"] = yillik * np.sqrt((1 - f["korelasyon"] ** 2).clip(lower=0))
    f["dusus_1y"] = _en_buyuk_dusus(c)
    f["dusus_simdi"] = c / c.rolling(GUN, min_periods=60).max() - 1
    f["var95"] = g.rolling(GUN, min_periods=120).quantile(0.05)
    if len(g) >= GUN:
        p = np.sort(np.lib.stride_tricks.sliding_window_view(g.fillna(0.0).to_numpy(float), GUN), axis=1)
        cv = pd.Series(np.nan, index=idx)
        cv.iloc[GUN - 1:] = p[:, : int(GUN * 0.05)].mean(axis=1)
        f["cvar95"] = cv
    else:
        f["cvar95"] = pd.Series(np.nan, index=idx)
    ort_yil = g.rolling(GUN, min_periods=120).mean() * GUN
    f["sharpe"], f["sortino"] = _bol(ort_yil, yillik), _bol(ort_yil, f["asagi_oynaklik"])
    f["carpiklik"] = g.rolling(GUN, min_periods=120).skew()
    f["basiklik"] = g.rolling(GUN, min_periods=120).kurt()
    f["bollinger_yer"] = teknik.bollinger(c)
    f["bollinger_gen"] = 4 * c.rolling(20, min_periods=20).std() / _sma(c, 20)
    f["sikisma"] = f["bollinger_gen"].rolling(GUN, min_periods=120).rank(pct=True)
    for ad, seri in (("usd_beta", "USDTRY"), ("brent_beta", "BRENT"), ("altin_beta", "ALTIN")):
        f[ad] = _beta(g, piy(seri).pct_change(fill_method=None))
    return pd.DataFrame(f, index=idx)[FIYAT_DEGISKENLERI].replace([np.inf, -np.inf], np.nan)


# ---------------------------------------------------------------- olaylar ve seviyeler

def olaylar(df: pd.DataFrame, f: pd.DataFrame) -> list[str]:
    """Son gunde gerceklesen teknik olaylar (tarayici ve hisse sayfasi icin)."""
    if len(df) < 60:
        return []
    c, a, h, lo = df["kapanis"], df["acilis"], df["yuksek"], df["dusuk"]
    s, o = f.iloc[-1], f.iloc[-2]
    bulunan = []

    def ekle(kosul, ad):
        if bool(kosul):
            bulunan.append(ad)

    k50, k200 = _sma(c, 50), _sma(c, 200)
    if len(c) > 205:
        yakin = np.sign(k50 - k200).iloc[-6:]
        ekle(yakin.iloc[-1] > 0 and (yakin < 0).any(), "Altın kesişim (son 5 gün)")
        ekle(yakin.iloc[-1] < 0 and (yakin > 0).any(), "Ölüm kesişimi (son 5 gün)")
    ekle(c.iloc[-1] >= h.iloc[-253:-1].max(), "52 hafta zirvesini aştı")
    ekle(c.iloc[-1] <= lo.iloc[-253:-1].min(), "52 hafta dibinin altında")
    ekle(c.iloc[-1] > h.iloc[-21:-1].max(), "20 günlük direnci kırdı")
    ekle(c.iloc[-1] < lo.iloc[-21:-1].min(), "20 günlük desteği kırdı")
    ekle(s["macd_hist"] > 0 >= o["macd_hist"], "MACD yukarı kesti")
    ekle(s["macd_hist"] < 0 <= o["macd_hist"], "MACD aşağı kesti")
    ekle(s["supertrend"] > o["supertrend"], "Supertrend yukarı döndü")
    ekle(s["supertrend"] < o["supertrend"], "Supertrend aşağı döndü")
    ekle(s["rsi14"] <= 30, "RSI aşırı satım")
    ekle(s["rsi14"] >= 70, "RSI aşırı alım")
    ekle(s["hacim_orani"] >= 2, "Hacim patlaması (2 kat)")
    ekle(s["sikisma"] <= 0.05, "Bollinger sıkışması")
    govde, aralik = abs(c.iloc[-1] - a.iloc[-1]), h.iloc[-1] - lo.iloc[-1]
    if aralik > 0:
        alt_golge = min(c.iloc[-1], a.iloc[-1]) - lo.iloc[-1]
        ust_golge = h.iloc[-1] - max(c.iloc[-1], a.iloc[-1])
        ekle(govde <= 0.1 * aralik, "Doji mumu")
        ekle(govde > 0.1 * aralik and alt_golge >= 2 * govde and ust_golge <= 0.3 * govde
             and s["getiri_5g"] < 0, "Çekiç mumu")
    ekle(c.iloc[-1] > a.iloc[-1] and c.iloc[-2] < a.iloc[-2] and c.iloc[-1] >= a.iloc[-2]
         and a.iloc[-1] <= c.iloc[-2], "Yutan boğa")
    ekle(c.iloc[-1] < a.iloc[-1] and c.iloc[-2] > a.iloc[-2] and c.iloc[-1] <= a.iloc[-2]
         and a.iloc[-1] >= c.iloc[-2], "Yutan ayı")
    return bulunan


def seviyeler(df: pd.DataFrame) -> dict[str, float]:
    """Klasik pivot seviyeleri (son tamamlanan mumdan), 20/60 gunluk destek-direnc, ATR."""
    if len(df) < 20:
        return {}
    s = df.iloc[-1]
    p = (s["yuksek"] + s["dusuk"] + s["kapanis"]) / 3
    d = {"pivot": p, "destek1": 2 * p - s["yuksek"], "direnc1": 2 * p - s["dusuk"],
         "destek2": p - (s["yuksek"] - s["dusuk"]), "direnc2": p + (s["yuksek"] - s["dusuk"]),
         "dip20": df["dusuk"].iloc[-20:].min(), "zirve20": df["yuksek"].iloc[-20:].max(),
         "dip60": df["dusuk"].iloc[-60:].min(), "zirve60": df["yuksek"].iloc[-60:].max(),
         "atr": teknik.atr(df).iloc[-1]}
    return {k: float(x) for k, x in d.items() if np.isfinite(x)}
