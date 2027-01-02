"""Yapay zeka onerisi (gemini, 2027-01-02). INCELENMEDEN KULLANILMAZ.

Borsa Istanbul dinamiklerinde doviz kuru dalgalanmalari yerli ve yabanci portfoy yeniden dengelemesinde birincil katalizordur. Bu degisken, hissenin gun ici kapanis lokasyonu (CLV) ile normalize edilmis goreceli hacminin carpimindan olusan 'gun ici birikim baskisi'nin, USDTRY gunluk getirileri karsisindaki 20 gunluk dinamik hassasiyetini (beta) hesaplar ve hisse volatilitesiyle normalize eder. Kur artisinin yasandigi gunlerde hacimli sekilde gunun zirvesine yakin kapanabilen sirketleri (kurumsal guvenli liman ve ihracat avantaji olan talep goren hisseler) tespit ederek klasik momentum ve hacim gostergelerinden ayrisan ozgun bir kur sokuna tepki sinyali sunar.
"""

def hesapla(fiyat: pd.DataFrame, piyasa: dict[str, pd.DataFrame]) -> pd.Series:
    pencere = 20
    
    # 1. Gun ici kapanis lokasyonu (CLV: -1 ile +1 arasi)
    hl_range = fiyat['yuksek'] - fiyat['dusuk']
    clv = np.where(hl_range > 1e-8, (2 * fiyat['kapanis'] - (fiyat['yuksek'] + fiyat['dusuk'])) / hl_range, 0.0)
    clv_series = pd.Series(clv, index=fiyat.index)
    
    # 2. Logaritmik goreceli hacim carpani
    vol_mean = fiyat['hacim'].rolling(window=pencere, min_periods=pencere // 2).mean()
    vol_ratio = np.log1p(fiyat['hacim']) / np.log1p(vol_mean.replace(0, np.nan))
    vol_ratio = vol_ratio.fillna(1.0).clip(lower=0.2, upper=5.0)
    
    # 3. Hacim agirlikli gun ici birikim baskisi
    flow = clv_series * vol_ratio
    
    # 4. USDTRY getirisinin hisse indeksiyle uyumlandirilmasi
    usd_close = piyasa['USDTRY']['kapanis'].reindex(fiyat.index).ffill()
    usd_ret = usd_close.pct_change().fillna(0.0)
    
    # 5. Akis ile kur degisimi arasindaki 20 gunluk dinamik kovaryans ve kur varyansi
    cov = flow.rolling(window=pencere, min_periods=pencere // 2).cov(usd_ret).fillna(0.0)
    usd_var = usd_ret.rolling(window=pencere, min_periods=pencere // 2).var().fillna(0.0)
    fx_flow_beta = cov / (usd_var + 1e-7)
    
    # 6. Hissenin kendi getiri oynakligi ile olceklenmis nihai sinyal
    stock_ret = fiyat['kapanis'].pct_change().fillna(0.0)
    stock_vol = stock_ret.rolling(window=pencere, min_periods=pencere // 2).std().fillna(0.0)
    
    faktor = fx_flow_beta / (stock_vol + 1e-5)
    return faktor.replace([np.inf, -np.inf], np.nan).fillna(0.0)
