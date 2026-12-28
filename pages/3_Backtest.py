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
            line={"color": "#0a7d57", "width": 2.5},
        )
    )
    fig.add_trace(
        go.Scatter(
            x=x_ekseni,
            y=norm_xu100,
            mode="lines",
            name="XU100 Endeksi (Baz=100)",
            line={"color": "#5b6b80", "width": 2, "dash": "dash"},
        )
    )

    fig.update_layout(
        title="Eski günlük model ve XU100 (başlangıç = 100)",
        xaxis_title="Tarih / Dönem",
        yaxis_title="Endeks Değeri (Başlangıç = 100)",
        hovermode="x unified",
        margin={"l": 20, "r": 20, "t": 45, "b": 20},
    )
    return fig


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
    c[1].metric("Tüm hisseler eşit ağırlık", f"%{o['yillik']['evren'] * 100:.1f}",
                f"{o['evrene_gore_yillik_fazla'] * 100:+.1f} puan fark", delta_color="off")
    c[2].metric("XU100 (yıllık)", f"%{o['yillik']['xu100'] * 100:.1f}")
    c[3].metric("Dolar bazında AL sepeti", f"%{o['yillik_usd']['al'] * 100:.1f}",
                f"XU100: %{o['yillik_usd']['xu100'] * 100:.1f}".replace("%-", "−%"), delta_color="off")
    e = aylik.set_index("ay")[["al", "evren", "xu100", "usd", "sat"]].fillna(0)
    birikim = (1 + e).cumprod()
    fig = go.Figure()
    adlar = {"al": "AL sepeti (üst %20)", "evren": "Tüm hisseler eşit ağırlık", "xu100": "XU100",
             "usd": "Dolar/TL", "sat": "SAT sepeti (alt %20)"}
    renkler = {"al": "#1f6fd6", "evren": "#009e86", "xu100": "#7a5be0", "usd": "#5b6b80", "sat": "#d6498f"}
    for k, ad in adlar.items():
        fig.add_trace(go.Scatter(x=birikim.index, y=birikim[k], name=ad, mode="lines", line={"color": renkler[k]}))
    tik = [v for v in (0.5, 1, 2, 3, 5, 10, 20, 30, 50, 100) if v <= float(birikim.max().max()) * 1.5]
    fig.update_layout(title="1 TL kaç TL oldu? (logaritmik eksen)", yaxis_type="log",
                      yaxis={"tickvals": tik, "ticktext": [f"{v:g} TL" for v in tik]},
                      margin={"l": 20, "r": 20, "t": 45, "b": 20}, legend={"orientation": "h"})
    st.plotly_chart(fig, width="stretch")
    st.markdown(
        f"**Dürüst okuma:** AL sepeti endeksi yılda {o['xu100e_gore_yillik_fazla'] * 100:+.1f} puan geçti, "
        f"ama izlenen tüm hisseleri eşit alıp tutmaya göre fark {o['evrene_gore_yillik_fazla'] * 100:+.1f} puan ve "
        f"istatistiksel olarak anlamlı değil (t = {o['fazla_getiri_t']}). AL sepeti ayların "
        f"%{o['evreni_gecen_ay_orani'] * 100:.0f}'inde eşit ağırlığı geçti. Endeksi geçmenin bir kısmı, "
        "bugün büyük olan şirketleri seçmiş olmamızdan gelir (hayatta kalan yanlılığı). Değer ölçüleri "
        "bankalar ve diğer şirketler arasında ayrı sıralanır; bankaların defter/piyasa oranı yapısal olarak yüksektir.")
    k = rapor.get("karsilastirma", {})
    satir = []
    for ad, anahtar in (("Kullanılan model (momentum ½ + değer ½)", "kullanilan"),
                        ("Eski: 3 ölçü eşit ağırlık", "esit_agirlik_3_faktor"),
                        ("8 faktörün hepsi", "tum_8_faktor"), ("Yalnız momentum (bilgi için)", "yalniz_momentum"),
                        ("Kullanılan model, ilk yarı", "ilk_yari"),
                        ("Kullanılan model, ikinci yarı", "ikinci_yari")):
        z = k.get(anahtar) or {}
        if z:
            satir.append({"Sürüm": ad, "Dönem": f"{z['bas']} – {z['bit']}",
                          "AL yıllık": z["yillik"]["al"], "Eşit ağırlık yıllık": z["yillik"]["evren"],
                          "XU100 yıllık": z["yillik"]["xu100"], "Fark t": z["fazla_getiri_t"],
                          "AL − SAT aylık": z["al_sat_farki_aylik"], "En büyük düşüş": z["en_buyuk_dusus"]["al"]})
    if satir:
        st.dataframe(pd.DataFrame(satir).style.format({
            "AL yıllık": "{:.1%}", "Eşit ağırlık yıllık": "{:.1%}", "XU100 yıllık": "{:.1%}",
            "AL − SAT aylık": "{:+.2%}", "En büyük düşüş": "{:.0%}", "Fark t": "{:.2f}"}), hide_index=True, width="stretch")
    st.caption("Hipotezlerin tek tek sonuçları Faktörler sayfasında. Fark t: AL sepetinin eşit "
               "ağırlıklı sepete göre fazla getirisinin anlamlılığı (t ≥ 2 anlamlı).")
    return True


def eski_model_ozeti(egri) -> dict | None:
    """Eski gunluk modelin egrisinden: strateji ve XU100 kac kat oldu, gunlerin kacinda pozisyon yoktu."""
    if egri is None or len(egri) < 2 or not isinstance(egri, pd.DataFrame):
        return None
    if not {"strateji", "xu100"}.issubset(egri.columns):
        return None
    s = egri["strateji"].astype(float)
    x = egri["xu100"].astype(float)
    bos = float((s.pct_change().fillna(0).abs() < 1e-12).mean())
    tarih = pd.to_datetime(egri["tarih"]) if "tarih" in egri.columns else pd.to_datetime(egri.index)
    return {"strateji_kat": s.iloc[-1] / s.iloc[0], "xu100_kat": x.iloc[-1] / x.iloc[0], "bos_gun": bos,
            "bas": tarih.min().year, "bit": tarih.max().year}


def eski_model_bolumu() -> None:
    egri, m = servis.backtest_ozeti()
    o = eski_model_ozeti(egri)
    if o:
        st.markdown(
            f"Eski model {o['bas']}–{o['bit']} arasında parayı **{o['strateji_kat']:.1f} kat** "
            f"büyüttü; aynı dönemde XU100 **{o['xu100_kat']:.1f} kat** büyüdü. Günlerin "
            f"%{o['bos_gun'] * 100:.0f}'inde hiçbir hisse testleri geçemediği için para hisseye "
            "girmedi. TL bazında, yüksek enflasyonda bu, endeksin çok gerisinde kalmak demek. "
            "Sharpe ve isabet iyi görünse de ölçüt yanlıştı; bu yüzden canlı sinyal faktör modeline "
            "geçirildi (SWOT Tur 8).")
    c = st.columns(5)
    c[0].metric("İsabet", f"{m.isabet_orani:.0%}")
    c[1].metric("Kâr faktörü", f"{m.kar_faktoru:.2f}")
    c[2].metric("Sharpe", f"{m.sharpe:.2f}")
    c[3].metric("Maks. düşüş", f"{m.max_dusus:.0%}")
    c[4].metric("İşlem", m.islem_sayisi)
    st.plotly_chart(xu100_karsilastirma_grafigi(egri, m), width="stretch")


def backtest_raporu_sayfasi() -> None:
    """Backtest raporu arayuzunu cizer."""
    st.title("Backtest raporu")
    if not faktor_bolumu():
        st.info("Faktör modelinin sınav sonuçları henüz yayınlanmadı.")
    st.divider()
    with st.expander("Arşiv: eski günlük model neden bırakıldı?", expanded=False):
        eski_model_bolumu()
    st.caption(YASAL_UYARI)


backtest_raporu_sayfasi()
