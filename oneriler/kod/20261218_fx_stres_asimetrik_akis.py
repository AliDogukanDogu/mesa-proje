"""Yapay zeka onerisi (gemini, 2026-12-18). INCELENMEDEN KULLANILMAZ.

Borsa Istanbul'da yuksek enflasyon ve kur oynakligi donemlerinde hisselerin TL deger kaybina (USDTRY artisina) karsi sergiledigi mikro yapisal direnci olcer. USDTRY getirisinin pozitif oldugu (kur baskisi yasanan) gunlerde, hissenin XU100'e karsi sergiledigi piyasadan arindirilmis getiri yonunu, gun ici kapanis konumu (CLV: Close Location Value) ve goreli hacim yogunlugu ile carparak agirliklandirir. Son 20 gunluk hareketli pencerede kur soku altinda guclu kurumsal alim goren ve goreli alfa biriktiren hisseleri, hacimsiz veya panik satisi yiyen hisselerden asimetrik bicimde ayristirir.
"""

import numpy as np
import pandas as pd

def hesapla(fiyat: pd.DataFrame, piyasa: dict[str, pd.DataFrame]) -> pd.Series:
    kapanis = fiyat['kapanis']
    yuksek = fiyat['yuksek']
    dusuk = fiyat['dusuk']
    hacim = fiyat['hacim'].astype(float)
    
    ret_hisse = kapanis.pct_change()
    
    # Piyasa verileri kontrolu
    if 'XU100' in piyasa and not piyasa['XU100'].empty:
        xu100_kapanis = piyasa['XU100']['kapanis'].reindex(kapanis.index).ffill()
        ret_xu100 = xu100_kapanis.pct_change()
    else:
        ret_xu100 = pd.Series(0.0, index=kapanis.index)
        
    if 'USDTRY' in piyasa and not piyasa['USDTRY'].empty:
        usd_kapanis = piyasa['USDTRY']['kapanis'].reindex(kapanis.index).ffill()
        ret_usd = usd_kapanis.pct_change()
    else:
        ret_usd = pd.Series(0.0, index=kapanis.index)
        
    # 20 gunluk dinamik beta hesaplama (piyasadan arindirma)
    cov_hm = ret_hisse.rolling(20, min_periods=10).cov(ret_xu100)
    var_m = ret_xu100.rolling(20, min_periods=10).var()
    beta = (cov_hm / (var_m + 1e-8)).clip(lower=-2.0, upper=3.0).fillna(1.0)
    alfa_gunluk = ret_hisse - beta * ret_xu100
    
    # Gun ici kapanis lokasyon degeri (CLV): [-1, 1] araligi
    gunici_aralik = yuksek - dusuk
    clv = np.where(gunici_aralik > 1e-8, (2.0 * kapanis - yuksek - dusuk) / (gunici_aralik + 1e-8), 0.0)
    clv = pd.Series(clv, index=kapanis.index)
    
    # Goreli hacim (Son 20 gunun hacim ortalamasina orani)
    hacim_ort = hacim.rolling(20, min_periods=5).mean()
    goreli_hacim = (hacim / (hacim_ort + 1e-8)).clip(upper=5.0)
    
    # USDTRY artis rejiminde hisse ic akis gucu
    fx_sok = (ret_usd > 0).astype(float)
    fx_vol = ret_usd.rolling(20, min_periods=5).std().fillna(0.01)
    fx_agirlik = (ret_usd.clip(lower=0.0) / (fx_vol + 1e-8)).clip(upper=3.0)
    
    # Kur soku altinda hacim agirlikli yonlu akis
    akis_bileseni = clv * goreli_hacim * np.sign(alfa_gunluk) * fx_agirlik
    
    # 20 gunluk agirlikli birikim ve z-skoru
    kumulatif_baski = akis_bileseni.rolling(20, min_periods=10).sum()
    baski_std = akis_bileseni.rolling(20, min_periods=10).std()
    
    sonuc = (kumulatif_baski / (baski_std + 1e-8)).fillna(0.0)
    return pd.Series(sonuc, index=fiyat.index, name='fx_stres_asimetrik_akis')
