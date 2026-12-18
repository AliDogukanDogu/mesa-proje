"""Degisken ve faktor kimliklerinin arayuzde gosterilen okunur adlari. SORUMLU: A.

Kimlikler (z_sapma_20, getiri_5g ...) kodda, veritabaninda ve yayin dosyalarinda aynen kalir;
burasi yalniz ekranda ne yazacagini belirler. Listede olmayan kimlik oldugu gibi gosterilir.
"""

OKUNUR_AD: dict[str, str] = {
    # Piyasa ve risk (fiyat)
    "z_sapma_5": "Fiyatın 5 günlük ortalamadan sapması",
    "z_sapma_20": "Fiyatın 20 günlük ortalamadan sapması",
    "z_sapma_60": "Fiyatın 60 günlük ortalamadan sapması",
    "z_sapma_250": "Fiyatın 250 günlük (1 yıllık) ortalamadan sapması",
    "getiri_5g": "Son 5 günün getirisi",
    "momentum_12_1": "Son 12 ayın getirisi (son ay hariç)",
    "rsi_14": "RSI – aşırı alım/satım (14 gün)",
    "bollinger_konum": "Bollinger bandı içindeki konum",
    "hacim_oran": "Bugünkü hacim / 20 günlük ortalama hacim",
    "beta_60": "BIST 100'e duyarlılık (beta, 60 gün)",
    "macd_hist": "MACD trend gücü",
    "stokastik_k": "Stokastik osilatör",
    "adx_yon": "Trendin yönü ve gücü (ADX)",
    "atr_oran": "Günlük oynaklık / fiyat (ATR)",
    "sma_50_200": "50 ve 200 günlük ortalama farkı (altın/ölüm kesişimi)",
    # Küresel piyasa
    "vix_seviye": "Küresel korku endeksi (VIX)",
    "vix_5g": "VIX'in 1 haftalık değişimi",
    "dxy_20g": "Dolar endeksi – 20 günlük değişim",
    "abd10y_20g": "ABD 10 yıllık faizi – 20 günlük değişim",
    "brent_1h": "Brent petrol – 1 haftalık değişim",
    "altin_1h": "Altın – 1 haftalık değişim",
    "bakir_1h": "Bakır – 1 haftalık değişim",
    "usdtry_20g": "Dolar/TL – 20 günlük değişim",
    # Şirket (temel)
    "kar_getirisi": "Kâr getirisi (Kâr / Piyasa değeri)",
    "defter_piyasa": "Defter değeri / Piyasa değeri",
    "roe": "Özsermaye kârlılığı (ROE)",
    "kar_buyume": "Kâr büyümesi",
    "satis_buyume": "Satış büyümesi",
    # Sektör
    "sektor_goreli_20g": "Sektörüne göre 20 günlük performans",
    "sektor_momentum_60g": "Sektör endeksinin 60 günlük getirisi",
    "fin_faiz_deg": "Bankalar: faiz değişimi",
    "fin_net_faiz_marji": "Bankalar: net faiz marjı",
    "fin_usdtry_20g": "Bankalar: dolar/TL değişimi",
    "hold_banka_20g": "Holdingler: bankacılık endeksi değişimi",
    "ulas_brent_20g": "Havacılık: petrol fiyatı değişimi",
    "ulas_usdtry_20g": "Havacılık: dolar/TL değişimi",
    "enerji_crack_20g": "Enerji: rafineri marjı değişimi",
    "enerji_brent_20g": "Enerji: petrol fiyatı değişimi",
    "metal_hrc_20g": "Demir-çelik: çelik fiyatı değişimi",
    "imalat_eurtry_20g": "İhracatçı sanayi: euro/TL değişimi",
    "imalat_gaz_20g": "İhracatçı sanayi: doğalgaz fiyatı değişimi",
    "savunma_kuresel_20g": "Savunma: küresel savunma hisseleri",
    "tuketim_guven_deg": "Perakende: tüketici güveni değişimi",
    "iletisim_tufe_deg": "İletişim: enflasyon değişimi",
    "insaat_brent_20g": "İnşaat: petrol fiyatı değişimi",
    # Makro (TCMB)
    "politika_faizi_deg": "Politika faizi değişimi",
    "reel_faiz": "Reel faiz (faiz − enflasyon)",
    "tufe_deg": "Enflasyon (TÜFE) değişimi",
    "tuketici_guven": "Tüketici güven endeksi değişimi",
    # Haber ve takvim
    "haber_skoru": "Haberlerin olumlu/olumsuz skoru",
    "haber_hacmi": "Haber yoğunluğundaki artış",
    "haber_ton": "Küresel haber tonu (GDELT)",
    "takvim_bayram": "Bayram dönemi",
    "takvim_tatil": "Tatil dönemi",
    # Motorun kendi sınavı
    "rastgele_kontrol": "Rastgele kontrol değişkeni (elenmesi beklenir)",
    # Faktör modeli
    "momentum": "Momentum (12 ay, son ay hariç)",
    "deger_defter": "Defter değeri / Piyasa değeri",
    "deger_kar": "Kâr getirisi",
    "geri_donus": "Son 1 ayın getirisi",
    "karlilik": "Özsermaye kârlılığı (ROE)",
    "kar_surprizi": "Kâr sürprizi",
    "dusuk_oynaklik": "Düşük oynaklık",
    "doviz_kazanci": "Dolar duyarlılığı",
}


def okunur_ad(kimlik: object) -> str:
    """Kimligin ekranda gosterilecek adini dondurur; bilinmiyorsa kimligin kendisini."""
    return OKUNUR_AD.get(str(kimlik), str(kimlik))
