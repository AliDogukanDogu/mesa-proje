"""Veri kaynaklari, API anahtarlari ve haber analizi. SORUMLU: A.

Anahtar DEGERLERI hicbir yerde gosterilmez; yalniz tanimli olup olmadiklari.
"""

import pandas as pd
import streamlit as st

from mesa import YASAL_UYARI, anahtarlar, yayin

st.title("Veri ve haberler")
st.caption("Haber skoru şu an canlı sinyale girmez; faktör modeli yalnız fiyat ve mali tablolara "
           "bakar. Haberler bilgi amaçlı toplanır ve eski günlük modelin değişkenlerinde kullanılır.")

ozet = yayin.oku_json("haber_ozet.json", None) or {}
hat_durumu = {d["ad"]: d["tanimli"] for d in ozet.get("anahtarlar", [])}

st.subheader("API anahtarları")
st.caption("Bütün servisler ücretsizdir ve kredi kartı istemez. Günlük hat GitHub Actions'ta "
           "çalışır; anahtarlar orada *Secrets* olarak durur. Eksik anahtar yalnız ilgili "
           "kaynağı kapatır. Yalnız tanımlı servisler listelenir; yenisini eklemek için: "
           "`mesa kurulum` (anahtar adları: `.env.ornek`).")
satirlar = []
for d in anahtarlar.durum():
    hat = hat_durumu.get(d["ad"])
    if not hat and not d["tanimli"]:
        continue  # ne gunluk hatta ne bu bilgisayarda tanimli: listelenmez
    satirlar.append({
        "Servis": d["baslik"],
        "Ne için": d["amac"],
        "Ücret": d["ucret"],
        "Günlük hatta": "✅ tanımlı" if hat else ("❌ yok" if hat is not None else "— bilinmiyor"),
        "Bu bilgisayarda": "✅" if d["tanimli"] else "—",
        "Nereden alınır": d["nereden"],
    })
if satirlar:
    st.dataframe(pd.DataFrame(satirlar), hide_index=True, width="stretch")
else:
    st.info("Henüz tanımlı API anahtarı yok.")

st.subheader("Haber hattı")
if not ozet:
    st.info("Henüz haber toplanmadı. Hat ilk kez çalıştığında burada özet görünecek.")
else:
    c1, c2, c3, c4 = st.columns(4)
    zaman = str(ozet.get("tarih", "—"))
    c1.metric("Son çalışma", zaman[:10], help=zaman[:16].replace("T", " "))
    c2.metric("Toplanan başlık", ozet.get("toplanan", 0))
    c3.metric("Yeni analiz", ozet.get("yeni_analiz", 0))
    c4.metric("GDELT ton (gün)", ozet.get("gdelt_ton_gun", 0))
    paket = ozet.get("saglayici_paket") or {}
    if paket:
        st.markdown("**Cevap veren yapay zekâ sağlayıcıları** (paket sayısı): " +
                    ", ".join(f"{k}: {v}" for k, v in paket.items()))
    atlanan = ozet.get("atlanan_saglayici") or {}
    if atlanan:
        st.caption("Sıradakine geçilen sağlayıcılar: " +
                   "; ".join(f"{k} ({v})" for k, v in atlanan.items()))
    kaynaklar = ozet.get("kaynak_basina") or {}
    if kaynaklar:
        st.markdown("**Kaynak başına başlık:** " + ", ".join(f"{k}: {v}" for k, v in kaynaklar.items()))
    st.caption("Tümü ücretsiz. Sıra: Gemini → Groq → Cloudflare → OpenRouter → Z.ai → NVIDIA → "
               "Cohere → Hugging Face → Pollinations → FinTurkBERT (yerel) → sözlük. Biri cevap "
               "vermezse bir sonrakine sorulur; son ikisi anahtarsız çalışır.")

haberler = yayin.oku_tablo("haberler.parquet")
if haberler is not None and not haberler.empty:
    st.subheader("Son haberler")
    kodlar = ["Tümü"] + sorted(haberler["kod"].unique())
    secim = st.selectbox("Hisse", kodlar)
    tablo = haberler if secim == "Tümü" else haberler[haberler["kod"] == secim]
    tablo = tablo.assign(Yön=tablo["yon"].map(lambda v: "🟢" if v > 0.15 else ("🔴" if v < -0.15 else "⚪")))
    st.dataframe(
        tablo[["yayin_zamani", "kod", "Yön", "yon", "siddet", "olay", "baslik", "kaynak",
               "saglayici", "url"]].rename(columns={
                   "yayin_zamani": "Zaman", "kod": "Hisse", "yon": "Skor", "siddet": "Şiddet",
                   "olay": "Olay", "baslik": "Başlık", "kaynak": "Kaynak", "saglayici": "Analiz",
                   "url": "Bağlantı"}),
        hide_index=True, width="stretch",
        column_config={"Bağlantı": st.column_config.LinkColumn(display_text="aç"),
                       "Skor": st.column_config.NumberColumn(format="%+.2f")})
    st.caption("Kapanıştan (18:00) sonra yayımlanan haber ertesi işlem gününün değişkenine yazılır.")

st.divider()
st.caption(YASAL_UYARI)
