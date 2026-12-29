"""Faktorler: canli sinyalin neye baktigi, agirliklar ve hipotez sinavi. SORUMLU: A (model), C (faktorler)."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from mesa import YASAL_UYARI, servis, yayin
from mesa.adlar import okunur_ad
from mesa.ayarlar import ayarlar

RENK = {"momentum": "#2563eb", "deger_defter": "#16a34a", "deger_kar": "#84cc16"}
NEDEN = {
    "momentum": "Son bir yılda (son ay hariç) en çok kazanan hisseler bir süre daha kazanmaya devam "
                "etme eğilimindedir.",
    "deger_defter": "Defter değerine göre ucuz hisseler uzun vadede pahalılara göre daha iyi getiri "
                    "verme eğilimindedir. Bankalar kendi aralarında sıralanır.",
    "deger_kar": "Kârına göre ucuz hisseler (F/K'si düşük) aynı nedenle öne çıkar. Bankalar kendi "
                 "aralarında sıralanır.",
}
KARAR_IKON = {"destekleniyor": "✅ destekleniyor", "zayıf destek": "🟡 zayıf destek"}


def agirlik_tablosu(agirlik: dict[str, float]) -> pd.DataFrame:
    toplam = sum(agirlik.values()) or 1.0
    return pd.DataFrame([{"Faktör": okunur_ad(k), "Ağırlık": v / toplam, "Neden": NEDEN.get(k, "")}
                         for k, v in agirlik.items()])


def katki_grafigi(sinyaller) -> go.Figure | None:
    """Bugun her hissenin skorunun faktorlere gore parcalari (yigilmis yatay cubuk)."""
    satirlar = [{"kod": s.kod, "skor": s.ayarli_skor, **{a: v for a, v in s.katkilar}} for s in sinyaller]
    if not satirlar:
        return None
    df = pd.DataFrame(satirlar).sort_values("skor")
    faktorler = [c for c in df.columns if c not in ("kod", "skor")]
    if not faktorler:
        return None
    fig = go.Figure()
    for f in faktorler:
        fig.add_trace(go.Bar(y=df["kod"], x=df[f].fillna(0), name=okunur_ad(f), orientation="h",
                             marker_color=RENK.get(f)))
    fig.add_trace(go.Scatter(y=df["kod"], x=df["skor"], mode="markers", name="Toplam skor",
                             marker={"color": "#111827", "size": 9, "symbol": "diamond"}))
    fig.update_layout(barmode="relative", height=40 + 28 * len(df), xaxis_title="Skora katkı",
                      margin={"l": 10, "r": 10, "t": 10, "b": 10}, legend={"orientation": "h", "y": -0.08})
    return fig


def faktorler_sayfasi() -> None:
    st.title("Faktörler: sinyal neye bakıyor?")
    rapor = yayin.oku_json("faktor.json", None) or {}
    agirlik = rapor.get("agirliklar") or (ayarlar().get("faktor") or {}).get("agirliklar") or {}

    st.markdown(
        "MESA her gün izlediği hisseleri **üç ölçüye göre birbirleriyle sıralar**, sıraları aşağıdaki "
        "ağırlıklarla birleştirir ve en üsttekileri AL, en alttakileri SAT olarak işaretler. "
        "Ağırlıklar sabittir; geçmiş sonuçlara bakılarak ayarlanmadı.")
    if agirlik:
        st.dataframe(agirlik_tablosu(agirlik), hide_index=True, width="stretch",
                     column_config={"Ağırlık": st.column_config.ProgressColumn(
                         "Ağırlık", min_value=0.0, max_value=1.0, format="percent")})
        st.caption("Neden momentum ½, değer ½? Değer tek bir fikirdir (ucuz hisse) ve iki ölçüyle "
                   "ölçülür; bu yüzden payını iki ölçü bölüşür. Literatürdeki standart değer + "
                   "momentum yarı yarıyadır. Eşit ağırlıkta (her ölçü ⅓) değerin payı ⅔'e çıkıyordu "
                   "(SWOT Tur 9).")

    st.subheader("Bugünkü skorların parçaları")
    sinyaller = servis.gunun_sinyalleri()
    fig = katki_grafigi(sinyaller)
    if fig is None:
        st.info("Bugünün sinyalleri henüz yayınlanmadı.")
    else:
        st.plotly_chart(fig, width="stretch")
        st.caption("Her çubuk bir faktörün o hissenin skoruna katkısıdır; elmas işaret toplam skor. "
                   "Sağda kalanlar AL'e, solda kalanlar SAT'a yakındır.")

    st.subheader("Hipotez sınavı: hangi ilişki gerçekten var?")
    faktorler = rapor.get("faktorler") or []
    if not faktorler:
        st.info("Faktör raporu henüz yayınlanmadı.")
    else:
        df = pd.DataFrame(faktorler)
        df["Sonuç"] = df["karar"].map(lambda k: KARAR_IKON.get(k, "❌ desteklenmiyor"))
        df["Canlı modelde"] = df["faktor"].map(lambda f: "evet" if f in agirlik else "")
        st.dataframe(df[["aciklama", "Canlı modelde", "ay", "ort_ic", "t", "isabet", "Sonuç"]].rename(
            columns={"aciklama": "Hipotez", "ay": "Ay", "ort_ic": "Ortalama ilişki", "t": "t",
                     "isabet": "İsabet"}),
            hide_index=True, width="stretch",
            column_config={"İsabet": st.column_config.NumberColumn(format="percent"),
                           "Ortalama ilişki": st.column_config.NumberColumn(format="%.3f"),
                           "t": st.column_config.NumberColumn(format="%.2f")})
        en_iyi = df.sort_values("t", ascending=False).iloc[0]
        anlamli = int((df["t"] >= 2).sum())
        st.caption(f"{len(df)} hipotez literatürden alındı ve yönleri testten ÖNCE yazıldı. Her ay "
                   "başında hisseler ölçüye göre sıralanıp sonraki ayın getirisiyle karşılaştırıldı "
                   "(Spearman). t ≥ 2 destekleniyor, 1 ≤ t < 2 zayıf destek sayılır. "
                   f"Anlamlı çıkan hipotez sayısı: {anlamli}. En güçlü ilişki: "
                   f"{okunur_ad(en_iyi['faktor'])} (t = {en_iyi['t']:.2f}). Değer ölçüleri bu dönemde "
                   "zayıf ama BIST çalışmalarında raporlandığı için modelde tutuldu; sınav sonucuna "
                   "göre faktör eklenip çıkarılmadı.")

    st.caption(YASAL_UYARI)


faktorler_sayfasi()
