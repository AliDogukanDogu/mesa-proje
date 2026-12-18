"""Pano: gunun sinyalleri. SORUMLU: D (Plan gorev D-5).

Gezinme app.py'de (st.navigation). Veri YALNIZ mesa.servis fonksiyonlarindan alinir.
"""

from datetime import date

import pandas as pd
import streamlit as st

from mesa import YASAL_UYARI, servis
from mesa.adlar import okunur_ad
from mesa.tipler import Sonuc

# Karar -> (ikon, renk). Renk tek basina bilgi tasimaz; ikon ve metin her zaman birlikte gosterilir.
GORUNUM = {
    Sonuc.GUCLU_AL.value: ("▲▲", "#1a7f37"),
    Sonuc.TEMKINLI_AL.value: ("▲", "#4d9f62"),
    Sonuc.BEKLE.value: ("■", "#6b7280"),
    Sonuc.TUZAK.value: ("⚠", "#b45309"),
    Sonuc.SAT.value: ("▼", "#c62828"),
    Sonuc.DEVRE_DISI.value: ("⏸", "#7c2d12"),
}


def karar_metni(sonuc: str) -> str:
    ikon, _ = GORUNUM.get(sonuc, ("•", "#374151"))
    return f"{ikon} {sonuc}"


def karar_rengi(deger: str) -> str:
    for sonuc, (ikon, renk) in GORUNUM.items():
        if isinstance(deger, str) and deger.endswith(sonuc):
            return f"color: {renk}; font-weight: 700"
    return ""


def tazelik(durum: dict) -> tuple[str, str]:
    """Son veri gununun kac is gunu once oldugu ve uyari duzeyi."""
    son = durum.get("son_veri_gunu")
    if not son:
        return "bilinmiyor", "warning"
    gun = len(pd.bdate_range(date.fromisoformat(son), date.today())) - 1
    if gun <= 1:
        return f"{son} (güncel)", "success"
    return f"{son} ({gun} iş günü önce)", "warning" if gun <= 5 else "error"


st.title("MESA — Günün sinyalleri")
durum = servis.durum()
FAKTOR_MODELI = durum.get("sinyal_modeli") == "faktor"

if servis.ORNEK_MOD:
    st.info("Örnek veri gösteriliyor: yayınlanmış veri bulunamadı. Gösterilen kararlar gerçek değildir.")
else:
    metin, duzey = tazelik(durum)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Son veri günü", metin.split(" ")[0], help=metin)
    if FAKTOR_MODELI:
        c2.metric("Model", "Faktör",
                  help="Hisseler momentum ve değer ölçülerine göre her gün birbirleriyle sıralanır.")
    else:
        c2.metric("Aktif değişken", durum.get("aktif_degisken_sayisi", 0),
                  help="Kaynak: " + {"kapi": "7 testin tamamını geçenler",
                                     "pencere": "son eğitim penceresinde seçilenler (backtest'le aynı yöntem)"
                                     }.get(durum.get("agirlik_kaynagi"), "yok"))
    c3.metric("Rejim bayrağı", "AÇIK" if durum.get("rejim_nedeni") else "kapalı",
              help=durum.get("rejim_nedeni") or "VIX, XU100 ve USD/TRY şok koşulları sağlanmıyor")
    if FAKTOR_MODELI:
        c4.metric("Ağırlık", "½ · ½",
                  help="Momentum ½, değer ½. Sabit; veriden öğrenilmedi. Değer payı defter/piyasa ve kâr getirisi arasında bölünür.")
    else:
        c4.metric("Ağırlık kesimi", durum.get("agirlik_kesimi") or "-",
                  help="Ağırlıklar bu tarihten önceki veriyle öğrenildi (hold-out disiplini)")
    getattr(st, duzey)(f"Veri tazeliği: {metin}")
    if durum.get("rejim_nedeni"):
        st.error(f"Sistem devre dışı: {durum['rejim_nedeni']}. Uç olaylarda geçmiş ilişkiler bozulur.")
    if durum.get("askidaki_seriler"):
        st.warning("Kalite eşiğini geçemeyen seriler askıda: " + ", ".join(durum["askidaki_seriler"]))

sinyaller = servis.gunun_sinyalleri()
tablo = pd.DataFrame([
    {"Hisse": s.kod, "Sonuç": karar_metni(s.sonuc.value), "Skor": round(s.ayarli_skor, 2),
     "En büyük katkı": ", ".join(f"{okunur_ad(a)} ({v:+.2f})" for a, v in s.katkilar[:2]) or "-"}
    for s in sorted(sinyaller, key=lambda x: -x.ayarli_skor)
])
if FAKTOR_MODELI and not tablo.empty:
    st.caption("Hisseler her gün momentum (son 12 ay, son ay hariç) ve değer (defter/piyasa, kâr "
               "getirisi) ölçülerine göre birbirleriyle sıralanır. En üstteki %10 Güçlü AL, sonraki %10 "
               "Temkinli AL, en alttaki %20 SAT / azalt, kalanı BEKLE. Skor −0,5 ile +0,5 arasıdır; "
               "katkılar toplanınca skoru verir. Ayrıntı: Faktörler ve Backtest sayfaları.")
if not tablo.empty:
    sayac = pd.Series([s.sonuc.value for s in sinyaller]).value_counts()
    # Faktor modeli tuzak uyarisi uretmez; sifir olan nadir sonuclar kalabalik yapmasin.
    gosterilen = [(k, v) for k, v in GORUNUM.items()
                  if sayac.get(k, 0) or k in (Sonuc.GUCLU_AL.value, Sonuc.TEMKINLI_AL.value,
                                              Sonuc.BEKLE.value, Sonuc.SAT.value)]
    kolonlar = st.columns(len(gosterilen))
    for kol, (sonuc, (ikon, _)) in zip(kolonlar, gosterilen):
        kol.metric(f"{ikon} {sonuc}", int(sayac.get(sonuc, 0)))
    st.dataframe(tablo.style.map(karar_rengi, subset=["Sonuç"]).format({"Skor": "{:+.2f}"}),
                 hide_index=True, width="stretch", height=38 + 35 * len(tablo))
    yakin = None if FAKTOR_MODELI else servis.yakin_adaylar(sinyaller, float(durum.get("sinyal_esik") or 0.5))
    if yakin is not None:
        st.subheader("AL'e en yakın hisseler")
        st.caption("Bugün hiçbir hisse AL eşiğini geçmedi. Sistem emin olmadığında susar; "
                   "aşağıdakiler eşiğe en çok yaklaşanlar. Bu bir öneri değildir.")
        st.dataframe(yakin, hide_index=True, width="stretch",
                     column_config={"Eşiğe yakınlık": st.column_config.ProgressColumn(
                         "Eşiğe yakınlık", min_value=0.0, max_value=1.0, format="%.0f%%")})

canli_meta, canli_tablo = servis.canli_durum()
if canli_meta and not canli_tablo.empty:
    zaman = str(canli_meta.get("zaman", ""))[11:16]
    st.subheader(f"Seans içi ön sinyal · {zaman}")
    st.caption(f"{canli_meta.get('kaynak')}. Kesinleşmemiştir: resmi sinyal kapanıştan sonra "
               "üretilir ve farklı olabilir. Ağırlıklar değişmez; yalnız fiyat ve haber yenilenir.")
    ct = canli_tablo.assign(Sonuç=canli_tablo["sonuc"].map(karar_metni))
    ct = ct.rename(columns={"kod": "Hisse", "fiyat": "Fiyat", "gun_degisim": "Gün içi",
                            "ayarli_skor": "Skor"})
    st.dataframe(ct[["Hisse", "Fiyat", "Gün içi", "Sonuç", "Skor"]].style
                 .map(karar_rengi, subset=["Sonuç"])
                 .format({"Fiyat": "{:.2f}", "Gün içi": "{:+.2%}", "Skor": "{:+.2f}"}),
                 hide_index=True, width="stretch")
    if canli_meta.get("eksik_hisse"):
        st.caption("Gün içi fiyatı gelmeyen (dünkü kapanışla): " + ", ".join(canli_meta["eksik_hisse"]))

if not FAKTOR_MODELI and durum.get("agirlik_kaynagi") == "pencere":
    st.info("Hiçbir değişken 7 testin tamamını geçemedi. Sinyaller bu yüzden backtest'in her "
            "pencerede kullandığı yöntemle, hold-out öncesi son 3 yıllık eğitim penceresinde "
            "seçilen değişkenlerle üretiliyor. Geçmiş performans tablosu bu yöntemin sonucudur.")

if not FAKTOR_MODELI and not servis.ORNEK_MOD and durum.get("aktif_degisken_sayisi", 0) == 0:
    st.subheader("Neden her hisse BEKLE?")
    st.markdown(
        "Değerlendirme motoru hiçbir değişkeni 7 testin tamamından geçiremedi. MESA kanıtlanmamış "
        "bir değişkenle sinyal üretmez: **emin olmadığında susar.** Bu bir hata değil, tasarım "
        "ilkesidir (bkz. Değişken Karneleri sayfası)."
    )
    golge = servis.golge_skorlari()
    if not golge.empty:
        st.markdown(
            "**Gölge mod (sinyal DEĞİLDİR):** Test 1, 2, 3 ve 6'yı geçen ama sinyale alınmayan "
            "adaylar 6 ay boyunca ayrı izlenir. Pozitif gölge skor, adayların o hisseyi diğerlerine "
            "göre olumlu gördüğü anlamına gelir. Karar için kullanılmaz."
        )
        g = golge.sort_values("golge_skor", ascending=False)[["kod", "golge_skor"]]
        st.bar_chart(g.set_index("kod")["golge_skor"], horizontal=True, height=420)
        karneler = [k for k in servis.karneler() if getattr(k, "golge", False)]
        bozuk = [okunur_ad(k.degisken_id) for k in karneler if getattr(k, "bozulma", False)]
        if bozuk:
            st.warning("Gölge adaylardan " + ", ".join(bozuk) + " son 1 yılda bozulma gösteriyor "
                       "(son IC, uzun dönem IC'nin yönünü veya gücünü kaybetti).")

st.caption(YASAL_UYARI)
