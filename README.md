# MESA — Çok Varlıklı Al/Sat Sinyal Asistanı (BIST pilotu)

> Bu bir yatırım tavsiyesi değildir. MESA yalnız eğitim amaçlı bir karar destek aracıdır.

## Kurulum (≈15 dk)

```bash
git clone <depo-adresi> mesa && cd mesa
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
cp .env.example .env          # EVDS anahtarını yaz (isteğe bağlı)
```

## Kullanım

```bash
mesa veri-indir --baslangic 2014-01-02   # geçmiş veriyi indirir (bir kez)
mesa degerlendir                         # karneler ve ağırlıklar
mesa backtest                            # walk-forward raporu
mesa gunluk                              # her akşam: yeni gün + sinyaller
streamlit run app.py                     # arayüz
pytest                                   # testler
```

## Klasörler

| Klasör / dosya | Ne var | Sahibi |
| --- | --- | --- |
| `config/` | hisse listesi, değişken listesi, parametreler | C, A |
| `mesa/veri.py` | indirme, temizleme, kalite raporu | B |
| `mesa/db.py` | SQLite tabloları | B |
| `mesa/kayit.py` | değişken kayıt defteri | C |
| `mesa/ozellik.py` | değişken hesapları | C |
| `mesa/degerlendirme.py` | 7 test, karne | C (Test 1–6), A (Test 7) |
| `mesa/agirlik.py` | karar matrisi ve ağırlıklar | A, C |
| `mesa/sinyal.py` | skor, risk ayarı, filtre, sonuç | A |
| `mesa/backtest.py` | walk-forward, metrikler | B, A |
| `mesa/servis.py` | arayüzün çağırdığı fonksiyonlar, günlük hat | A |
| `mesa/yayin.py` | yayınlanan özet dosyaları okuma/yazma | A |
| `mesa/cli.py` | `mesa` komutları | B |
| `app.py`, `pages/` | Streamlit sayfaları | D |
| `tests/` | testler | herkes |

## Yayın: nasıl çalışıyor?

```
GitHub Actions (veri.yml, her iş günü 19:00)          Streamlit Community Cloud
  mesa veri-indir  → Yahoo Finance                      app.py + pages/
  mesa degerlendir → ayın ilk pazartesi                 mesa.servis → yayın dosyalarını okur
  mesa backtest    → değerlendirmeden sonra                    ▲
  mesa gunluk      → sinyaller + data/yayin/*                  │
        │                                                      │
        └──── "veri" dalına yazar (mesa.db + yayin/) ──────────┘
```

- `veri` dalı otomatik üretilir; elle değiştirmeyin. Arayüz dosyaları
  `config/ayarlar.yaml → yayin.url` adresinden okur.
- Yayınlanmış veri yoksa arayüz örnek veriyle açılır ve bunu sayfada belirtir.
- Elle çalıştırma: GitHub → Actions → "Veri ve sinyal" → Run workflow
  (değerlendirme, backtest ve tek seferlik hold-out seçenekleriyle).
- Hold-out testi yalnız bir kez çalışır; ikinci denemede uyarı verir ve denemeyi kaydeder.
- Değerlendirme, hold-out çalışana kadar hold-out dönemine (1 Kas 2025 – 31 Eki 2026) dokunmaz.

## Entegrasyon notları (A)

- B ve D'nin pull request'lerindeki dosyalar içeriği değiştirilmeden doğru klasörlere alındı
  (`pages/`, `tests/`); B'nin ilk betikleri `mesa_rolB_Kerem/` klasöründe arşiv olarak duruyor.
- Paketin uçtan uca çalışması için eksik kalan parçalar yazıldı ve dosya başlarında not düşüldü:
  `mesa/veri.py`, `mesa/db.py`, `backtest.pencereler/islemleri_simule_et/ozsermaye_egrisi` (B),
  `degerlendirme.test1–test6`, `karneleri_uret`, `agirlik.agirliklari_hesapla` (C).
  Sahipleri kendi sürümlerini getirirse fonksiyon imzaları aynı kaldığı sürece yerine konabilir.

## Ölçüm yöntemi ve gölge mod (Aralık 2026)

> **Güncel durum (19 Aralık 2026):** Canlı sinyali faktör modeli üretir (`config/ayarlar.yaml →
> sinyal.model: faktor`): sabit ağırlıkla momentum ½, değer ½; hisseler sıralanır, üst %20 AL, alt
> %20 SAT, kalanı BEKLE. Bu bölümdeki 7 testlik günlük model (`kanit`) arşivdedir ve canlı sinyali
> etkilemez.

- **Kesitsel IC** (`config/ayarlar.yaml → degerlendirme.ic_yontemi: kesitsel`): fiyat tabanlı
  değişkenler her gün hisseler kendi aralarında sıralanarak ölçülür; piyasanın ortak hareketi
  sinyali boğmaz. Piyasa geneli seriler (VIX, DXY, faiz, takvim) kayıttaki `kaynak` alanına göre
  eski **havuz** yöntemiyle ölçülür. `ic_yontemi: havuz` eski davranışa döner.
- Test 7 kesitsel modda **aktif getiriyi** (seçilen hisseler − evren ortalaması) kıyaslar.
- **Gölge mod** (kılavuz 4.7): Test 1, 2, 3 ve 6'yı geçip ağırlık almayan adaylar sinyale
  girmeden izlenir (`yayin/golge.parquet`); Pano'da "sinyal değildir" etiketiyle görünür.
- **Bozulma tespiti:** karnede `son_ic` (son 252 işlem günü) ve `bozulma` bayrağı.
- Gerçek veriyle (hold-out öncesi) sonuç: `getiri_5g` ve `z_sapma_5` Test 1-6'yı geçti, Test 7'yi
  geçemedi; kısa vadeli dönüş etkisi 2014-2019'da güçlü, 2021 sonrası zayıfladı. Aktif değişken
  yok, bu yüzden eski günlük model BEKLE verir; bu bir hata değil, tasarım ilkesidir.
- Bilinen eksik: `config/makro.csv` yok ve `EVDS_API_KEY` tanımlı değil; 4 makro değişken bu
  yüzden veri yokluğundan eleniyor (B planı). EVDS anahtarı GitHub Secrets'a eklenmeli.

## Nereden başlarım?

1. Proje Planı'nda kendi harfinin altındaki ilk işi bul.
2. Yukarıdaki tablodan dosyanı aç. İçinde `TODO(<harfin>)` yazan fonksiyonlar senin.
3. Fonksiyonun açıklamasını (docstring) ve Kapsam belgesindeki ilgili bölümü yapay zekâya ver:
   "Bu fonksiyonu yaz ve tests/ klasörüne 3 testini ekle."
4. `pytest` yeşilse yeni bir dal aç, GitHub'a yükle, Pull Request aç.

**Kural:** Fonksiyon adlarını ve parametrelerini değiştirme. Başkaları onlara göre kod yazıyor.
Değiştirmen gerekiyorsa gruba önce yaz.

## Haber analizi, makro veri ve API anahtarları (Aralık 2026)

**Tamamı ücretsizdir; hiçbir servis kredi kartı istemez.** `mesa kurulum` anahtarları tek tek
sorar (girilen değer ekrana yazılmaz) ve `.env` dosyasına yazar; `mesa anahtar-test` her servisi
küçük bir istekle dener. GitHub Actions için aynı adları *Settings > Secrets and variables >
Actions* altına ekleyin (`.env.ornek`). Hiçbiri zorunlu değil. Önerilen asgari set: EVDS + Gemini
+ Groq + NewsData.

| Anahtar | Ne için | Ücretsiz kota |
|---|---|---|
| `EVDS_API_KEY` | Politika faizi, TÜFE, tüketici güveni; nakit getirisi | Ücretsiz |
| `GEMINI_API_KEY` | Haber analizi, 1. sıra | Ücretsiz katman |
| `GROQ_API_KEY` | 2. sıra (gpt-oss-120b) | ~1.000 istek/gün |
| `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID` | 3. sıra (Workers AI) | 10.000 neuron/gün |
| `OPENROUTER_API_KEY` | 4. sıra (`openrouter/free`) | ~50 istek/gün |
| `ZAI_API_KEY` | 5. sıra (GLM Flash) | Ücretsiz modeller |
| `NVIDIA_API_KEY` | 6. sıra (NIM) | Geliştirici erişimi |
| `COHERE_API_KEY` | 7. sıra | Deneme anahtarı, 1.000 çağrı/ay |
| `HF_TOKEN` | 8. sıra; FinTurkBERT indirmesi | Aylık küçük kredi |
| `NEWSDATA_API_KEY` | Türkçe haber başlıkları | 200 kredi/gün |
| `GNEWS_API_KEY` | Haber başlıkları | 100 istek/gün (ticari olmayan) |
| `CURRENTS_API_KEY` | Haber başlıkları | Ücretsiz plan |
| `MARKETAUX_API_KEY` | Finans haberleri | 100 istek/gün |

**Anahtarsız kaynaklar:** Google News RSS, Türk ekonomi RSS beslemeleri (AA, Habertürk,
Bloomberg HT, Dünya, NTV, Sabah), GDELT haber tonu, Pollinations (anahtarsız LLM, sıkı hız
sınırı), **FinTurkBERT** (Türkçe finans metinleriyle eğitilmiş açık kaynak model; Actions'ta
yerelde çalışır, sınırsız; `requirements-yerel.txt`) ve çevrimdışı Türkçe sözlük.

**Bilerek eklenmeyenler:** DeepSeek ve xAI Grok ücretli; GitHub Models 30.07.2026'da kapandı;
Cerebras Ekim 2026'dan beri kartlı deneme; Mistral API faturalandırma ister.

**Haber hattı** (`mesa haber-guncelle`, her iş günü): başlıklar `config/haber.yaml > llm_sirasi`
sırasıyla sorulur; bir sağlayıcı cevap vermezse (anahtar yok, ağ hatası, 429/5xx, geçersiz JSON,
günlük sınır) sıradakine geçilir. Aynı başlık birden çok kaynaktan gelse de bir kez analiz edilir.
Her haberin hangi sağlayıcıyla analiz edildiği kaydedilir ve *Veri kaynakları* sayfasında görünür.
Kapanıştan (18:00) sonra yayımlanan haber ertesi işlem gününe yazılır (look-ahead önlemi).

**Değişkenler:** `haber_skoru` (yön × şiddet, 5 gün yarı ömür), `haber_hacmi` (dikkat şoku),
`haber_ton` (GDELT). Haber toplama başlamadan önceki günler 0 değil boş (NaN) sayılır.

**Karar dürüstlüğü:** 504 günden kısa geçmişi olan değişken *RED* değil `VERI BEKLENIYOR`
kararı alır. Makro değişkenler EVDS anahtarı eklendiği gün 2014'e kadar geriye doldurulur.
`mesa haber-gecmis` GDELT tonunu geriye doldurmayı dener (GDELT yalnız ~3 ayı garanti eder).
Haber skoru ağırlık almasa bile **fren** olarak çalışır: olağan dışı olumsuz haber günü (z ≤ −1)
*Güçlü AL* → *Temkinli AL* olur.

**Backtest:** EVDS verisi varsa pozisyonda olmayan sermaye politika faizi kazanır; Sharpe bu
durumda risksiz getiriye göre hesaplanır. Rastgele stratejiler aynı kuralla kıyaslanır.

## Teknik ve temel analiz (Aralık 2026)

**Teknik analiz** (`mesa/teknik.py`) mevcut ücretsiz fiyat verisinden hesaplanır; ek API
gerekmez. Yeni aday değişkenler: `macd_hist`, `stokastik_k`, `adx_yon`, `atr_oran`,
`sma_50_200`. Hisse detayı sayfası RSI, Stokastik, MACD, ADX, SMA50/200, Bollinger ve ATR için
güncel değer ve kısa yorum gösterir (bilgi amaçlı; canlı sinyale girmez).

**Temel analiz** (`mesa/temel.py`, `mesa temel-guncelle`): İş Yatırım'ın MaliTablo servisinden
(ücretsiz, anahtarsız; resmi API değil, nazik kullanılır) 2013'ten bu yana çeyreklik bilanço ve
gelir tablosu. Bankalar BDDK formatında okunur. Gelir tablosu kümülatif geldiği için çeyreklik
ve son 12 ay (TTM) değerleri hesaplanır. Yeni aday değişkenler: `kar_getirisi` (F/K'nin tersi),
`defter_piyasa` (PD/DD'nin tersi), `roe`, `kar_buyume`, `satis_buyume`. Piyasa değeri = kapanış ×
ödenmiş sermaye (BIST'te pay başı nominal 1 TL).

**Look-ahead:** bir dönem, KAP açıklama süresinin muhafazakâr üst sınırı dolmadan kullanılmaz
(`temel.yayin_gecikmesi_gun`: Mart/Eylül +50, Haziran +70, Aralık +75 gün).

**Tuzak bayrağı:** kâr büyümesi olağan dışı kötüyse (z ≤ −1) AL sinyali "Tuzak uyarısı"na
döner ("ucuz ama kötüleşiyor").

Not: 2023'ten itibaren tablolar enflasyon muhasebesine (TMS 29) göredir; büyüme oranları bu
geçişten etkilenir. Yandex'in hisse verisi için geliştiricilere açık bir finans API'si yoktur.

## Sektör kategorileri, seans içi ön sinyal ve değişken envanteri (Aralık 2026)

**Kategoriler** (`config/sektorler.yaml`): her hisse bir kategoriye bağlıdır (finans, holding,
ulaştırma, enerji, metal, imalat, savunma, tüketim, iletişim, inşaat) ve kendi BIST sektör
endeksi vardır. İki genel sektör değişkeni her hissede çalışır (`sektor_goreli_20g`,
`sektor_momentum_60g`); 15 kategori değişkeni yalnız ilgili sektörün hisselerinde tanımlıdır
(diğerlerinde NaN). Örnekler: bankalarda politika faizi değişimi, net faiz marjı ve USD/TRY;
havacılıkta Brent ve USD/TRY; rafineride 3-2-1 crack spread; demir-çelikte HRC; ihracatçı
sanayide EUR/TRY ve Avrupa gazı; savunmada küresel savunma ETF'i. Az hisseli kategorilerde
kesitsel sıralama yapılamayacağı için bunlar havuz (zaman serisi) yöntemiyle ölçülür. Yeni
kategori/değişken eklemek için yalnız YAML düzenlemek yeter (kod değişmez).

**Seans içi ön sinyal** (`mesa canli`, `.github/workflows/canli.yml`): iş günleri 10:00–17:30
arası her 30 dakikada 15 dk gecikmeli fiyatlar (Yahoo; gerçek zamanlı BIST verisi lisanslı ve
ücretlidir) ve anahtarsız haber kaynaklarıyla ön sinyal üretilir. Geçici gün içi çubuk
veritabanına yazılmaz; ağırlıklar değişmez; resmi sinyal kapanıştan sonra üretilir. Pano
yalnız bugüne ait ön sinyali gösterir.

**Envanter:** `mesa degisken-raporu` → `DEGISKENLER.md` (her değişkenin kaynağı, güncellenme
sıklığı, seans içi güncellenip güncellenmediği, ölçüm yöntemi).

**Düzeltme:** `takvim_bayram` artık Ramazan ve Kurban bayramlarını da içerir (`holidays`
paketi); önceki sürüm yalnız sabit tarihli resmi tatilleri görüyordu.

## MESA v2: BIST 100 (Aralık 2026)

İlk MESA'dan (`app.py`) tamamen ayrı bir uygulamadır: `streamlit run v2/app.py`. Teması `v2/.streamlit/config.toml`
dosyasındadır. İlk MESA'nın modeli, sayfaları ve teması değişmedi.

| Dosya | Görev |
|---|---|
| `config/bist100.yaml` | Endeks listesi, grup ağırlıkları, güncelleme saatleri |
| `mesa/gosterge.py` | Değişken kaydı ve fiyattan hesaplanan göstergeler |
| `mesa/sahiplik.py` | Yabancı payı, ortaklık yapısı, KAP bildirimleri |
| `mesa/bist100.py` | İndirme, puan, karar, geçmiş sınavı, yayın |
| `mesa/bist100_takvim.py` | "Sıradaki güncelleme yapıldı mı?" kararı |
| `v2/app.py`, `mesa/bist100_grafik.py` | Arayüz ve grafikler |

- **Günde üç güncelleme:** en erken 10:30, 14:00 ve 18:45. GitHub'ın ücretsiz zamanlayıcısı gecikebildiği için iş
  gün içinde birçok kez uyanır; o saatin yayını yapılmışsa bir şey yapmadan çıkar. Asıl güvence `saat.yml`'dir:
  30 dakikada bir kendini yeniden kurar. Bir kerelik ayarı: Settings → Environments → `bekle` → Wait timer = 30. Bilanço, analist, ortaklık ve
  KAP yalnız akşam yenilenir.
- **Yayın:** çıktı `veri-bist100` dalına yazılır; `veri` dalına dokunulmaz.
- **Elle çalıştırma:** GitHub → Actions → "BIST 100" → Run workflow ya da `mesa bist100 --dilim aksam --agir`.
- **Endeks listesi:** Borsa İstanbul üç ayda bir değiştirir. Resmî dosya okunamazsa `config/bist100.yaml` kullanılır;
  yeni dönemden önce `giren`/`cikan` kodlarını oraya ekleyin.
- **Puan:** her değişken hisseler arasında sıralanır, grup ortalamaları sabit ağırlıklarla birleşir. Ağırlıklar
  geçmişe bakılarak seçilmedi. Geçmiş sınavı bugünkü endeks listesini kullandığı için iyimserdir ve kilitli test
  dönemine (2025-11 sonrası) dokunmaz.
- **Eklenemeyenler:** aracı kurum dağılımı (AKD), emir defteri derinliği ve hesap bazında takas. Bunlar Borsa
  İstanbul/MKK lisansı ister; ücretsiz ve izinli bir kaynağı yok. Para akışı göstergeleri fiyat ve hacimden
  tahmindir, kimin aldığını göstermez.
- Yabancı payı ve ortaklık verisi `sahiplik.acik: false` ile kapatılabilir.
