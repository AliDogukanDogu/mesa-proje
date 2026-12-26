"""Yapay zeka onerisi (gemini, 2026-12-26). INCELENMEDEN KULLANILMAZ.

Borsa İstanbul'a özgü makro dinamikleri modellemek amacıyla geliştirilen bu değişken, Türk Lirası'nın değer kaybettiği (USDTRY getirisinin pozitif olduğu) günlerde hissenin XU100 piyasa endeksinden arındırılmış kendine özgü (idiosyncratic) getirisinin son 20 günlük ortalamasını ölçer ve 60 günlük artık oynaklığa oranlar. Piyasadan bağımsız olarak döviz kuru şoklarına karşı direnç gösteren ve döviz cinsi nakit akışı veya fiyatlama gücü yüksek şirketleri tespit ederek standart momentum göstergelerinden bağımsız alfa üretir.
"""

def hesapla(fiyat: pd.DataFrame, piyasa: dict[str, pd.DataFrame]) -> pd.Series:
    import numpy as np
    import pandas as pd

    close = fiyat['kapanis']
    r_stock = np.log(close / close.shift(1))

    if 'XU100' not in piyasa or 'USDTRY' not in piyasa:
        return pd.Series(np.nan, index=fiyat.index)

    r_mkt = np.log(piyasa['XU100']['kapanis'] / piyasa['XU100']['kapanis'].shift(1))
    r_fx = np.log(piyasa['USDTRY']['kapanis'] / piyasa['USDTRY']['kapanis'].shift(1))

    combined = pd.DataFrame({'s': r_stock, 'm': r_mkt, 'fx': r_fx}, index=fiyat.index)

    cov_sm = combined['s'].rolling(window=60, min_periods=40).cov(combined['m'])
    var_m = combined['m'].rolling(window=60, min_periods=40).var()
    beta = cov_sm / var_m.replace(0, np.nan)

    resid = combined['s'] - beta * combined['m']
    resid_vol = resid.rolling(window=60, min_periods=40).std()

    fx_up = combined['fx'] > 0
    fx_up_resid = resid.where(fx_up, 0.0)

    sum_resid = fx_up_resid.rolling(window=20, min_periods=10).sum()
    count_fx_up = fx_up.astype(float).rolling(window=20, min_periods=10).sum()

    avg_up_alpha = sum_resid / count_fx_up.replace(0, np.nan)
    factor = avg_up_alpha / resid_vol.replace(0, np.nan)

    return factor
