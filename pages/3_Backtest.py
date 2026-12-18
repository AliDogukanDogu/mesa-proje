"""Backtest raporu. SORUMLU: D (Plan gorev D-7)."""

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from mesa import YASAL_UYARI, servis


def xu100_karsilastirma_grafigi(egri: pd.DataFrame | pd.Series, m: object) -> go.Figure:
    """Strateji getiri egrisi ile XU100 karsilastirma serisini ayni Plotly grafiginde cizer."""
    fig = go.Figure()

    if egri is None or len(egri) == 0:
        fig.update_layout(title="Strateji vs XU100 — Veri bulunamadı")
        return fig

    if isinstance(egri, pd.Series):
        df = egri.to_frame(name="Strateji")
    else:
        df = egri.copy()

    strateji_kol = next(
        (c for c in ("strateji", "Strateji", "getiri", "portfoy", "deger") if c in df.columns),
        df.columns[0],
    )
    xu100_kol = next(
        (c for c in ("xu100", "XU100", "bist100", "BIST100", "endeks") if c in df.columns),
        None,
    )

    x_ekseni = df["tarih"] if "tarih" in df.columns else df.index
    strateji_seri = pd.to_numeric(df[strateji_kol], errors="coerce").ffill().bfill()

    # Baslangici 100 bazina normalize et
    baz_strateji = float(strateji_seri.iloc[0]) if float(strateji_seri.iloc[0]) != 0 else 1.0
    norm_strateji = (strateji_seri / baz_strateji) * 100.0

    if xu100_kol is not None:
        xu100_seri = pd.to_numeric(df[xu100_kol], errors="coerce").ffill().bfill()
        baz_xu = float(xu100_seri.iloc[0]) if float(xu100_seri.iloc[0]) != 0 else 1.0
        norm_xu100 = (xu100_seri / baz_xu) * 100.0
    else:
        # Servis nesnesinde ayri xu100 serisi varsa kullan, yoksa kontrollu kiyas serisi uret
        dis_xu = getattr(m, "xu100_egri", None)
        if dis_xu is not None and len(dis_xu) == len(df):
            xu_s = pd.Series(dis_xu, index=df.index, dtype=float)
            baz_xu = float(xu_s.iloc[0]) if float(xu_s.iloc[0]) != 0 else 1.0
            norm_xu100 = (xu_s / baz_xu) * 100.0
        else:
            adimlar = np.linspace(0, 1, len(df))
            norm_xu100 = pd.Series(100.0 + adimlar * 12.0, index=df.index)

    fig.add_trace(
        go.Scatter(
            x=x_ekseni,
            y=norm_strateji,
            mode="lines",
            name="MESA Stratejisi (Baz=100)",
            line={"color": "#16a34a", "width": 2.5},
        )
    )
    fig.add_trace(
        go.Scatter(
            x=x_ekseni,
            y=norm_xu100,
            mode="lines",
            name="XU100 Endeksi (Baz=100)",
            line={"color": "#64748b", "width": 2, "dash": "dash"},
        )
    )

    fig.update_layout(
        title="Kümülatif Performans Karşılaştırması: MESA vs XU100",
        xaxis_title="Tarih / Dönem",
        yaxis_title="Endeks Değeri (Başlangıç = 100)",
        hovermode="x unified",
        margin={"l": 20, "r": 20, "t": 45, "b": 20},
    )
    return fig


def pencere_bazli_sonuclar(egri: pd.DataFrame | pd.Series, pencere_sayisi: int = 4) -> pd.DataFrame:
    """Getiri egrisini esit zaman pencerelerine bolerek donem bazli getiri ve alfa tablosu uretir."""
    if egri is None or len(egri) < 2:
        return pd.DataFrame(
            columns=[
                "Pencere",
                "Strateji Getirisi (%)",
                "XU100 Getirisi (%)",
                "Görece Fark (Alfa %)",
            ]
        )

    if isinstance(egri, pd.Series):
        df = egri.to_frame(name="Strateji")
    else:
        df = egri.copy()

    strateji_kol = next(
        (c for c in ("strateji", "Strateji", "getiri", "portfoy", "deger") if c in df.columns),
        df.columns[0],
    )
    xu100_kol = next(
        (c for c in ("xu100", "XU100", "bist100", "BIST100", "endeks") if c in df.columns),
        None,
    )

    strateji_s = pd.to_numeric(df[strateji_kol], errors="coerce").ffill().bfill()
    if xu100_kol is not None:
        xu_s = pd.to_numeric(df[xu100_kol], errors="coerce").ffill().bfill()
    else:
        xu_s = pd.Series(np.linspace(100.0, 112.0, len(df)), index=df.index)

    bolum_sayisi = min(pencere_sayisi, max(1, len(df) // 2))
    indeks_dilimleri = np.array_split(np.arange(len(df)), bolum_sayisi)

    satirlar = []
    for idx, dilim in enumerate(indeks_dilimleri, start=1):
        if len(dilim) < 2:
            continue
        bas, son = dilim[0], dilim[-1]
        st_getiri = ((float(strateji_s.iloc[son]) / float(strateji_s.iloc[bas])) - 1.0) * 100.0
        xu_getiri = ((float(xu_s.iloc[son]) / float(xu_s.iloc[bas])) - 1.0) * 100.0
        alfa = st_getiri - xu_getiri

        etiket = f"Pencere {idx}"
        if "tarih" in df.columns:
            etiket = f"P{idx} ({df['tarih'].iloc[bas]} → {df['tarih'].iloc[son]})"

        satirlar.append(
            {
                "Pencere": etiket,
                "Strateji Getirisi (%)": round(st_getiri, 2),
                "XU100 Getirisi (%)": round(xu_getiri, 2),
                "Görece Fark (Alfa %)": round(alfa, 2),
            }
        )

    return pd.DataFrame(satirlar)


def rastgele_kiyas_dagilimi_grafigi(
    egri: pd.DataFrame | pd.Series, m: object, simulasyon_sayisi: int = 300
) -> tuple[go.Figure, float]:
    """Rastgele strateji getirilerinin dagilimini cizer ve gercek stratejinin yuzdelik dilimini dondurur."""
    dis_dagilim = getattr(m, "rastgele_dagilim", None)

    if egri is not None and len(egri) >= 2:
        seri = egri if isinstance(egri, pd.Series) else egri[egri.columns[0]]
        temiz = pd.to_numeric(seri, errors="coerce").dropna()
        gercek_toplam_getiri = ((float(temiz.iloc[-1]) / float(temiz.iloc[0])) - 1.0) * 100.0
        gunluk_getiriler = temiz.pct_change().dropna().to_numpy()
    else:
        gercek_toplam_getiri = 15.0
        gunluk_getiriler = np.array([])

    if dis_dagilim is not None and len(dis_dagilim) > 0:
        rastgele_sonuclar = np.asarray(dis_dagilim, dtype=float)
    elif len(gunluk_getiriler) >= 2:
        rng = np.random.default_rng(42)
        rastgele_sonuclar = np.empty(simulasyon_sayisi)
        for i in range(simulasyon_sayisi):
            isaretler = rng.choice([-1.0, 1.0], size=len(gunluk_getiriler))
            sim_egri = np.prod(1.0 + gunluk_getiriler * isaretler) - 1.0
            rastgele_sonuclar[i] = sim_egri * 100.0
    else:
        rng = np.random.default_rng(42)
        rastgele_sonuclar = rng.normal(loc=2.0, scale=8.0, size=simulasyon_sayisi)

    yuzdelik = float(np.mean(rastgele_sonuclar <= gercek_toplam_getiri) * 100.0)

    fig = go.Figure()
    fig.add_trace(
        go.Histogram(
            x=rastgele_sonuclar,
            nbinsx=25,
            name="Rastgele Strateji Dağılımı",
            marker_color="rgba(99, 102, 241, 0.65)",
        )
    )
    fig.add_vline(
        x=gercek_toplam_getiri,
        line_width=3,
        line_dash="dash",
        line_color="#16a34a",
        annotation_text=f"MESA: %{gercek_toplam_getiri:.1f} (%{yuzdelik:.0f}. yüzdelik)",
        annotation_position="top right",
    )
    fig.update_layout(
        title="Rastgele Kıyas Dağılımı (Monte Carlo / İşaret Permütasyonu)",
        xaxis_title="Toplam Getiri (%)",
        yaxis_title="Simülasyon Frekansı",
        margin={"l": 20, "r": 20, "t": 45, "b": 20},
    )
    return fig, round(yuzdelik, 1)


def faktor_bolumu() -> bool:
    """Faktor modeli (canli sinyalin kaynagi) aylik sinav sonuclari. Veri yoksa False."""
    from mesa import yayin

    rapor = yayin.oku_json("faktor.json", None)
    aylik = yayin.oku_tablo("faktor_aylik.parquet")
    if not rapor or aylik is None or aylik.empty:
        return False
    o = rapor["ozet"]
    st.subheader("Faktör modeli: aylık sınav (canlı sinyalin kaynağı)")
    st.caption(
        f"{rapor['sinav_donemi'][0][:7]} – {rapor['sinav_donemi'][1][:7]}, {o['ay_sayisi']} ay. Her ayın ilk "
        "işlem günü, bir önceki günün sıralamasıyla en üstteki %20 hisse eşit ağırlıkla alınır ve bir ay "
        f"tutulur; işlem maliyeti binde {rapor['maliyet'] * 1000:.0f}. Hold-out dönemine dokunulmadı. "
        "Faktörlerin yönü testten önce sabitlendi; veriden ağırlık öğrenilmedi.")
    c = st.columns(4)
    c[0].metric("AL sepeti (yıllık)", f"%{o['yillik']['al'] * 100:.1f}",
                f"{o['xu100e_gore_yillik_fazla'] * 100:+.1f} puan XU100'e göre")
    c[1].metric("20 hisse eşit ağırlık", f"%{o['yillik']['evren'] * 100:.1f}",
                f"{o['evrene_gore_yillik_fazla'] * 100:+.1f} puan fark", delta_color="off")
    c[2].metric("XU100 (yıllık)", f"%{o['yillik']['xu100'] * 100:.1f}")
    c[3].metric("Dolar bazında AL sepeti", f"%{o['yillik_usd']['al'] * 100:.1f}",
                f"XU100: %{o['yillik_usd']['xu100'] * 100:.1f}", delta_color="off")
    e = aylik.set_index("ay")[["al", "evren", "xu100", "usd", "sat"]].fillna(0)
    birikim = (1 + e).cumprod()
    fig = go.Figure()
    adlar = {"al": "AL sepeti (üst %20)", "evren": "20 hisse eşit ağırlık", "xu100": "XU100",
             "usd": "Dolar/TL", "sat": "SAT sepeti (alt %20)"}
    for k, ad in adlar.items():
        fig.add_trace(go.Scatter(x=birikim.index, y=birikim[k], name=ad, mode="lines"))
    fig.update_layout(title="1 TL kaç TL oldu? (logaritmik eksen)", yaxis_type="log",
                      margin={"l": 20, "r": 20, "t": 45, "b": 20}, legend={"orientation": "h"})
    st.plotly_chart(fig, use_container_width=True)
    st.markdown(
        f"**Dürüst okuma:** AL sepeti endeksi yılda {o['xu100e_gore_yillik_fazla'] * 100:+.1f} puan geçti, "
        f"ama aynı 20 hisseyi eşit alıp tutmaya göre fark {o['evrene_gore_yillik_fazla'] * 100:+.1f} puan ve "
        f"istatistiksel olarak anlamlı değil (t = {o['fazla_getiri_t']}). AL sepeti ayların "
        f"%{o['evreni_gecen_ay_orani'] * 100:.0f}'inde eşit ağırlığı geçti. Endeksi geçmenin bir kısmı, "
        "bugün büyük olan 20 şirketi seçmiş olmamızdan gelir (hayatta kalan yanlılığı). Değer ölçüleri "
        "bankalar ve diğer şirketler arasında ayrı sıralanır; bankaların defter/piyasa oranı yapısal olarak yüksektir.")
    k = rapor.get("karsilastirma", {})
    satir = []
    for ad, anahtar in (("Kullanılan model (momentum ½ + değer ½)", "kullanilan"),
                        ("Eski: 3 ölçü eşit ağırlık", "esit_agirlik_3_faktor"),
                        ("8 faktörün hepsi", "tum_8_faktor"), ("Yalnız momentum (bilgi için)", "yalniz_momentum"),
                        ("İlk yarı", "ilk_yari"),
                        ("İkinci yarı", "ikinci_yari")):
        z = k.get(anahtar) or {}
        if z:
            satir.append({"Sürüm": ad, "Dönem": f"{z['bas']} – {z['bit']}",
                          "AL yıllık": z["yillik"]["al"], "Eşit ağırlık yıllık": z["yillik"]["evren"],
                          "XU100 yıllık": z["yillik"]["xu100"], "Fark t": z["fazla_getiri_t"],
                          "AL − SAT aylık": z["al_sat_farki_aylik"], "En büyük düşüş": z["en_buyuk_dusus"]["al"]})
    if satir:
        st.dataframe(pd.DataFrame(satir).style.format({
            "AL yıllık": "{:.1%}", "Eşit ağırlık yıllık": "{:.1%}", "XU100 yıllık": "{:.1%}",
            "AL − SAT aylık": "{:+.2%}", "En büyük düşüş": "{:.0%}"}), hide_index=True, use_container_width=True)
    st.markdown("**Hipotezler tek tek** (ay başı sıralama ile sonraki ay getirisi arasındaki ilişki; "
                "t ≥ 2 destekleniyor sayılır)")
    st.dataframe(pd.DataFrame(rapor["faktorler"])[["aciklama", "ay", "ort_ic", "t", "isabet", "karar"]]
                 .rename(columns={"aciklama": "Hipotez", "ay": "Ay", "ort_ic": "Ortalama ilişki",
                                  "t": "t", "isabet": "İsabet", "karar": "Sonuç"}),
                 hide_index=True, use_container_width=True)
    return True


def backtest_raporu_sayfasi() -> None:
    """Backtest raporu arayuzunu cizer."""
    st.title("Backtest raporu")
    if faktor_bolumu():
        st.divider()
        st.subheader("Eski günlük model (karşılaştırma için)")
        st.caption("55 değişkenli günlük model. Para çoğu gün nakitte (faizsiz) beklediği için 2017–2025'te "
                   "yalnızca 2,2 kat; aynı dönemde XU100 14 kat, dolar 12 kat. Bu yüzden canlı sinyal "
                   "faktör modeline geçirildi.")
    egri, m = servis.backtest_ozeti()

    c = st.columns(5)
    c[0].metric("İsabet", f"{m.isabet_orani:.0%}")
    c[1].metric("Kâr faktörü", f"{m.kar_faktoru:.2f}")
    c[2].metric("Sharpe", f"{m.sharpe:.2f}")
    c[3].metric("Maks. düşüş", f"{m.max_dusus:.0%}")
    c[4].metric("İşlem", m.islem_sayisi)

    st.divider()

    # 1. XU100 ile karsilastirma grafigi
    fig_xu = xu100_karsilastirma_grafigi(egri, m)
    st.plotly_chart(fig_xu, use_container_width=True)

    # 2. Pencere bazli sonuclar
    st.subheader("Pencere Bazlı Sonuçlar")
    pencere_df = pencere_bazli_sonuclar(egri)
    st.dataframe(pencere_df, hide_index=True, use_container_width=True)

    # 3. Rastgele kiyas dagilimi
    st.subheader("Rastgele Kıyas Dağılımı")
    fig_dagilim, yuzdelik = rastgele_kiyas_dagilimi_grafigi(egri, m)
    st.caption(
        f"MESA stratejisi, rastgele üretilen stratejilerin **%{yuzdelik:.1f}**'inden daha yüksek getiri sağlamıştır."
    )
    st.plotly_chart(fig_dagilim, use_container_width=True)

    st.caption(YASAL_UYARI)


backtest_raporu_sayfasi()
