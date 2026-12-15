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
  yok, bu yüzden resmi sinyal BEKLE; bu bir hata değil, tasarım ilkesidir.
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

**Kurulum:** `mesa kurulum` gerekli anahtarları tek tek sorar (girilen değer ekrana yazılmaz) ve
`.env` dosyasına yazar. `mesa anahtar-test` her servisi küçük bir istekle dener. GitHub Actions
için aynı adları *Settings > Secrets and variables > Actions* altına ekleyin (`.env.ornek`).
Hiçbir anahtar zorunlu değildir: eksik olan yalnız kendi özelliğini kapatır.

| Anahtar | Ne için | Ücret |
|---|---|---|
| `EVDS_API_KEY` | Politika faizi, TÜFE, tüketici güveni; backtest'te nakit getirisi | Ücretsiz (evds3.tcmb.gov.tr) |
| `DEEPSEEK_API_KEY` | Haber analizi, 1. sıra | Çok ucuz |
| `XAI_API_KEY` | Haber analizi (Grok), 2. sıra | Ücretli |
| `GEMINI_API_KEY` | Haber analizi, 3. sıra | Ücretsiz katman |
| `GROQ_API_KEY` | Haber analizi, 4. sıra | Ücretsiz katman |
| `OPENROUTER_API_KEY` | Haber analizi (`openrouter/free`), 5. sıra | Ücretsiz modeller |

**Haber hattı** (`mesa haber-guncelle`, her iş günü): Google News RSS'ten hisse başlıkları ve
GDELT'ten günlük haber tonu (ikisi de anahtarsız). Başlıklar `config/haber.yaml > llm_sirasi`
sırasıyla sorulur: bir sağlayıcı cevap vermezse (anahtar yok, ağ hatası, 429/5xx, geçersiz JSON,
günlük sınır) sıradakine geçilir; son halka çevrimdışı Türkçe sözlüktür. Her haberin hangi
sağlayıcıyla analiz edildiği kaydedilir ve *Veri kaynakları* sayfasında görünür. Kapanıştan
(18:00) sonra yayımlanan haber ertesi işlem gününe yazılır (look-ahead önlemi).

**Yeni değişkenler:** `haber_skoru` (yön × şiddet, 5 gün yarı ömür), `haber_hacmi` (dikkat şoku),
`haber_ton` (GDELT). Haber toplama başlamadan önceki günler 0 değil boş (NaN) sayılır.

**Karar dürüstlüğü:** 504 günden kısa geçmişi olan değişken *RED* değil `VERI BEKLENIYOR`
kararı alır; karneler sayfası kaç gün biriktiğini gösterir. Makro değişkenler EVDS anahtarı
eklendiği gün 2014'e kadar geriye doldurulur ve ilk değerlendirmede gerçek karar alır. Haber
değişkenleri için `mesa haber-gecmis` (veya iş akışında "haber_gecmis") GDELT tonunu geriye
doldurmayı dener; GDELT yalnız son ~3 ayı garanti ettiği için ne kadar geriye gidebildiği
kayıtta görünür. Haber skoru ağırlık almasa bile **fren** olarak çalışır: olağan dışı olumsuz
haber günü (z ≤ −1) *Güçlü AL* → *Temkinli AL* olur.

**Backtest:** EVDS verisi varsa pozisyonda olmayan sermaye politika faizi kazanır; Sharpe bu
durumda risksiz getiriye göre (fazla getiri) hesaplanır. Rastgele stratejiler aynı kuralla
kıyaslanır.
