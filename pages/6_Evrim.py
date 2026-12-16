"""Evrim: kendini gelistiren MESA'nin sampiyonu, adaylari, yarislari ve olcut agirliklari. SORUMLU: A."""

import pandas as pd
import streamlit as st

from mesa import YASAL_UYARI, yayin

KARAR_IKON = {"sampiyon": "🏆", "golge": "👻", "degerlendirilemedi": "⚠️"}
OLAY_METNI = {"yeni_sampiyon": "🏆 Yeni şampiyon", "geri_alma": "↩️ Geri alındı",
              "yaris_kazanildi": "✅ Yarış kazanıldı", "degisiklik_yok": "— Değişiklik yok"}

st.title("Evrim: kendini geliştiren MESA")
st.info("Canlı sinyaller artık aylık faktör modelinden geliyor (Pano ve Backtest sayfaları). "
        "Evrim döngüsü eski günlük modeli denemeye devam ediyor; sonuçları karşılaştırma içindir.")
st.caption("Her hafta şampiyon sürümden 10 aday üretilir ve hold-out öncesi geçmişte sınanır. Kârlı "
           "ve bileşik ölçütte daha iyi olan hemen şampiyon olur, eskisiyle 1 hafta yeni günlerde "
           "gölge yarışa girer; kaybederse otomatik geri dönülür. Kaybeden adaylar silinmez.")

e = yayin.oku_json("evrim.json", None) or {}
if not e:
    st.info("Evrim döngüsü henüz çalışmadı. İlk haftalık döngüden sonra burada görünecek.")
    st.caption(YASAL_UYARI)
    st.stop()

sam = e.get("sampiyon") or {}
m = sam.get("metrikler") or {}
c1, c2, c3, c4 = st.columns(4)
c1.metric("Şampiyon", (sam.get("id") or "taban")[-6:])
c2.metric("Sharpe (geçmiş)", "—" if m.get("sharpe") is None else f"{m['sharpe']:.2f}")
c3.metric("Kâr faktörü", "—" if m.get("kar_faktoru") is None else f"{m['kar_faktoru']:.2f}")
c4.metric("İşlem", m.get("islem_sayisi", "—"))
g = sam.get("genom") or {}
if g.get("aciklama"):
    st.caption(f"Şampiyonun değişikliği: {g['aciklama']}")

y = e.get("yaris")
st.subheader("İleri tarihli yarış (son hakem)")
if y:
    durum = {"suruyor": "sürüyor", "kazandi": "yeni sürüm kazandı", "geri_alindi": "geri alındı",
             "yarida_kaldi": "yeni şampiyon gelince kapandı",
             "kanit_yok": "20 günde yeterli sinyal çıkmadı; geçmiş sınavın kararı geçerli"}.get(y.get("durum"), y.get("durum"))
    st.markdown(f"**{y.get('yeni', '')[-6:]}** (yeni) ile **{y.get('eski', '')[-6:]}** (eski): "
                f"{durum} · {y.get('gun', 0)} gün (en az 5) · sinyalli gün "
                f"{y.get('kanitli_gun', 0)}/3 · skor {y.get('yeni_skor', '—')} / "
                f"{y.get('eski_skor', '—')}")
    if y.get("not"):
        st.info(y["not"])
    st.caption("Skor: AL denen hisselerin ertesi gün getirisi eksi evren ortalaması, gün gün toplam. "
               "Bu tanım sabittir; evrim döngüsü değiştiremez. Hiçbir sürümün AL demediği günler "
               "kanıt sayılmaz: en az 3 sinyalli gün yoksa yarış en fazla 20 güne uzar.")
else:
    st.caption("Şu an süren yarış yok.")

st.subheader("Bu haftanın adayları")
hafta = e.get("son_hafta") or {}
satirlar = []
for t in hafta.get("adaylar", []):
    tm = t.get("metrikler") or {}
    satirlar.append({"Karar": f"{KARAR_IKON.get(t.get('karar'), '')} {t.get('karar')}",
                     "Aday": t["id"][-6:], "Tür": t.get("kaynak"), "Bileşik": t.get("bilesik"),
                     "Sharpe": tm.get("sharpe"), "Kâr faktörü": tm.get("kar_faktoru"),
                     "İsabet": tm.get("isabet"), "İşlem": tm.get("islem_sayisi"),
                     "Yüksek maliyette getiri": tm.get("yuksek_maliyet_getiri"),
                     "Kapı": t.get("neden"), "Değişiklik": t.get("aciklama")})
if satirlar:
    st.dataframe(pd.DataFrame(satirlar), hide_index=True, use_container_width=True)
    st.caption("Kapı: aday hem kârlı olmalı hem de kârı dönemin iki yarısında ve yüksek işlem "
               "maliyetinde (%0,3) sürmeli. 10 adayın en iyisi şans eseri iyi görünebileceği için.")
else:
    st.caption("Bu hafta aday yok.")

sol, sag = st.columns(2)
with sol:
    st.subheader("Ölçüt ağırlıkları")
    st.caption("Hangi ölçünün ileri tarihli sonucu doğru tahmin ettiğine göre her hafta güncellenir.")
    w = e.get("olcut_agirliklari") or {}
    if w:
        st.bar_chart(pd.Series(w, name="ağırlık"), horizontal=True, height=260)
with sag:
    st.subheader("Gölge liderlik (son 20 gün)")
    lider = pd.DataFrame(e.get("ileri_liderlik") or [])
    if lider.empty:
        st.caption("İleri skor için en az bir işlem günü sonrası fiyat gerekir.")
    else:
        lider["genom"] = lider["genom"].str[-6:]
        st.dataframe(lider.rename(columns={"genom": "Sürüm", "skor": "İleri skor", "gun": "Gün"}),
                     hide_index=True, use_container_width=True)

st.subheader("Geçmiş")
gecmis = list(reversed(e.get("gecmis") or []))
if gecmis:
    st.dataframe(pd.DataFrame([{"Tarih": o.get("tarih"), "Olay": OLAY_METNI.get(o.get("olay"),
                                                                                  o.get("olay")),
                                "Yeni": (o.get("yeni") or "")[-6:], "Eski": (o.get("eski") or "")[-6:],
                                "Ayrıntı": o.get("aciklama") or ""} for o in gecmis]),
                 hide_index=True, use_container_width=True)

with st.expander(f"Popülasyon ({len(e.get('populasyon') or [])} sürüm)"):
    st.dataframe(pd.DataFrame(e.get("populasyon") or []), hide_index=True, use_container_width=True)

st.caption(YASAL_UYARI)
