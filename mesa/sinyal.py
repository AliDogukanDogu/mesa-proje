"""M6 - Sinyal motoru. SORUMLU: A (Plan gorev A-4).

Formuller Kapsam belgesi "Skorlama, risk ayari ve sinyal kurallari".
Kural sirasi: rejim -> esik -> tuzak -> uyum -> haber.

Saf fonksiyonlar (degisken_skoru ... sinyal_hesapla) disaridan veri almaz; ayni girdiyle hep ayni
sonucu verir. Bu sayede backtest de canli sinyal de ayni kurallari kullanir ve gecmis sinyaller
yeni veri eklendiginde degismez (look-ahead regresyon testi).
"""

import math
from datetime import date

import pandas as pd

from mesa.ayarlar import ayarlar
from mesa.tipler import Karar, Karne, Sinyal, Sonuc

AL_SONUCLARI = (Sonuc.GUCLU_AL, Sonuc.TEMKINLI_AL)


def _isaret(x: float) -> int:
    return 1 if x > 0 else (-1 if x < 0 else 0)


def degisken_skoru(yuzdelik: float, ic_isareti: int) -> float:
    """s = sign(IC) * (2 * yuzdelik - 1), -1..+1"""
    if yuzdelik is None or math.isnan(yuzdelik):
        return 0.0
    p = min(max(float(yuzdelik), 0.0), 1.0)
    return float(_isaret(ic_isareti)) * (2.0 * p - 1.0)


def bilesik_skor(skorlar: dict[str, float], agirliklar: dict[str, float]) -> float:
    """S = toplam(w * s); skoru olmayan degisken 0 katki verir."""
    return float(sum(w * skorlar.get(k, 0.0) for k, w in agirliklar.items()))


def risk_payi(sigma20: float, sigma_medyan252: float) -> float:
    """rho = min(1, max(0, sigma20/medyan - 1)); veri yoksa 0."""
    if not sigma_medyan252 or sigma_medyan252 <= 0 or sigma20 is None or math.isnan(sigma20) \
            or math.isnan(sigma_medyan252):
        return 0.0
    return min(1.0, max(0.0, sigma20 / sigma_medyan252 - 1.0))


def risk_ayari(skor: float, sigma20: float, sigma_medyan252: float) -> float:
    """S-sapka = S * (1 - 0,5 * rho), rho = min(1, max(0, sigma20/medyan - 1))"""
    return float(skor) * (1.0 - 0.5 * risk_payi(sigma20, sigma_medyan252))


def rejim_aktif_mi(piyasa: pd.DataFrame, tarih: date) -> bool:
    """VIX > 30 veya son 5 gunde XU100 <= -%5 veya USD/TRY >= +%3.

    piyasa: index=tarih, sutunlar VIX, XU100, USDTRY (kapanis). Yalniz tarih ve oncesi kullanilir.
    """
    return bool(rejim_nedeni(piyasa, tarih))


def rejim_nedeni(piyasa: pd.DataFrame, tarih: date) -> str:
    """Rejim bayragini tetikleyen kosul; yoksa bos metin."""
    c = ayarlar()["sinyal"]
    gecmis = piyasa.loc[: pd.Timestamp(tarih)]
    if gecmis.empty:
        return ""
    n = int(c["sok_sure_gun"])
    if "VIX" in gecmis:
        vix = gecmis["VIX"].dropna()
        if len(vix) and vix.iloc[-1] > float(c["vix_rejim"]):
            return f"VIX {vix.iloc[-1]:.1f} > {c['vix_rejim']}"
    if "XU100" in gecmis:
        xu = gecmis["XU100"].dropna()
        if len(xu) > n:
            r = xu.iloc[-1] / xu.iloc[-1 - n] - 1.0
            if r <= float(c["xu100_sok"]):
                return f"XU100 {n} günde {r:+.1%}"
    if "USDTRY" in gecmis:
        usd = gecmis["USDTRY"].dropna()
        if len(usd) > n:
            r = usd.iloc[-1] / usd.iloc[-1 - n] - 1.0
            if r >= float(c["usdtry_sok"]):
                return f"USD/TRY {n} günde {r:+.1%}"
    return ""


def piyasa_rejimleri(piyasa: pd.DataFrame, tarih: date) -> set[str]:
    """Degerlendirmedeki (Test 5) rejim etiketleri: VIX bandi ve XU100 egilimi."""
    gecmis = piyasa.loc[: pd.Timestamp(tarih)]
    etiketler: set[str] = set()
    if "VIX" in gecmis and gecmis["VIX"].notna().any():
        vix = gecmis["VIX"].dropna().iloc[-1]
        etiketler.add("vix<20" if vix < 20 else ("vix20-30" if vix <= 30 else "vix>30"))
    if "XU100" in gecmis:
        xu = gecmis["XU100"].dropna()
        if len(xu) > 60:
            r = xu.iloc[-1] / xu.iloc[-61] - 1.0
            etiketler.add("boga" if r > 0.05 else ("ayi" if r < -0.05 else "yatay"))
    return etiketler


def etkin_agirliklar(agirliklar: dict[str, float], karneler: list[Karne],
                     rejimler: set[str]) -> dict[str, float]:
    """KOSULLU degiskenler yalniz guclu olduklari rejimde etkindir; digerleri aynen kalir."""
    esik = float(ayarlar()["degerlendirme"]["ic_esik"])
    kosullu = {k.degisken_id: k for k in karneler if k.karar == Karar.KOSULLU}
    sonuc = {}
    for ad, w in agirliklar.items():
        k = kosullu.get(ad)
        if k is not None:
            guclu = {r for r, v in k.rejim_ic.items()
                     if v == v and abs(v) >= esik and _isaret(v) == _isaret(k.ic)}
            if not guclu & rejimler:
                continue
        sonuc[ad] = w
    return sonuc


def sinyal_hesapla(
    kod: str,
    tarih: date,
    yuzdelikler: dict[str, float],
    ic_isaretleri: dict[str, int],
    agirliklar: dict[str, float],
    sigma20: float,
    sigma_medyan252: float,
    rejim: bool,
    tuzak: bool = False,
    haber: float | None = None,
) -> Sinyal:
    """Tek hisse, tek gun icin kurallari uygular (saf fonksiyon).

    tuzak: Grup 3 (bilanco, kredi notu) verisi baglandiginda "ucuz ama kotulesiyor" bayragi.
    haber: Dalga 3 haber skoru (-1..+1); yoksa None.
    """
    c = ayarlar()["sinyal"]
    skorlar = {k: degisken_skoru(yuzdelikler.get(k, float("nan")), ic_isaretleri.get(k, 0))
               for k in agirliklar}
    s = bilesik_skor(skorlar, agirliklar)
    s_ayarli = risk_ayari(s, sigma20, sigma_medyan252)
    rho = risk_payi(sigma20, sigma_medyan252)
    esik = float(c["esik"])

    yon = _isaret(s_ayarli)
    katilan = [v for v in skorlar.values() if v != 0.0]
    uyum = (sum(1 for v in katilan if _isaret(v) == yon) / len(katilan)) if katilan and yon else 0.0

    if rejim:
        sonuc = Sonuc.DEVRE_DISI
    elif s_ayarli > esik:
        if tuzak:
            sonuc = Sonuc.TUZAK
        elif uyum < float(c["uyum_min"]):
            sonuc = Sonuc.BEKLE
        elif (haber is not None and haber < 0) or rho >= 0.5:
            sonuc = Sonuc.TEMKINLI_AL
        else:
            sonuc = Sonuc.GUCLU_AL
    elif s_ayarli < -esik:
        sonuc = Sonuc.BEKLE if uyum < float(c["uyum_min"]) else Sonuc.SAT
    else:
        sonuc = Sonuc.BEKLE

    katkilar = sorted(((k, agirliklar[k] * skorlar[k]) for k in agirliklar),
                      key=lambda x: abs(x[1]), reverse=True)[:3]
    return Sinyal(kod=kod, tarih=tarih, skor=round(s, 6), ayarli_skor=round(s_ayarli, 6),
                  sonuc=sonuc, katkilar=[(k, round(v, 4)) for k, v in katkilar])


def oynaklik_olcutleri(kapanis: pd.Series) -> tuple[pd.Series, pd.Series]:
    """sigma20 (20 gunluk getiri std) ve onun son 252 gunluk medyani; yalniz gecmisle."""
    getiri = kapanis.pct_change()
    sigma20 = getiri.rolling(20, min_periods=20).std()
    medyan = sigma20.rolling(252, min_periods=60).median()
    return sigma20, medyan


def sinyal_uret(kod: str, tarih: date) -> Sinyal:
    """Tek hisse, tek gun: skor, risk, filtreler, 6 sonuctan biri, en buyuk 3 katki.

    Veriyi (fiyat, ozellik, agirlik) servis katmanindaki baglamdan alir.
    """
    from mesa import servis

    return servis.baglamdan_sinyal(kod, tarih)
