"""MESA v2 (BIST 100): kendi basina ayri uygulama. SORUMLU: A (motor), D (arayuz).

Calistir (depo kokunden): streamlit run v2/app.py. Temasi v2/.streamlit/config.toml dosyasindadir;
kokteki app.py (MESA, 20 hisse) bu uygulamadan habersizdir ve kendi temasini kullanir.

Veri: mesa/bist100.py gunde uc kez "veri-bist100" dalina yazar; bu sayfa yalniz okur. Pilot modelin
sayfalarindan (Pano, Faktorler, Backtest) bagimsizdir.
"""

import html
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))     # mesa paketi depo kokunde

from mesa import YASAL_UYARI, bist100, gosterge  # noqa: E402
from mesa import bist100_grafik as gr  # noqa: E402
from mesa.ayarlar import ISTANBUL  # noqa: E402
from mesa.gosterge import GRUPLAR, KAYIT  # noqa: E402
from mesa.tipler import Sonuc  # noqa: E402

st.set_page_config(page_title="MESA v2", page_icon="🏛️", layout="wide")

AL = (Sonuc.GUCLU_AL.value, Sonuc.TEMKINLI_AL.value)
BOLUMLER = ["Sinyaller", "Genel bakış", "Tarayıcı", "Hisse", "Kimde, kim alıyor?", "Karşılaştır", "Geçmiş sınavı", "Rehber"]
DILIM = {"sabah": "Sabah", "ogle": "Öğle", "aksam": "Akşam"}
AYLAR = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]


@st.cache_data(ttl=600, show_spinner=False)
def _oku(ad: str):
    d = bist100.oku(ad)
    if d is None:
        raise LookupError(ad)       # hata onbellege girmez: gecici ag kesintisi 10 dakika "veri yok" gostermesin
    return d


def oku(ad: str):
    try:
        return _oku(ad)
    except LookupError:
        return None


def tarih_yaz(t) -> str:
    t = pd.Timestamp(t)
    return f"{t.day} {AYLAR[t.month - 1]}" + (f" {t:%H:%M}" if t.hour or t.minute else "")


def fark(v, hane: int = 2) -> str | None:
    """st.metric yonu yalniz ASCII eksiden anlar; tipografik eksi dususu yesil gosterir."""
    return gr.yuzde(v, hane).replace("−", "-") if v is not None and pd.notna(v) else None


def mumlar(kod: str, dosya: str = "mumlar.parquet") -> pd.DataFrame:
    m = oku(dosya)
    if m is None or m.empty:
        return pd.DataFrame()
    m = m[m["kod"] == kod]
    return m.set_index(pd.DatetimeIndex(m["tarih"], name="tarih"))[bist100.SUTUNLAR].astype(float)


def hisseye_git(kod: str) -> None:
    # Bolum secici cizildikten sonra kendi anahtari degistirilemez: istek bir sonraki kosuda islenir.
    st.session_state["_git"] = kod
    st.rerun()


def secilen(olay, kodlar: list[str], anahtar: str) -> None:
    """Tabloda tiklanan satirin hissesini acar (ayni secim bir kez islenir)."""
    satir = olay.selection.rows
    if not satir or satir[0] >= len(kodlar):
        st.session_state.pop(f"_son_{anahtar}", None)
    elif st.session_state.get(f"_son_{anahtar}") != kodlar[satir[0]]:
        st.session_state[f"_son_{anahtar}"] = kodlar[satir[0]]
        hisseye_git(kodlar[satir[0]])


# ================================================================ gorunus

STIL = """<style>
.block-container{padding-top:1.2rem;max-width:1200px}
.v2-ust{background:linear-gradient(120deg,#1d62c4 0%,#1487b8 60%,#0a9a8c 100%);color:#fff;border-radius:18px;
  padding:1.3rem 1.4rem}
.v2-ust h1{color:#fff;font-size:1.9rem;line-height:1.15;margin:0;padding:0}
.v2-ust p{color:#fff;margin:.35rem 0 0;font-size:.92rem}
.v2-serit{display:flex;gap:.6rem;overflow-x:auto;padding:.1rem 0 .5rem}
.v2-serit div{flex:0 0 auto;background:#fff;border:1px solid #cddbea;border-radius:12px;padding:.5rem .8rem;font-size:.8rem}
.v2-serit b{display:block;font-size:1.02rem}
.v2-sayac{display:grid;grid-template-columns:repeat(4,1fr);gap:.6rem}
.v2-sayac div{border-radius:14px;padding:.7rem .5rem;text-align:center;font-size:.82rem;font-weight:600}
.v2-sayac b{display:block;font-size:1.8rem;line-height:1.1}
.v2-kartlar{display:grid;grid-template-columns:repeat(auto-fill,minmax(165px,1fr));gap:.7rem}
.v2-kart{background:#fff;border:1px solid #cddbea;border-top:5px solid;border-radius:14px;padding:.7rem .8rem;font-size:.8rem;
  color:#12263f;min-width:0}
.v2-kart .kod{font-size:1.1rem;font-weight:700}
.v2-kart .ad{color:#4a5b70;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.v2-kart .karar{display:inline-block;border-radius:99px;padding:.12rem .6rem;margin:.4rem 0;font-weight:700}
.v2-kart .cubuk{background:#e3ecf6;border-radius:9px;height:6px;margin:.3rem 0 .45rem}
.v2-kart .cubuk i{display:block;height:6px;border-radius:9px}
@media(max-width:480px){.v2-sayac{grid-template-columns:repeat(2,1fr)}.v2-kartlar{grid-template-columns:repeat(2,1fr)}}
</style>"""
# karar -> (yazi rengi, zemin)
KARAR_RENK = {
    Sonuc.GUCLU_AL.value: ("#ffffff", "#0a7d57"),
    Sonuc.TEMKINLI_AL.value: ("#0a6b4b", "#ddf3ea"),
    Sonuc.BEKLE.value: ("#3d4f66", "#e3ecf6"),
    Sonuc.SAT.value: ("#a01c50", "#fbe6ef"),
}


def ust_bant(alt_satir: str) -> None:
    st.html(f'{STIL}<div class="v2-ust"><h1>MESA v2</h1><p><b>BIST 100 sinyal merkezi</b></p>'
            f'<p>{html.escape(alt_satir)}</p></div>')


def piyasa_seridi(meta: dict) -> None:
    parca = []
    for k in (meta.get("piyasa") or [])[:8]:
        renk = gr.YUKARI if (k["g1"] or 0) >= 0 else gr.ASAGI
        parca.append(f'<div>{html.escape(k["ad"])}<b>{gr.sayi(k["son"], 0 if k["son"] >= 5000 else 2)}</b>'
                     f'<span style="color:{renk}">{gr.yuzde(k["g1"], 2)}</span></div>')
    if parca:
        st.html(f'<div class="v2-serit">{"".join(parca)}</div>')


# ================================================================ sinyaller

def gerekce(satir: pd.Series) -> str:
    """Karari en cok destekleyen iki degisken grubu (grup puani 0-100, 50 = orta)."""
    g = satir[[f"g_{x}" for x in GRUPLAR]].astype(float).dropna().sort_values()
    if g.empty:
        return ""
    # risk grubunda yuksek puan dusuk risk demektir; "Güçlü: Risk" ters anlasilir
    zayif = ["Yüksek risk" if x == "g_risk" else GRUPLAR[x[2:]] for x in g.index]
    guclu = ["Düşük risk" if x == "g_risk" else GRUPLAR[x[2:]] for x in g.index[::-1]]
    if satir["karar"] in AL:
        return "Güçlü: " + ", ".join(guclu[:2])
    if satir["karar"] == Sonuc.SAT.value:
        return "Zayıf: " + ", ".join(zayif[:2])
    return f"Güçlü: {guclu[0]} · Zayıf: {zayif[0]}"


def sinyal_karti(kod: str, h: pd.Series) -> str:
    yazi, zemin = KARAR_RENK.get(h["karar"], KARAR_RENK[Sonuc.BEKLE.value])
    serit = zemin if h["karar"] == Sonuc.GUCLU_AL.value else yazi
    g1 = h["getiri_1g"]
    renk = gr.YUKARI if pd.notna(g1) and g1 >= 0 else gr.ASAGI
    puan = float(h["puan"])
    return (f'<div class="v2-kart" style="border-top-color:{serit}"><div class="kod">{html.escape(kod)}</div>'
            f'<div class="ad">{html.escape(str(h["ad"]))}</div>'
            f'<span class="karar" style="color:{yazi};background:{zemin}">{html.escape(gr.karar_metni(h["karar"]))}</span>'
            f'<div>{gr.sayi(h["fiyat"])} TL <span style="color:{renk}">{gr.yuzde(g1, 2) if pd.notna(g1) else ""}</span></div>'
            f'<div>Puan {puan:.0f}</div><div class="cubuk"><i style="width:{puan:.0f}%;background:{serit}"></i></div>'
            f'<div>{html.escape(gerekce(h))}</div></div>')


def sinyaller(t: pd.DataFrame, meta: dict) -> None:
    p = t.dropna(subset=["puan"]).sort_values("puan", ascending=False)
    sayi = p["karar"].value_counts()
    st.subheader(f"{len(p)} hissenin bugünkü sinyali")
    st.html('<div class="v2-sayac">' + "".join(
        f'<div style="color:{y};background:{z}"><b>{int(sayi.get(k, 0))}</b>{html.escape(k)}</div>'
        for k, (y, z) in KARAR_RENK.items()) + "</div>")
    secenek = {"AL": AL, "SAT": (Sonuc.SAT.value,), "BEKLE": (Sonuc.BEKLE.value,), "Hepsi": tuple(sayi.index)}
    sec = st.segmented_control("Sinyal", list(secenek), default="AL", key="sinyal", label_visibility="collapsed") or "AL"
    d = p[p["karar"].isin(secenek[sec])]
    if sec == "SAT":
        d = d.iloc[::-1]
    if d.empty:
        st.info("Bugün bu sinyali alan hisse yok.")
        return
    st.html('<div class="v2-kartlar">' + "".join(sinyal_karti(k, h) for k, h in d.iterrows()) + "</div>")
    kod = st.selectbox("Bir hissenin ayrıntısını aç", list(d.index), index=None, placeholder="Hisse seç",
                       format_func=lambda k: f"{k} · {d.at[k, 'ad']}", key="sinyal_hisse")
    if kod:
        hisseye_git(kod)
    st.caption("Sinyal, hisseyi diğer 99 hisseyle karşılaştırır: en yüksek puanlı %10 Güçlü AL, sonraki %10 Temkinli AL, "
               "en düşük %20 SAT / azalt, kalanı BEKLE. Bu yüzden her gün benzer sayıda AL ve SAT çıkar; "
               "AL, fiyatın yükseleceği anlamına gelmez.")


# ================================================================ genel bakis

def kart_satiri(meta: dict) -> None:
    kartlar = meta.get("piyasa") or []
    makro = meta.get("makro") or {}
    ogeler = [(k["ad"], gr.sayi(k["son"], 0 if k["son"] >= 5000 else 2), k["g1"]) for k in kartlar]
    kalan = ogeler[8:]         # ilk sekizi ustteki seritte
    if "politika_faizi" in makro:
        kalan.append(("Politika faizi", "%" + gr.sayi(makro["politika_faizi"]["deger"], 1), None))
    if "tufe" in makro and (pd.Timestamp.now() - pd.Timestamp(makro["tufe"]["tarih"])).days < 120:
        kalan.append((f"Yıllık enflasyon ({makro['tufe']['tarih'][:7]})", "%" + gr.sayi(makro["tufe"]["deger"], 1), None))
    with st.expander("Emtia, dünya piyasaları ve faiz"):
        for i in range(0, len(kalan), 6):
            for kol, (ad, son, d) in zip(st.columns(6), kalan[i:i + 6]):
                kol.metric(ad, son, fark(d))


def liste(t: pd.DataFrame, alan: str, baslik: str, anahtar: str) -> None:
    st.markdown(f"**{baslik}**")
    d = pd.DataFrame({"Hisse": t.index, "Ad": t["ad"], "Fiyat": t["fiyat"].map(gr.sayi),
                      "Gün": t["getiri_1g"].astype(float) * 100,
                      KAYIT[alan].ad if alan in KAYIT else "Puan": [
                          gr.deger(alan, v) if alan in KAYIT else gr.sayi(v, 0) for v in t[alan]]})
    if alan == "getiri_1g":
        d = d.iloc[:, :4]
    olay = st.dataframe(d.style.map(gr.yon_stili, subset=["Gün"]), hide_index=True, width="stretch",
                        height=38 + 35 * len(d), on_select="rerun", selection_mode="single-row", key=anahtar,
                        column_config={"Gün": st.column_config.NumberColumn(format="%+.2f%%")})
    secilen(olay, list(t.index), anahtar)


def genel_bakis(t: pd.DataFrame, meta: dict) -> None:
    kart_satiri(meta)

    n = meta.get("nabiz") or {}
    sol, sag = st.columns([1, 2], gap="large")
    with sol:
        st.subheader("Piyasa nabzı")
        if n:
            st.metric("0 korku · 100 açgözlülük", f"{gr.sayi(n['deger'], 0)} · {n['ad']}")
            b = pd.DataFrame({"Bileşen": list(n["bilesenler"]), "Puan": list(n["bilesenler"].values())})
            st.dataframe(b, hide_index=True, width="stretch", column_config={
                "Bileşen": st.column_config.TextColumn(width="small"),
                "Puan": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f", width="small")})
        st.caption("50 ve 200 gün üstü: ortalamasının üstündeki hisse payı. Endeks eğilimi: BIST 100'ün 125 günlük "
                   "ortalamaya uzaklığı, son bir yıla göre. VIX: küresel korku.")
        y, d = int((t["getiri_1g"] > 0).sum()), int((t["getiri_1g"] < 0).sum())
        st.caption(f"Son günde {y} hisse yükseldi, {d} hisse düştü.")
    with sag:
        st.subheader("Yükseliş ne kadar yaygın?")
        g = oku("genislik.parquet")
        if g is not None and not g.empty:
            st.plotly_chart(gr.genislik_grafigi(g), width="stretch")
            st.caption("Ortalamasının üstündeki hisse payı. Endeks yükselirken bu pay düşüyorsa yükseliş az "
                       "sayıda hisseye dayanıyordur.")

    st.subheader("Isı haritası")
    secenek = {"1 gün": ("getiri_1g", 0.05), "1 hafta": ("getiri_5g", 0.10), "1 ay": ("getiri_1a", 0.20),
               "1 yıl": ("getiri_1y", 1.0), "Puan": ("puan", 30)}
    sec = st.segmented_control("Renk", list(secenek), default="1 gün", key="isi", label_visibility="collapsed") or "1 gün"
    st.plotly_chart(gr.isi_haritasi(t, *secenek[sec]), width="stretch")

    st.subheader("Bugünün sıralaması")
    st.caption("Bir satıra tıklayınca hissenin sayfası açılır.")
    p = t.dropna(subset=["puan"]).sort_values("puan", ascending=False)
    a, b = st.columns(2, gap="large")
    with a:
        liste(p.head(10), "puan", "▲ En yüksek puan", "l_al")
    with b:
        liste(p.tail(10).iloc[::-1], "puan", "▼ En düşük puan", "l_sat")
    olcu = {"Yükselen / düşen": "getiri_1g", "Para girişi / çıkışı": "para_gun_tl",
            "Hacim sıçraması": "hacim_orani", "Yabancı alımı / satımı": "yabanci_1h"}
    olcu = {k: v for k, v in olcu.items() if t[v].notna().sum() >= 20}
    sec = st.segmented_control("Liste", list(olcu), default=next(iter(olcu), None), key="hareket",
                               label_visibility="collapsed")
    if sec:
        alan = olcu[sec]
        s = t.dropna(subset=[alan]).sort_values(alan, ascending=False)
        a, b = st.columns(2, gap="large")
        with a:
            liste(s.head(8), alan, "En yüksek", f"l_ust_{alan}")
        with b:
            liste(s.tail(8).iloc[::-1], alan, "En düşük", f"l_alt_{alan}")
        if alan == "para_gun_tl":
            st.caption("Tahmin: 5 dakikalık mumda fiyat arttıysa o mumun hacmi giriş, düştüyse çıkış sayılır. "
                       "Emir defterinden ölçülmez.")

    st.subheader("Sektörler")
    s = t.groupby("sektor").agg(Hisse=("puan", "size"), Puan=("puan", "mean"), g1=("getiri_1g", "mean"),
                                a1=("getiri_1a", "mean"), y1=("getiri_1y", "mean"), fk=("fk", "median"),
                                AL=("karar", lambda k: int(k.isin(AL).sum()))).sort_values("Puan", ascending=False)
    s[["g1", "a1", "y1"]] *= 100
    s = s.rename(columns={"g1": "1 gün", "a1": "1 ay", "y1": "1 yıl", "fk": "Ortanca F/K", "AL": "AL sayısı"})
    yuz = st.column_config.NumberColumn(format="%+.1f%%")
    st.dataframe(s.rename_axis("Sektör").reset_index().style.map(gr.yon_stili, subset=["1 gün", "1 ay", "1 yıl"]),
                 hide_index=True, width="stretch", height=38 + 35 * len(s), column_config={
        "Puan": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f"), "1 gün": yuz, "1 ay": yuz,
        "1 yıl": yuz, "Ortanca F/K": st.column_config.NumberColumn(format="%.1f")})


# ================================================================ tarayici

HAZIR = {
    "Hepsi": lambda t: t["puan"].notna() | True,
    "AL kararları": lambda t: t["karar"].isin(AL),
    "SAT kararları": lambda t: t["karar"] == Sonuc.SAT.value,
    "Güçlü trend": lambda t: (t["adx"] >= 25) & (t["adx_yon"] > 0) & (t["sma50_200"] > 0) & (t["sma50_fark"] > 0),
    "Zirveye yakın, hacimli": lambda t: (t["zirve_uzaklik"] >= -0.05) & (t["hacim_trend"] > 0),
    "Aşırı satım": lambda t: (t["rsi14"] <= 35) | (t["bollinger_yer"] <= 0.05),
    "Ucuz ve kârlı": lambda t: (t["fk"] <= t["fk"].median()) & (t["roe"] >= t["roe"].median()) & (t["kar_buyume"] > 0),
    "Yabancı alıyor": lambda t: (t["yabanci_1h"] > 0) & (t["yabanci_1a"] > 0),
    "Para girişi": lambda t: (t["para_gun"] > 0.1) & (t["para_5g"] > 0) & (t["cmf20"] > 0),
    "Sakin ve temettülü": lambda t: (t["oynaklik1y"] <= t["oynaklik1y"].median()) & (t["temettu"] >= 0.02),
    "Sıkışma (patlama adayı)": lambda t: t["sikisma"] <= 0.10,
}
VARSAYILAN_SUTUN = ["getiri_1g", "getiri_1a", "getiri_1y", "rsi14", "fk", "pd_dd", "hacim_orani", "yabanci_1h"]


def etiket(ad: str) -> str:
    return f"{KAYIT[ad].ad} · {GRUPLAR[KAYIT[ad].grup]}"


def agirlik_secimi(meta: dict) -> dict[str, float] | None:
    """Kullanicinin kendi agirliklari; degistirmediyse None."""
    asil = {g: int(round(w * 100)) for g, w in meta["agirliklar"].items()}
    with st.expander("Ağırlıkları kendin ayarla"):
        st.caption("Puanın hangi gruba ne kadar baktığını değiştir; sıralama ve kararlar anında yenilenir. "
                   "Yalnız senin ekranını etkiler.")
        for g, w in asil.items():
            st.session_state.setdefault(f"w_{g}", w)
        if st.button("Varsayılana dön"):
            for g, w in asil.items():
                st.session_state[f"w_{g}"] = w
        kol = st.columns(5)
        yeni = {g: kol[i % 5].slider(ad, 0, 50, key=f"w_{g}") for i, (g, ad) in enumerate(GRUPLAR.items())}
    if yeni == asil:
        return None
    if not sum(yeni.values()):
        st.warning("En az bir grubun ağırlığı sıfırdan büyük olmalı; varsayılan ağırlıklar kullanılıyor.")
        return None
    return {g: float(w) for g, w in yeni.items()}


def tarayici(t: pd.DataFrame, meta: dict) -> None:
    ozel = agirlik_secimi(meta)
    t = t.copy()
    if ozel:
        g = t[[f"g_{x}" for x in GRUPLAR]].astype(float)
        g.columns = list(GRUPLAR)
        t["puan"] = bist100.birlestir(g, ozel).round(2)
        t["karar"] = bist100.karar_ver(t["puan"])
        t["puan_degisim"] = np.nan
        st.info("Kendi ağırlıkların kullanılıyor. Kararlar yayınlanan kararlardan farklı olabilir.")

    hazir = st.pills("Hazır tarama", list(HAZIR), default="Hepsi", key="hazir") or "Hepsi"
    a, b, c = st.columns([2, 2, 3])
    ara = a.text_input("Ara", placeholder="Kod ya da şirket adı")
    sektor = b.multiselect("Sektör", sorted(t["sektor"].unique()), placeholder="Tümü")
    sutun = c.multiselect("Sütunlar", list(KAYIT), default=VARSAYILAN_SUTUN, format_func=etiket, key="sutunlar")
    olay_adlari = sorted({o for x in t["olay_listesi"] for o in x})
    a, b = st.columns([3, 4])
    olaylar = a.multiselect("Bugünkü teknik olay", olay_adlari, placeholder="Seç")
    olcut = b.multiselect("Aralık filtresi ekle", [k for k in KAYIT if t[k].notna().sum() > 1 and t[k].nunique() > 1],
                          format_func=etiket, placeholder="120 değişkenden seç")

    m = HAZIR[hazir](t).fillna(False).astype(bool)
    if ara:
        s = ara.strip()
        # Turkce I/i: iki yazimi da kabul et
        adaylar = {s.casefold(), s.replace("I", "ı").replace("İ", "i").casefold()}
        m &= [any(x in k.casefold() or x in ad.replace("I", "ı").replace("İ", "i").casefold() for x in adaylar)
              for k, ad in zip(t.index, t["ad"])]
    if sektor:
        m &= t["sektor"].isin(sektor)
    for o in olaylar:
        m &= [o in x for x in t["olay_listesi"]]
    for k in olcut:
        carpan = 100 if KAYIT[k].bicim == "yuzde" else 1e-6 if KAYIT[k].bicim == "tl" else 1
        s = t[k].astype(float) * carpan
        lo, hi = float(np.floor(s.min() * 100) / 100), float(np.ceil(s.max() * 100) / 100)
        birim = " (%)" if carpan == 100 else " (mn TL)" if carpan == 1e-6 else ""
        r = st.slider(KAYIT[k].ad + birim, lo, hi, (lo, hi), key=f"f_{k}", help=KAYIT[k].aciklama)
        m &= s.between(*r)

    d = t[m].sort_values("puan", ascending=False)
    if d.empty:
        st.info("Bu koşullara uyan hisse yok. Filtrelerden birini gevşet.")
        return
    tablo = pd.DataFrame({"Hisse": d.index, "Karar": d["karar"].map(gr.karar_metni), "Puan": d["puan"].astype(float),
                          "Δ": d["puan_degisim"].astype(float), "Ad": d["ad"], "Sektör": d["sektor"],
                          "Fiyat": d["fiyat"].astype(float)}, index=d.index)
    if tablo["Δ"].isna().all():         # ilk gun ya da kendi agirligi: karsilastirilacak onceki puan yok
        tablo = tablo.drop(columns="Δ")
    ayar = {"Karar": st.column_config.TextColumn(width=125),
            "Puan": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f"),
            "Δ": st.column_config.NumberColumn(format="%+.1f", help="Önceki işlem gününe göre puan değişimi"),
            "Fiyat": st.column_config.NumberColumn(format="%.2f"), "Hisse": st.column_config.TextColumn(pinned=True)}
    renkli = []
    for k in sutun:
        v, ad = KAYIT[k], KAYIT[k].ad
        s = d[k].astype(float)
        if v.bicim == "yuzde":
            s, bicim = s * 100, "%.1f%%"
            if v.grup in ("momentum", "trend", "buyume"):
                bicim = "%+.1f%%"
                renkli.append(ad)
        elif v.bicim == "tl":
            s, ad, bicim = s / 1e6, ad + ", mn TL", "%.0f"
        elif v.bicim == "puan":
            bicim = "%+.2f"
            renkli.append(ad)
        else:
            bicim = "%.0f" if v.bicim in ("adet", "isaret") else "%.1f" if v.bicim == "sayi" else "%.2f"
        tablo[ad], ayar[ad] = s, st.column_config.NumberColumn(format=bicim, help=v.aciklama)
    st.caption(f"{len(d)} hisse. Başlığa tıkla: sırala. Satıra tıkla: hissenin sayfasını aç.")
    olay = st.dataframe(tablo.style.map(gr.karar_stili, subset=["Karar"]).map(gr.yon_stili, subset=[x for x in ("Δ", *renkli) if x in tablo]),
                        hide_index=True, width="stretch", height=min(740, 38 + 35 * len(tablo)), column_config=ayar,
                        on_select="rerun", selection_mode="single-row", key="tarama")
    st.download_button("Bütün değişkenlerle indir (CSV)", file_name=f"bist100_{meta['son_gun']}.csv", mime="text/csv",
                       data=d[["ad", "sektor", "karar", "puan", "fiyat", *KAYIT]].rename(
                           columns={k: v.ad for k, v in KAYIT.items()}).to_csv(sep=";", decimal=",").encode("utf-8-sig"))
    secilen(olay, list(d.index), "tarama")


# ================================================================ hisse

def degisken_tablosu(s: pd.Series, grup: str) -> pd.DataFrame:
    return pd.DataFrame([{"Değişken": d.ad, "Değer": gr.deger(k, s.get(k)),
                          "BIST 100 içinde": s.get(f"q_{k}") if d.yon else None, "Ne anlatır?": d.aciklama}
                         for k, d in KAYIT.items() if d.grup == grup])


def risk_hesabi(kod: str, s: pd.Series, sev: dict) -> None:
    st.caption("Kaybetmeyi göze aldığın tutara göre en fazla kaç lot alınabileceğini hesaplar. Zarar-kes "
               "mesafesi hissenin tipik günlük hareketine (ATR) bağlıdır.")
    a, b, c = st.columns(3)
    sermaye = a.number_input("Sermaye (TL)", 1000.0, 1e9, 100000.0, step=10000.0, format="%.0f")
    risk = b.slider("İşlem başına risk (%)", 0.25, 5.0, 1.0, 0.25)
    kat = c.slider("Zarar-kes mesafesi (ATR katı)", 1.0, 4.0, 2.0, 0.5)
    fiyat, atr = float(s["fiyat"]), sev.get("atr")
    if not atr or fiyat - kat * atr <= 0:
        st.info("Bu hisse için ATR hesaplanamadı.")
        return
    lot = int(min(sermaye * risk / 100 / (kat * atr), sermaye / fiyat))
    d = st.columns(4)
    d[0].metric("En fazla lot", gr.sayi(lot, 0))
    d[1].metric("Pozisyon", gr.buyuk(lot * fiyat) + " TL")
    d[2].metric("Zarar-kes", gr.sayi(fiyat - kat * atr), fark(-kat * atr / fiyat, 1))
    d[3].metric("2 kat kazanç seviyesi", gr.sayi(fiyat + 2 * kat * atr), fark(2 * kat * atr / fiyat, 1))


def hisse(t: pd.DataFrame, meta: dict) -> None:
    kodlar = sorted(t.index)
    if st.session_state.get("kod") not in kodlar:
        istek = str(st.query_params.get("hisse", "")).upper()
        en_iyi = t["puan"].astype(float).idxmax() if t["puan"].notna().any() else kodlar[0]
        st.session_state["kod"] = istek if istek in kodlar else en_iyi
    kod = st.selectbox("Hisse", kodlar, key="kod", format_func=lambda k: f"{k} · {t.at[k, 'ad']}")
    st.query_params["hisse"] = kod
    s = t.loc[kod]
    sev = json.loads(s["seviyeler"]) if isinstance(s["seviyeler"], str) else {}
    df = mumlar(kod)

    k = st.columns([1.2, 0.8, 0.9, 0.9, 1.2, 1.4])
    k[0].metric("Fiyat (TL)", gr.sayi(s["fiyat"]), fark(s["getiri_1g"]))
    k[1].metric("Puan", gr.sayi(s["puan"], 0), gr.sayi(s["puan_degisim"], 1, True).replace("−", "-") if pd.notna(s["puan_degisim"]) else None)
    k[2].metric("F/K", gr.deger("fk", s["fk"]))
    k[3].metric("PD/DD", gr.deger("pd_dd", s["pd_dd"]))
    k[4].metric("Yabancı payı", gr.deger("yabanci_oran", s["yabanci_oran"]),
                gr.deger("yabanci_1h", s["yabanci_1h"]).replace("−", "-") + " / hf" if pd.notna(s["yabanci_1h"]) else None)
    k[5].metric("Net para akışı", gr.buyuk(s["para_gun_tl"], True), help="Bugün, TL, 5 dakikalık mumlardan tahmin")
    renk = gr.KARAR_RENK.get(s["karar"], gr.NOTR)
    st.markdown(f"<span style='color:{renk};font-weight:700;font-size:1.25rem'>{gr.karar_metni(s['karar'])}</span>"
                f" &nbsp; {s['sektor']}", unsafe_allow_html=True)
    if s["olay_listesi"]:
        st.markdown("**Son günün teknik olayları:** " + " · ".join(s["olay_listesi"]))

    if df.empty:
        st.info("Bu hissenin fiyat grafiği henüz yayınlanmadı.")
    else:
        a, b, c = st.columns([2.3, 2, 2])
        sure = {"1 ay": 22, "3 ay": 63, "6 ay": 126, "1 yıl": 252, "Hepsi": len(df)}
        gun = sure[a.segmented_control("Süre", list(sure), default="6 ay", key="sure") or "6 ay"]
        kat = b.multiselect("Grafiğin üstüne", gr.KATMANLAR, default=["SMA 20", "SMA 50"], key="katman")
        pan = c.multiselect("Alt göstergeler", gr.PANELLER, default=["Hacim", "RSI"], key="panel", max_selections=4)
        st.plotly_chart(gr.mum_grafigi(df, kat, pan, gun, sev), width="stretch")

    sekme = st.tabs(["Puanın nedeni", "Bütün değişkenler", "Gün içi ve hacim", "Kimde?", "Bilanço", "Haberler",
                     "Risk hesabı", "Puan geçmişi"])
    with sekme[0]:
        g = gr.grup_tablosu(s, meta["agirliklar"]).dropna(subset=["Puan"])
        a, b = st.columns(2, gap="large")
        with a:
            st.markdown("**Grup puanları** (50 = BIST 100 ortası)")
            if len(g):
                st.plotly_chart(gr.yatay_cubuk([f"{x} (ağırlık %{w * 100:.0f})" for x, w in zip(g["Grup"], g["Ağırlık"])],
                                               g["Puan"], [gr.sayi(v, 0) for v in g["Puan"]], 50, aralik=(0, 108)),
                                width="stretch")
        with b:
            q = s[[c for c in t if c.startswith("q_")]].dropna().astype(float).sort_values()
            for baslik, dilim in (("Puanı en çok yükselten", q.tail(6).iloc[::-1]), ("Puanı en çok düşüren", q.head(6))):
                st.markdown(f"**{baslik}**")
                st.dataframe(pd.DataFrame([{"Değişken": KAYIT[x[2:]].ad, "Değer": gr.deger(x[2:], s[x[2:]]), "Sıra": v}
                                           for x, v in dilim.items()]), hide_index=True, width="stretch", column_config={
                    "Sıra": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f",
                                                            help="100: BIST 100 içinde en iyi")})
    with sekme[1]:
        st.caption("Sıra 100 ise hisse o değişkende BIST 100'ün en iyisidir. Sırası boş olanlar bilgi amaçlıdır, "
                   "puana girmez.")
        for grup, ad in GRUPLAR.items():
            d = degisken_tablosu(s, grup)
            with st.expander(f"{ad} · {len(d)} değişken · puan {gr.sayi(s.get(f'g_{grup}'), 0)}", expanded=grup == "trend"):
                st.dataframe(d, hide_index=True, width="stretch", height=38 + 35 * len(d), column_config={
                    "BIST 100 içinde": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f")})
    with sekme[2]:
        gi = mumlar(kod, "gunici.parquet")
        a, b = st.columns(2, gap="large")
        with a:
            st.markdown("**Son seans, 5 dakikalık**")
            if gi.empty:
                st.info("Gün içi veri yok.")
            else:
                st.plotly_chart(gr.gunici_grafigi(gi), width="stretch")
                st.caption(f"{tarih_yaz(gi.index[-1])} itibarıyla, en az 15 dakika gecikmeli.")
        with b:
            st.markdown("**Hacim hangi fiyatta toplandı?** (son 60 gün)")
            if not df.empty:
                p, poc = gr.hacim_profili(df.tail(60))
                if len(p):
                    st.plotly_chart(gr.profil_grafigi(p, poc, float(s["fiyat"])), width="stretch")
                    st.caption(f"En çok işlem {gr.sayi(poc)} TL civarında. Günlük mumlardan yaklaşık hesap.")
        if sev:
            ad = {"direnc2": "Direnç 2", "direnc1": "Direnç 1", "pivot": "Pivot", "destek1": "Destek 1", "destek2": "Destek 2",
                  "zirve20": "20 gün zirvesi", "dip20": "20 gün dibi", "zirve60": "60 gün zirvesi", "dip60": "60 gün dibi"}
            sv = sorted(((ad[x], v) for x, v in sev.items() if x in ad), key=lambda x: -x[1])
            st.dataframe(pd.DataFrame([{"Seviye": a_, "Fiyat": gr.sayi(v), "Uzaklık": gr.yuzde(v / s["fiyat"] - 1)}
                                       for a_, v in sv]), hide_index=True, width="stretch")
    with sekme[3]:
        kimde(kod, s)
    with sekme[4]:
        b = oku("bilanco.parquet")
        b = b[b["kod"] == kod] if b is not None and not b.empty else pd.DataFrame()
        if b.empty:
            st.info("Bu hissenin mali tablosu ücretsiz kaynakta bulunamadı.")
        else:
            banka = s["sektor"] == "Bankacılık"
            kol = st.columns(2, gap="large")
            for i, (alan, ad) in enumerate((("satis_ttm", "Faiz gelirleri" if banka else "Satışlar"),
                                            ("faaliyet_kari_ttm", "Net faiz geliri" if banka else "Faaliyet kârı"),
                                            ("net_kar_ttm", "Net kâr"), ("ozkaynak", "Özkaynak"))):
                if b[alan].notna().any():
                    kol[i % 2].plotly_chart(gr.bilanco_grafigi(b, alan, ad + (", son 12 ay" if alan != "ozkaynak" else "")),
                                            width="stretch", key=f"b_{alan}")
            st.caption("Kaynak: İş Yatırım mali tabloları. 2023'ten itibaren enflasyon muhasebesi uygulandığı için "
                       "önceki dönemlerle kıyas yanıltıcı olabilir.")
    with sekme[5]:
        haberler(kod)
    with sekme[6]:
        risk_hesabi(kod, s, sev)
    with sekme[7]:
        p = oku("puan_gecmisi.parquet")
        p = p[p["kod"] == kod].dropna(subset=["puan"]) if p is not None else pd.DataFrame()
        if len(p) < 2:
            st.info("Puan geçmişi bu sayfa yayına girdiği gün başlar ve her işlem günü bir nokta eklenir. "
                    "Geriye dönük doldurulmaz.")
        else:
            st.plotly_chart(gr.cizgi_grafigi(p.set_index(pd.to_datetime(p["tarih"]))["puan"], "Puan", ".0f"), width="stretch")


def haberler(kod: str | None = None, adet: int = 25) -> None:
    h = oku("haberler.parquet")
    if h is None or h.empty:
        st.info("Haber henüz toplanmadı.")
        return
    h = h[h["ilgili"].astype(bool)]
    h = h[h["kod"] == kod] if kod else h
    if h.empty:
        st.info("Son 10 günde bu hisseyle ilgili haber bulunamadı.")
        return
    ton = h["yon"].astype(float).map(lambda y: "▲ olumlu" if y > 0.15 else "▼ olumsuz" if y < -0.15 else "■ nötr")
    d = pd.DataFrame({"Zaman": pd.to_datetime(h["zaman"], utc=True).dt.tz_convert(ISTANBUL).map(tarih_yaz), "Ton": ton,
                      "Başlık": h["baslik"], "Kaynak": h["kaynak"], "Bağlantı": h["url"]}).head(adet)
    st.dataframe(d, hide_index=True, width="stretch",
                 column_config={"Bağlantı": st.column_config.LinkColumn(display_text="aç", width="small"),
                                "Başlık": st.column_config.TextColumn(width="large")})
    st.caption("Tonu yapay zekâ ya da sözlük belirler; hatalı olabilir.")


# ================================================================ kimde, kim aliyor

def kimde(kod: str, s: pd.Series) -> None:
    sahip = oku("sahiplik.json") or {}
    ort = (sahip.get("ortaklar") or {}).get(kod) or []
    a, b = st.columns(2, gap="large")
    with a:
        st.markdown("**Ortaklık yapısı**")
        if ort:
            st.plotly_chart(gr.ortak_grafigi(ort), width="stretch", key=f"ortak_{kod}")
        else:
            st.info("Ortaklık yapısı bu hisse için okunamadı.")
    with b:
        st.markdown("**Yabancı payı**")
        for kol, (ad, alan) in zip(st.columns(3), (("Bugün", "yabanci_oran"), ("1 hafta", "yabanci_1h"), ("1 ay", "yabanci_1a"))):
            kol.metric(ad, gr.deger(alan, s[alan]))
        g = (sahip.get("gecmis") or {}).get(kod) or {}
        if len(g) >= 2:
            seri = pd.Series(g).astype(float)
            seri.index = pd.to_datetime(seri.index)
            st.plotly_chart(gr.cizgi_grafigi(seri, "Yabancı payı", ".1%"), width="stretch", key=f"yab_{kod}")
        else:
            st.caption("Günlük yabancı payı grafiği, veri biriktikçe burada görünecek.")
    st.markdown("**KAP bildirimleri** (son 30 gün)")
    kap_tablosu([{**x, "kod": kod} for x in (sahip.get("kap") or {}).get(kod, [])], tek=True)


KAP_AD = {"geri_alim": "Şirket kendi payını alıyor", "islem": "Ortak / yönetici işlemi", "diger": "Diğer"}


def kap_tablosu(satirlar: list[dict], tek: bool = False) -> None:
    if not satirlar:
        st.info("Bildirim bulunamadı.")
        return
    d = pd.DataFrame(sorted(satirlar, key=lambda x: x["zaman"], reverse=True)[:60])
    d = pd.DataFrame({"Zaman": d["zaman"].map(tarih_yaz), "Hisse": d["kod"], "Tür": d["tur"].map(KAP_AD),
                      "Başlık": d["baslik"], "Bildirim": d["url"]})
    st.dataframe(d.drop(columns="Hisse") if tek else d, hide_index=True, width="stretch",
                 column_config={"Bildirim": st.column_config.LinkColumn(display_text="KAP'ta aç", width="small")})


def kimde_sayfasi(t: pd.DataFrame, meta: dict) -> None:
    sahip = oku("sahiplik.json") or {}
    if t["yabanci_1h"].notna().sum() >= 20:
        st.subheader("Yabancılar neyi alıyor, neyi satıyor?")
        st.caption(f"Yabancı payındaki değişim, yüzde puan. Veri tarihi: {tarih_yaz(meta.get('sahiplik_tarihi') or meta['son_gun'])}.")
        d = st.segmented_control("Dönem", ["1 hafta", "1 ay"], default="1 hafta", key="yab_donem",
                                 label_visibility="collapsed") or "1 hafta"
        alan = "yabanci_1h" if d == "1 hafta" else "yabanci_1a"
        s = t.dropna(subset=[alan]).sort_values(alan, ascending=False)
        a, b = st.columns(2, gap="large")
        for kol, x, ad in ((a, s.head(12), "Payı en çok artan"), (b, s.tail(12).iloc[::-1], "Payı en çok azalan")):
            kol.markdown(f"**{ad}**")
            kol.plotly_chart(gr.yatay_cubuk(x.index, x[alan], [gr.sayi(v, 2, True) for v in x[alan]]), width="stretch",
                             key=f"yab_{ad}")
    else:
        st.info("Yabancı payı verisi son güncellemede alınamadı.")
    st.subheader("Şirketler ve ortaklar ne yapıyor?")
    st.caption("KAP'a son 30 günde bildirilen pay geri alımları ile ortak ve yönetici alım satımları.")
    kap_tablosu([{**x, "kod": k} for k, v in (sahip.get("kap") or {}).items() if k in t.index
                 for x in v if x["tur"] != "diger"])
    ort = {k: v for k, v in (sahip.get("ortaklar") or {}).items() if k in t.index}
    if ort:
        st.subheader("Ortak ara")
        ara = st.text_input("Kişi, holding ya da fon adı", placeholder="Örneğin Koç, Sabancı, Varlık Fonu")
        satir = [{"Hisse": k, "Ad": t.at[k, "ad"], "Ortak": o["ad"], "Pay": o["pay"] * 100} for k, v in ort.items() for o in v
                 if o["ad"].casefold() != "diğer"]
        d = pd.DataFrame(satir).sort_values("Pay", ascending=False)
        if ara:
            sade = _sade(ara)
            d = d[d["Ortak"].map(lambda x: sade in _sade(x))]
        if d.empty:
            st.info("Bu adla eşleşen ortak bulunamadı.")
        else:
            st.dataframe(d, hide_index=True, width="stretch", height=min(420, 38 + 35 * len(d)),
                         column_config={"Pay": st.column_config.NumberColumn(format="%.1f%%")})
    st.info("Aracı kurum dağılımı (hangi kurum aldı, hangisi sattı), hesap bazlı takas ve emir defteri burada yok. "
            "Bunlar Borsa İstanbul ve MKK'nin lisanslı verisi; ücretsiz ve izinli bir kaynağı bulunmuyor.")


def _sade(x: str) -> str:
    return x.replace("I", "ı").replace("İ", "i").casefold().translate(str.maketrans("ışğüöçâ", "isguoca"))


# ================================================================ karsilastir

def karsilastir(t: pd.DataFrame, meta: dict) -> None:
    p = t["puan"].astype(float).sort_values(ascending=False)
    sec = st.multiselect("En çok 4 hisse", sorted(t.index), default=list(p.index[:3]), max_selections=4,
                         format_func=lambda k: f"{k} · {t.at[k, 'ad']}", key="kiyas")
    if len(sec) < 2:
        st.info("Karşılaştırmak için en az iki hisse seç.")
        return
    sure = {"1 ay": 22, "3 ay": 63, "6 ay": 126, "1 yıl": 252}
    gun = sure[st.segmented_control("Süre", list(sure), default="6 ay", key="kiyas_sure") or "6 ay"]
    k = pd.DataFrame({x: mumlar(x)["kapanis"] for x in sec if not mumlar(x).empty})
    piy = oku("piyasa.parquet")
    if piy is not None and "XU100" in piy and not k.empty:
        k["XU100"] = piy.set_index(pd.DatetimeIndex(piy["tarih"]))["XU100"].reindex(k.index)
    if not k.empty:
        st.markdown("**Aynı günde 100 TL yatırılsaydı**")
        st.plotly_chart(gr.goreli_grafik(k.tail(gun), {"XU100": "BIST 100"}), width="stretch")
    a, b = st.columns([3, 2], gap="large")
    with a:
        st.markdown("**Grup puanları**")
        d = pd.DataFrame({x: [t.at[x, f"g_{g}"] for g in GRUPLAR] for x in sec}, index=list(GRUPLAR.values()), dtype=float)
        d.loc["Genel puan"] = [t.at[x, "puan"] for x in sec]
        st.dataframe(d.rename_axis("Grup").reset_index(), hide_index=True, width="stretch", height=38 + 35 * len(d), column_config={
            x: st.column_config.ProgressColumn(min_value=0, max_value=100, format="%.0f", width="small") for x in sec})
    with b:
        st.markdown("**Birlikte mi hareket ediyorlar?**")
        r = k[[x for x in sec if x in k]].pct_change(fill_method=None).tail(252).corr()
        st.plotly_chart(gr.korelasyon_haritasi(r), width="stretch")
        st.caption("Son 1 yılın günlük getirileri. 1: hep birlikte, 0: ilişkisiz.")
    grup = st.selectbox("Değişken grubu", list(GRUPLAR), format_func=GRUPLAR.get, index=list(GRUPLAR).index("deger"))
    st.dataframe(pd.DataFrame([{"Değişken": v.ad, **{x: gr.deger(kk, t.at[x, kk]) for x in sec}}
                               for kk, v in KAYIT.items() if v.grup == grup]), hide_index=True, width="stretch")


# ================================================================ sinav ve rehber

def sinav_sayfasi(meta: dict) -> None:
    r, aylik = oku("sinav.json") or {}, oku("sinav_aylik.parquet")
    if not r or aylik is None or aylik.empty:
        st.info("Geçmiş sınavı ilk akşam güncellemesinden sonra görünür.")
        return
    o = r["ozet"]
    st.markdown("Her ayın başında hisseler o günkü bilgiyle puanlandı, en yüksek %20 bir ay tutuldu. İşlem maliyeti "
                f"yön başına %{gr.sayi(r['maliyet'] * 100, 1)}.")
    k = st.columns(4)
    for kol, (ad, a) in zip(k, (("AL sepeti", "al"), ("Tüm hisseler (eşit)", "evren"), ("BIST 100", "xu100"), ("Dolar", "usd"))):
        kol.metric(f"{ad}, yıllık", gr.yuzde(o["yillik"][a]))
    st.plotly_chart(gr.sinav_grafigi(aylik), width="stretch")
    f, tt = o["evrene_gore_yillik_fazla"], o.get("fazla_getiri_t") or 0
    st.markdown(f"AL sepeti, bütün hisseleri eşit almaya göre yılda **{gr.sayi(f * 100, 1, True)} puan** fark yaptı "
                f"(t = {gr.sayi(tt)}). " + ("Bu fark istatistiksel olarak anlamlı." if abs(tt) >= 2 else
                                            "Bu fark istatistiksel olarak **anlamlı değil**; şansla açıklanabilir."))
    st.warning("Sonuç iyimserdir: sınavda **bugünkü** BIST 100 listesi kullanıldı. Bu şirketler endekse büyüdükleri "
               "için girdi; geçmişte batan ya da endeksten düşenler listede yok (hayatta kalma yanlılığı). BIST 100 ile "
               "kıyas bu yüzden yanıltıcıdır; ucuz görünüp batan şirketler listede olmadığı için eşit sepete göre fark da "
               f"şişmiş olabilir. Dönem: {o['bas']} – {o['bit']}; son dönem pilot modelin kilitli testi için ayrıldı. "
               "Haber, analist, sahiplik ve gün içi değişkenlerin geçmişi olmadığı için sınava girmedi.")
    st.subheader("Hangi değişken gerçekten işe yaramış?")
    d = pd.DataFrame(r["degiskenler"])
    ikon = {"destekleniyor": "✅ destekleniyor", "ters yönde": "↩ ters yönde", "kanıt yok": "– kanıt yok"}
    st.dataframe(pd.DataFrame({
        "Değişken": d["degisken"].map(lambda x: KAYIT[x].ad if x in KAYIT else x),
        "Grup": d["degisken"].map(lambda x: GRUPLAR[KAYIT[x].grup] if x in KAYIT else ""), "Sonuç": d["karar"].map(ikon),
        "İlişki": d["ort_ic"], "t": d["t"], "q": d["q"], "İsabetli ay": d["isabet"] * 100, "Ay": d["ay"]}),
        hide_index=True, width="stretch", height=520, column_config={
            "İlişki": st.column_config.NumberColumn(format="%.3f", help="Değişkenin sırası ile sonraki ay getirisinin sırası arasındaki ortalama korelasyon"),
            "t": st.column_config.NumberColumn(format="%.2f"),
            "q": st.column_config.NumberColumn(format="%.3f", help="Çok sayıda değişken birlikte denendiği için düzeltilmiş p değeri"),
            "İsabetli ay": st.column_config.NumberColumn(format="%.0f%%")})
    say = d["karar"].value_counts()
    st.caption(f"{len(d)} değişkenin {say.get('destekleniyor', 0)} tanesi destekleniyor, {say.get('ters yönde', 0)} tanesi "
               "beklenenin tersine çalışmış. Yönler ve ağırlıklar bu tabloya bakılarak değiştirilmedi.")


def rehber(meta: dict) -> None:
    st.markdown(
        "#### Puan nasıl hesaplanır?\n"
        f"1. {len(KAYIT)} değişken hesaplanır; {len(gosterge.PUANLANAN)} tanesi puana girer, diğerleri bilgi içindir.\n"
        "2. Her değişkende hisseler BIST 100 içinde sıralanır (0–100). Değer ölçülerinde finans şirketleri ayrı sıralanır.\n"
        "3. Aynı gruptakilerin ortalaması grup puanını verir; grup puanları sabit ağırlıklarla birleşir.\n"
        "4. En üstteki %10 **Güçlü AL**, sonraki %10 **Temkinli AL**, en alttaki %20 **SAT / azalt**, kalanı **BEKLE** olur.\n\n"
        "Karar görelidir: piyasa düşerken de hep bir ilk %20 vardır. VIX, endeks ya da dolar şokunda sistem kendini kapatır.")
    st.dataframe(pd.DataFrame([{"Grup": ad, "Ağırlık": meta["agirliklar"].get(g, 0) * 100,
                                "Değişken": sum(d.grup == g for d in KAYIT.values()),
                                "Puana giren": sum(d.grup == g and d.yon != 0 for d in KAYIT.values())}
                               for g, ad in GRUPLAR.items()]), hide_index=True, width="stretch",
                 column_config={"Ağırlık": st.column_config.NumberColumn(format="%.0f%%")})
    st.markdown("#### Güncelleme")
    dl = meta.get("dilimler") or {}
    st.dataframe(pd.DataFrame([{"Güncelleme": DILIM[a], "En erken": saat, "Son yayın": tarih_yaz(dl[a]) if a in dl else "henüz yok",
                                "Ne yenilenir?": "Fiyat, gösterge, haber, yabancı payı" + (
                                    ", bilanço, analist, ortaklık ve KAP" if a == "aksam" else "")}
                               for a, saat in bist100.ayar()["guncellemeler"].items()]), hide_index=True, width="stretch")
    for u in meta.get("uyarilar") or []:
        st.warning(u)
    st.caption("GitHub'ın ücretsiz zamanlayıcısı güncellemeyi geciktirebilir; kaçan güncelleme sonraki denemede yapılır. "
               "Fiyatlar en az 15 dakika gecikmelidir.")
    st.markdown("#### Kaynaklar\n"
                "Fiyat, hacim ve analist verisi: Yahoo Finance. Mali tablolar, yabancı payı ve ortaklık yapısı: İş Yatırım. "
                "Bildirimler: KAP. Haber: Google News. Faiz ve enflasyon: TCMB EVDS. Endeks listesi: Borsa İstanbul.")
    with st.expander("Bütün değişkenler"):
        st.dataframe(pd.DataFrame([{"Değişken": d.ad, "Grup": GRUPLAR[d.grup],
                                    "Puandaki yönü": {1: "yüksek iyi", -1: "düşük iyi", 0: "bilgi"}[d.yon],
                                    "Verisi olan hisse": (meta.get("doluluk") or {}).get(k), "Açıklama": d.aciklama}
                                   for k, d in KAYIT.items()]), hide_index=True, width="stretch", height=520)


# ================================================================ sayfa

def sayfa() -> None:
    meta, t = oku("meta.json"), oku("tablo.parquet")
    if not meta or t is None or t.empty:
        ust_bant("Veri bekleniyor")
        st.info("BIST 100 verisi henüz yayınlanmadı. İlk güncelleme tamamlanınca sayfa kendiliğinden dolar.")
        return
    t = t.set_index("kod")
    t["olay_listesi"] = [json.loads(x) if isinstance(x, str) else [] for x in t["olaylar"]]

    git = st.session_state.pop("_git", None)
    if git:
        st.session_state["kod"], st.session_state["bolum"] = git, "Hisse"
    elif "bolum" not in st.session_state:
        st.session_state["bolum"] = "Hisse" if st.query_params.get("hisse") else BOLUMLER[0]

    fz = meta.get("fiyat_zamani") or meta["son_gun"]
    gecikme = datetime.now(tz=ISTANBUL) - pd.Timestamp(meta["guncelleme"])
    ust_bant(f"{meta['hisse']} hisse · {len(KAYIT)} değişken · fiyatlar {tarih_yaz(fz)} itibarıyla · "
               f"{DILIM.get(meta['dilim'], '')} güncellemesi {tarih_yaz(pd.Timestamp(meta['guncelleme']).tz_convert(ISTANBUL).tz_localize(None))}")
    piyasa_seridi(meta)
    if gecikme.days >= 4:
        st.warning(f"Veri {gecikme.days} gündür yenilenmedi; aşağıdakiler eski olabilir.")
    if meta.get("rejim"):
        st.error(f"Sistem devre dışı: {meta['rejim']}. Uç olaylarda geçmiş ilişkiler bozulduğu için karar üretilmiyor.")
    if meta.get("yarim_gun"):
        st.info("Seans sürüyor: bugünün mumu ve hacmi henüz tamamlanmadı, kararlar akşam değişebilir.")

    bolum = st.segmented_control("Bölüm", BOLUMLER, key="bolum", label_visibility="collapsed") or BOLUMLER[0]
    {"Sinyaller": sinyaller, "Genel bakış": genel_bakis, "Tarayıcı": tarayici, "Hisse": hisse, "Kimde, kim alıyor?": kimde_sayfasi,
     "Karşılaştır": karsilastir, "Geçmiş sınavı": lambda _, m: sinav_sayfasi(m), "Rehber": lambda _, m: rehber(m)}[bolum](t, meta)

    st.caption("Bu sayfadaki puan, ilk MESA'daki 20 hisselik pilot modelden ayrıdır; aynı hisse için farklı karar çıkabilir. "
               + YASAL_UYARI)


sayfa()
