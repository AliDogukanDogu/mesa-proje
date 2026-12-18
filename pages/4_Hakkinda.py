"""Hakkinda: MESA nedir, nasil calisir, hangi veriyle, sinirlari. SORUMLU: D (Plan gorev D-6), A (icerik)."""

from typing import Any

import pandas as pd
import streamlit as st

from mesa import YASAL_UYARI
from mesa.ayarlar import ayarlar, hisse_kodlari

DEPO = "https://github.com/AliDogukanDogu/mesa-proje"


def veri_kaynaklari_listesi() -> list[dict[str, str]]:
    """Canli modelin kullandigi veri kaynaklari."""
    return [
        {"Kaynak": "Yahoo Finance", "Kapsam": f"{len(hisse_kodlari())} BIST hissesi, XU100 ve dolar/TL günlük fiyat ve hacim",
         "Güncelleme Sıklığı": "Her iş günü 19:00 (yedek: İş Yatırım fiyat servisi)",
         "Canlı sinyalde": "evet"},
        {"Kaynak": "İş Yatırım mali tablolar", "Kapsam": "Net kâr, özkaynak, satışlar, pay adedi "
         "(değer ölçüleri için)", "Güncelleme Sıklığı": "Bilanço açıklandıkça (çeyreklik)",
         "Canlı sinyalde": "evet"},
        {"Kaynak": "TCMB EVDS", "Kapsam": "Politika faizi, enflasyon, tüketici güveni",
         "Güncelleme Sıklığı": "Aylık", "Canlı sinyalde": "hayır (eski model)"},
        {"Kaynak": "Haber kaynakları + yapay zekâ", "Kapsam": "Hisse haberleri, olumlu/olumsuz skor "
         "(Veri ve haberler sayfası)", "Güncelleme Sıklığı": "Gün içinde", "Canlı sinyalde": "hayır (bilgi amaçlı)"},
    ]


ACIKLAMALAR: dict[str, str] = {
    "hisse_kodlari": "Model kapsamında izlenen ve analiz edilen BIST hisse senedi sembolleri.",
    "esik_al": "Ayarlı skorun AL sinyali üretebilmesi için aşması gereken minimum pozitif eşik değeri.",
    "esik_sat": "Ayarlı skorun SAT sinyali üretebilmesi için altına inmesi gereken negatif eşik değeri.",
    "ic_esik": "Bir değişkenin istatistiksel olarak anlamlı kabul edilmesi için gereken minimum Bilgi Katsayısı (IC).",
    "q_esik": "Çoklu hipotez düzeltmesi (FDR) sonrası kabul edilen maksimum anlamlılık düzeyi.",
    "pencere": "Gösterge ve getiri hesaplamalarında kullanılan geriye dönük işlem günü penceresi.",
    "komisyon": "Backtest simülasyonunda alış/satış işlemlerine uygulanan işlem maliyeti oranı.",
    "kayma": "Backtest simülasyonunda emir gerçekleşme fiyatına uygulanan kayma (slippage) payı.",
    "baslangic_sermayesi": "Backtest portföy simülasyonunun başlangıç anapara tutarı.",
    "ornek_mod": "Gerçek motor bağlı değilken örnek veri setlerinin kullanılıp kullanılmayacağını belirler.",
    "sinyal.model": "Canlı sinyali üreten model: faktor (aylık sıralama) veya kanit (eski günlük model).",
    "faktor.kullanilan": "Canlı modelde sıralamaya giren faktörler.",
    "faktor.agirliklar": "Faktörlerin skora ağırlığı (sabit; veriden öğrenilmez).",
    "faktor.sinav_baslangic": "Geçmiş sınavın başladığı tarih.",
    "backtest.maliyet": "Her alış/satışta düşülen işlem maliyeti (binde 2).",
    "veri.holdout_baslangic": "Bu tarihten sonraki veri modeli kurarken hiç kullanılmadı (kilitli sınav).",
    "veri.holdout_bitis": "Kilitli sınav döneminin sonu.",
    "sinyal.vix_rejim": "Küresel korku endeksi bu değeri aşınca sistem sinyal vermez.",
    "sinyal.xu100_sok": "BIST 100 bu kadar düşünce sistem sinyal vermez.",
    "sinyal.usdtry_sok": "Dolar/TL bu kadar yükselince sistem sinyal vermez.",
}
CANLI_PARAMETRELER = ["sinyal.model", "faktor.kullanilan", "faktor.agirliklar", "faktor.sinav_baslangic",
                      "backtest.maliyet", "veri.holdout_baslangic", "veri.holdout_bitis",
                      "sinyal.vix_rejim", "sinyal.xu100_sok", "sinyal.usdtry_sok"]


def parametre_aciklama_tablosu(parametre_sozlugu: dict[str, Any]) -> pd.DataFrame:
    """Parametre sozlugunu (duz veya 'bolum.ad' anahtarli) deger ve aciklamasiyla tabloya donusturur."""
    satirlar = []
    for anahtar, deger in parametre_sozlugu.items():
        ad = str(anahtar).strip().lower()
        satirlar.append({"Parametre": str(anahtar), "Değer": str(deger),
                         "Açıklama": ACIKLAMALAR.get(ad, f"Sistem yapılandırma parametresi ({anahtar}) — "
                                                         "model ve arayüz davranışını kontrol eder.")})
    return pd.DataFrame(satirlar, columns=["Parametre", "Değer", "Açıklama"])


def canli_parametreler(ayar: dict) -> dict[str, Any]:
    """ayarlar() icinden canli modeli belirleyen parametreler ('bolum.ad' anahtarli)."""
    sonuc = {}
    for yol in CANLI_PARAMETRELER:
        bolum, ad = yol.split(".", 1)
        if ad in (ayar.get(bolum) or {}):
            sonuc[yol] = ayar[bolum][ad]
    return sonuc


def ayarlar_ve_hakkinda_sayfasi() -> None:
    st.title("Hakkında")
    st.warning(YASAL_UYARI)

    st.subheader("MESA nedir?")
    st.markdown(
        "MESA, Borsa İstanbul'daki büyük hisseler için her gün **AL / BEKLE / SAT** sinyali üreten, "
        "eğitim amaçlı bir karar destek aracıdır. Fikir, olasılık ve istatistik dersindeki bir "
        "cümleden doğdu: *olasılıklarla düşünmek insanı birçok hatadan korur.* MESA bir tahmin "
        "değil, geçmişte kanıtlanabilen ilişkilere dayanan bir sıralama yapar ve kendi sınırlarını "
        "açıkça gösterir.")

    st.subheader("Nasıl çalışır?")
    st.markdown(
        "1. **Veri:** Her iş günü 19:00'da fiyatlar ve mali tablolar otomatik indirilir.\n"
        "2. **Ölçüm:** Her hisse için momentum (son 12 ay getirisi, son ay hariç) ve değer "
        "(defter/piyasa, kâr getirisi) hesaplanır.\n"
        "3. **Sıralama:** Hisseler her ölçüde birbirleriyle sıralanır; sıralar momentum ½, değer ½ "
        "ağırlıkla birleşir.\n"
        "4. **Karar:** En üstteki %20 AL (ilk %10 Güçlü AL), en alttaki %20 SAT, kalanı BEKLE. "
        "Piyasada şok varsa (VIX, BIST 100 veya dolar/TL) sistem sinyal vermez.\n"
        "5. **Sınav:** Aynı kurallar 2015'ten bu yana her ay işletilip işlem maliyetiyle birlikte "
        "endeks, eşit ağırlıklı sepet ve dolarla kıyaslanır (Backtest sayfası). Son bir yıllık "
        "dönem kilitlidir ve yalnız bir kez test edilir.")

    st.subheader("Neyi yapmaz?")
    st.markdown(
        "- Fiyat tahmini yapmaz; yalnız hisseleri birbirine göre sıralar.\n"
        "- Kişiye özel yatırım tavsiyesi vermez (SPK mevzuatı).\n"
        "- Geçmiş sonuçlar geleceği garanti etmez: AL sepetinin eşit ağırlıklı sepete göre fazlası "
        "istatistiksel olarak anlamlı değil.")

    st.subheader("Veri kaynakları")
    st.dataframe(pd.DataFrame(veri_kaynaklari_listesi()), hide_index=True, width="stretch")

    st.subheader("Teknik altyapı")
    st.markdown(
        "Python (pandas, numpy, scipy) · SQLite · Streamlit · GitHub Actions ile günlük otomatik "
        "çalışma, izleme ve otomatik testler (pytest). Tüm araçlar ücretsiz ve açık kaynak; "
        f"bütçe 0 TL. Kaynak kod: [{DEPO}]({DEPO})")

    with st.expander("Canlı modelin parametreleri", expanded=False):
        st.dataframe(parametre_aciklama_tablosu(canli_parametreler(ayarlar())), hide_index=True,
                     width="stretch")

    st.caption(YASAL_UYARI)


ayarlar_ve_hakkinda_sayfasi()
