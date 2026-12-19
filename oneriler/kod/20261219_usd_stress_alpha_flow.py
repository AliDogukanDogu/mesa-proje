"""Yapay zeka onerisi (gemini, 2026-12-19). INCELENMEDEN KULLANILMAZ.

Borsa Istanbul'da TL'nin ani deger kaybi yasadigi kur stresi donemlerinde, hisselerin endekse (XU100) kiyasla gosterdigi goreceli gucu ve bu gucun hissenin goreceli islem hacmiyle ne olcude desteklendigini olcen asimetrik bir faktordur. USDTRY getirisinin 20 gunluk hareketli ortalamasindan sapmasi bir surekli kur stresi agirligi (w) olarak modellenir; endekse gore olusan asiri getiri bu stres katsayisi ve goreceli hacim carpani ile agirliklandirilarak 20 gunluk normalize edilmis bir akis skoru elde edilir. Boylece sadece kuru takip eden degil, kur soklarinda kurumsal hacimle endeksten pozitif ayrisan fiyatlama gucu yuksek sirketler tespit edilir.
"""

import numpy as np
import pandas as pd

def hesapla(fiyat: pd.DataFrame, piyasa: dict[str, pd.DataFrame]) -> pd.Series:
    if 'USDTRY' not in piyasa or 'XU100' not in piyasa:
        return pd.Series(index=fiyat.index, dtype=float)
    
    stk_close = fiyat['kapanis']
    stk_vol = fiyat['hacim']
    xu_close = piyasa['XU100']['kapanis']
    usd_close = piyasa['USDTRY']['kapanis']
    
    stk_ret = stk_close.pct_change()
    xu_ret = xu_close.pct_change()
    usd_ret = usd_close.pct_change()
    
    usd_mean = usd_ret.rolling(window=20, min_periods=15).mean()
    usd_std = usd_ret.rolling(window=20, min_periods=15).std().replace(0, np.nan)
    
    # Yalnizca pozitif kur soklarini (TL deger kaybi stresini) surekli degisken olarak al
    usd_z = (usd_ret - usd_mean) / usd_std
    usd_stress_weight = np.maximum(0.0, usd_z).fillna(0.0)
    
    rel_ret = stk_ret - xu_ret
    vol_mean = stk_vol.rolling(window=20, min_periods=15).mean().replace(0, np.nan)
    rel_vol = (stk_vol / vol_mean).clip(lower=0.2, upper=5.0).fillna(1.0)
    
    # Stres anindaki hacim agirlikli goreceli getiri sinyali
    stress_signal = rel_ret * usd_stress_weight * rel_vol
    
    signal_mean = stress_signal.rolling(window=20, min_periods=15).mean()
    rel_volat = rel_ret.rolling(window=20, min_periods=15).std().replace(0, np.nan)
    
    faktor = (signal_mean / rel_volat).replace([np.inf, -np.inf], np.nan)
    return faktor
