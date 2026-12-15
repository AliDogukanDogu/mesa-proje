# MESA degisken envanteri

Otomatik uretilir (`mesa degisken-raporu`). Butun kaynaklar ucretsizdir. BIST fiyatlari ucretsiz kaynaklarda en az 15 dk gecikmelidir; gercek zamanli BIST verisi lisanslidir.

Toplam 55 aday degisken. Bir degiskenin sinyale girmesi icin 7 testi gecmesi gerekir; burada listelenmesi kullanildigi anlamina gelmez (bkz. Karneler sayfasi).

| Degisken | Grup | Kapsam | Hesap | Kaynak | Guncelleme | Seans ici | Beklenen yon | Olcum |
|---|---|---|---|---|---|---|---|---|
| `z_sapma_20` | 1 | Tum hisseler | (kapanis - 20g ort) / 20g std | Yahoo Finance gunluk OHLCV | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | negatif | - |
| `z_sapma_5` | 1 | Tum hisseler | (kapanis - 5g ort) / 5g std | Yahoo Finance gunluk OHLCV | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | negatif | - |
| `z_sapma_60` | 1 | Tum hisseler | (kapanis - 60g ort) / 60g std | Yahoo Finance gunluk OHLCV | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | negatif | - |
| `getiri_5g` | 1 | Tum hisseler | kapanis / 5g onceki kapanis - 1 (kisa vadeli donus) | Yahoo Finance gunluk OHLCV | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | negatif | - |
| `momentum_12_1` | 1 | Tum hisseler | 21g onceki kapanis / 252g onceki kapanis - 1 (12-1 ay momentum) | Yahoo Finance gunluk OHLCV | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | pozitif | - |
| `z_sapma_250` | 1 | Tum hisseler | (kapanis - 250g ort) / 250g std | Yahoo Finance gunluk OHLCV | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | negatif | - |
| `rsi_14` | 1 | Tum hisseler | RSI(14) | Yahoo Finance gunluk OHLCV | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | negatif | - |
| `bollinger_konum` | 1 | Tum hisseler | (kapanis - alt bant) / (ust bant - alt bant), 20g, 2 std | Yahoo Finance gunluk OHLCV | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | negatif | - |
| `hacim_oran` | 1 | Tum hisseler | bugunku hacim / 20g hacim ortalamasi | Yahoo Finance gunluk OHLCV | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | belirsiz | - |
| `vix_seviye` | 1 | Tum hisseler | VIX duzeyi | Yahoo Finance (VIX, DXY, ABD 10Y, emtia, USD/TRY) | Kapanis + seans ici 30 dk | evet | negatif | - |
| `vix_5g` | 1 | Tum hisseler | VIX 5 gunluk % degisim | Yahoo Finance (VIX, DXY, ABD 10Y, emtia, USD/TRY) | Kapanis + seans ici 30 dk | evet | negatif | - |
| `dxy_20g` | 1 | Tum hisseler | DXY 20 gunluk % degisim | Yahoo Finance (VIX, DXY, ABD 10Y, emtia, USD/TRY) | Kapanis + seans ici 30 dk | evet | negatif | - |
| `abd10y_20g` | 1 | Tum hisseler | ABD 10 yillik faiz 20 gunluk degisim (bp) | Yahoo Finance (VIX, DXY, ABD 10Y, emtia, USD/TRY) | Kapanis + seans ici 30 dk | evet | negatif | - |
| `brent_1h` | 1 | Tum hisseler | Brent haftalik % degisim | Yahoo Finance (VIX, DXY, ABD 10Y, emtia, USD/TRY) | Kapanis + seans ici 30 dk | evet | belirsiz | - |
| `altin_1h` | 1 | Tum hisseler | Altin haftalik % degisim | Yahoo Finance (VIX, DXY, ABD 10Y, emtia, USD/TRY) | Kapanis + seans ici 30 dk | evet | negatif | - |
| `bakir_1h` | 1 | Tum hisseler | Bakir haftalik % degisim | Yahoo Finance (VIX, DXY, ABD 10Y, emtia, USD/TRY) | Kapanis + seans ici 30 dk | evet | pozitif | - |
| `beta_60` | 1 | Tum hisseler | 60 gunluk hisse-XU100 betasi | Yahoo Finance (VIX, DXY, ABD 10Y, emtia, USD/TRY) | Kapanis + seans ici 30 dk | evet | belirsiz | kesitsel |
| `macd_hist` | 1 | Tum hisseler | MACD(12,26,9) histogrami / fiyat | Yahoo Finance gunluk OHLCV | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | belirsiz | - |
| `stokastik_k` | 1 | Tum hisseler | Stokastik %K (14) | Yahoo Finance gunluk OHLCV | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | negatif | - |
| `adx_yon` | 1 | Tum hisseler | ADX(14) x sign(+DI - -DI): yonlu trend gucu | Yahoo Finance gunluk OHLCV | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | belirsiz | - |
| `atr_oran` | 1 | Tum hisseler | ATR(14) / fiyat (oynaklik) | Yahoo Finance gunluk OHLCV | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | belirsiz | - |
| `sma_50_200` | 1 | Tum hisseler | SMA50 / SMA200 - 1 (altin/olum kesisimi) | Yahoo Finance gunluk OHLCV | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | pozitif | - |
| `kar_getirisi` | 3 | Tum hisseler | Son 12 ay net kar / piyasa degeri (F/K'nin tersi) | Is Yatirim MaliTablo (KAP finansal tablolari) | Ceyreklik; KAP suresi dolunca (Mart/Eylul +50, Haziran +70, Aralik +75 gun) | hayir (yavas degisen veri) | pozitif | kesitsel |
| `defter_piyasa` | 3 | Tum hisseler | Ozkaynak / piyasa degeri (PD/DD'nin tersi) | Is Yatirim MaliTablo (KAP finansal tablolari) | Ceyreklik; KAP suresi dolunca (Mart/Eylul +50, Haziran +70, Aralik +75 gun) | hayir (yavas degisen veri) | pozitif | kesitsel |
| `roe` | 3 | Tum hisseler | Son 12 ay net kar / ozkaynak | Is Yatirim MaliTablo (KAP finansal tablolari) | Ceyreklik; KAP suresi dolunca (Mart/Eylul +50, Haziran +70, Aralik +75 gun) | hayir (yavas degisen veri) | pozitif | kesitsel |
| `kar_buyume` | 3 | Tum hisseler | Son 12 ay net kar, bir yil oncesine gore % degisim | Is Yatirim MaliTablo (KAP finansal tablolari) | Ceyreklik; KAP suresi dolunca (Mart/Eylul +50, Haziran +70, Aralik +75 gun) | hayir (yavas degisen veri) | pozitif | kesitsel |
| `satis_buyume` | 3 | Tum hisseler | Son 12 ay satis (bankada faiz geliri), bir yil oncesine gore % degisim | Is Yatirim MaliTablo (KAP finansal tablolari) | Ceyreklik; KAP suresi dolunca (Mart/Eylul +50, Haziran +70, Aralik +75 gun) | hayir (yavas degisen veri) | pozitif | kesitsel |
| `sektor_goreli_20g` | 8 | Tum hisseler | Hissenin 20g getirisi - kendi BIST sektor endeksinin 20g getirisi | Yahoo Finance: hissenin BIST sektor endeksi | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | belirsiz | kesitsel |
| `sektor_momentum_60g` | 8 | Tum hisseler | Hissenin sektor endeksinin 60g getirisi (sektor rotasyonu) | Yahoo Finance: hissenin BIST sektor endeksi | Kapanis + seans ici 30 dk (15 dk gecikmeli) | evet | pozitif | kesitsel |
| `fin_faiz_deg` | 8 | Finans (bankalar) | Bankalar: politika faizinin 60 islem gunluk degisimi (puan) | TCMB EVDS 3 (politika_faizi) | Gunluk/aylik; aciklandigi gunden itibaren | hayir (yavas degisen veri) | negatif | havuz |
| `fin_net_faiz_marji` | 8 | Finans (bankalar) | Bankalar: son 12 ay net faiz geliri / aktif toplami | Is Yatirim MaliTablo (KAP finansal tablolari) (faaliyet_kari_ttm/toplam_varlik) | Ceyreklik; KAP suresi dolunca (Mart/Eylul +50, Haziran +70, Aralik +75 gun) | hayir (yavas degisen veri) | pozitif | havuz |
| `fin_usdtry_20g` | 8 | Finans (bankalar) | Bankalar: USD/TRY 20g degisim | Yahoo Finance: TRY=X | Kapanis + seans ici 30 dk | evet | negatif | havuz |
| `hold_banka_20g` | 8 | Holding | Holdingler: BIST Banka endeksi 20g getirisi (istirak bankalar) | Yahoo Finance: XBANK.IS | Kapanis + seans ici 30 dk | evet | pozitif | havuz |
| `ulas_brent_20g` | 8 | Ulastirma (havacilik) | Havacilik: Brent 20g degisim (yakit maliyeti) | Yahoo Finance: BZ=F | Kapanis + seans ici 30 dk | evet | negatif | havuz |
| `ulas_usdtry_20g` | 8 | Ulastirma (havacilik) | Havacilik: USD/TRY 20g degisim (doviz gelirli) | Yahoo Finance: TRY=X | Kapanis + seans ici 30 dk | evet | pozitif | havuz |
| `enerji_crack_20g` | 8 | Enerji ve kimya (rafineri, petrokimya) | Rafineri/petrokimya: 3-2-1 crack spread 20g degisim (USD/varil) | Yahoo Finance: RB=F, HO=F, BZ=F (3-2-1 crack spread) | Kapanis + seans ici 30 dk | evet | pozitif | havuz |
| `enerji_brent_20g` | 8 | Enerji ve kimya (rafineri, petrokimya) | Rafineri/petrokimya: Brent 20g degisim | Yahoo Finance: BZ=F | Kapanis + seans ici 30 dk | evet | belirsiz | havuz |
| `metal_hrc_20g` | 8 | Metal ana sanayi | Demir-celik: sicak haddelenmis celik vadeli 20g degisim | Yahoo Finance: HRC=F | Kapanis + seans ici 30 dk | evet | pozitif | havuz |
| `imalat_eurtry_20g` | 8 | Imalat ve ihracatci sanayi (otomotiv, beyaz esya, cam) | Ihracatci sanayi: EUR/TRY 20g degisim | Yahoo Finance: EURTRY=X | Kapanis + seans ici 30 dk | evet | pozitif | havuz |
| `imalat_gaz_20g` | 8 | Imalat ve ihracatci sanayi (otomotiv, beyaz esya, cam) | Ihracatci sanayi: Avrupa TTF dogal gaz 20g degisim (enerji maliyeti) | Yahoo Finance: TTF=F | Kapanis + seans ici 30 dk | evet | negatif | havuz |
| `savunma_kuresel_20g` | 8 | Savunma | Savunma: kuresel savunma ETF (ITA) 20g getirisi | Yahoo Finance: ITA | Kapanis + seans ici 30 dk | evet | pozitif | havuz |
| `tuketim_guven_deg` | 8 | Perakende ve tuketim | Perakende: tuketici guven endeksi 60g degisim | TCMB EVDS 3 (tuketici_guven) | Gunluk/aylik; aciklandigi gunden itibaren | hayir (yavas degisen veri) | pozitif | havuz |
| `iletisim_tufe_deg` | 8 | Iletisim | Iletisim: yillik TUFE 60g degisim (tarife fiyatlama gucu) | TCMB EVDS 3 (tufe) | Gunluk/aylik; aciklandigi gunden itibaren | hayir (yavas degisen veri) | belirsiz | havuz |
| `insaat_brent_20g` | 8 | Insaat ve muteahhitlik | Insaat/muteahhitlik: Brent 20g degisim (petrol ulkesi projeleri) | Yahoo Finance: BZ=F | Kapanis + seans ici 30 dk | evet | pozitif | havuz |
| `politika_faizi_deg` | 2 | Tum hisseler | Son karar degisimi (bp), yayin gecikmeli | TCMB EVDS 3 | Gunluk/aylik; aciklandigi gunden itibaren | hayir (yavas degisen veri) | negatif | - |
| `reel_faiz` | 2 | Tum hisseler | Politika faizi - yillik TUFE | TCMB EVDS 3 | Gunluk/aylik; aciklandigi gunden itibaren | hayir (yavas degisen veri) | negatif | - |
| `tufe_deg` | 2 | Tum hisseler | Yillik TUFE aylik degisimi | TCMB EVDS 3 | Gunluk/aylik; aciklandigi gunden itibaren | hayir (yavas degisen veri) | negatif | - |
| `usdtry_20g` | 2 | Tum hisseler | USD/TRY 20 gunluk % degisim | Yahoo Finance (VIX, DXY, ABD 10Y, emtia, USD/TRY) | Kapanis + seans ici 30 dk | evet | belirsiz | - |
| `haber_skoru` | 4 | Tum hisseler | Haberlerin yon x siddet/5 gunluk toplami, ustel sonum (yari omur 5 gun) | Google News, Turk RSS, NewsData, GNews, Currents, Marketaux, GDELT + ucretsiz LLM | Gunluk + seans ici 30 dk (anahtarsiz kaynaklar) | evet | pozitif | kesitsel |
| `haber_hacmi` | 4 | Tum hisseler | log(1+haber sayisi): 5 gunluk ortalama - 60 gunluk ortalama (dikkat soku) | Google News, Turk RSS, NewsData, GNews, Currents, Marketaux, GDELT + ucretsiz LLM | Gunluk + seans ici 30 dk (anahtarsiz kaynaklar) | evet | belirsiz | kesitsel |
| `haber_ton` | 4 | Tum hisseler | GDELT gunluk ortalama haber tonu, ustel sonum (yari omur 3 gun) | Google News, Turk RSS, NewsData, GNews, Currents, Marketaux, GDELT + ucretsiz LLM | Gunluk + seans ici 30 dk (anahtarsiz kaynaklar) | evet | pozitif | kesitsel |
| `takvim_bayram` | 7 | Tum hisseler | Resmi tatil ve dini bayram (Ramazan, Kurban) oncesi/sonrasi 5 gun kuklasi | Resmi tatil takvimi (holidays paketi) | Takvime gore, onceden bilinir | takvim (onceden bilinir) | belirsiz | - |
| `takvim_tatil` | 7 | Tum hisseler | Okul ve yaz tatili kuklasi | Resmi tatil takvimi (holidays paketi) | Takvime gore, onceden bilinir | takvim (onceden bilinir) | belirsiz | - |
| `tuketici_guven` | 7 | Tum hisseler | Tuketici guven endeksi aylik degisimi | TCMB EVDS 3 | Gunluk/aylik; aciklandigi gunden itibaren | hayir (yavas degisen veri) | pozitif | - |
| `rastgele_kontrol` | 0 | Tum hisseler | N(0,1) gurultu, sabit tohum | Sabit tohumlu rastgele sayi (kontrol) | - | hayir (yavas degisen veri) | belirsiz | - |
