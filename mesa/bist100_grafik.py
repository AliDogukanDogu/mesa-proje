"""BIST 100 sayfasinin bicimleri ve grafikleri. SORUMLU: D (arayuz).

Renkler: seri kimligi icin sabit sirali 4 ton; yukselis/dususte yesil/kirmizi her zaman isaretli
sayi ya da ikonla birlikte kullanilir (renk tek basina bilgi tasimaz).
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from mesa import gosterge, teknik
from mesa.gosterge import GRUPLAR, KAYIT
from mesa.tipler import Sonuc

# Aydinlik, serin zemin (#F7FAFD, v2/.streamlit/config.toml) icin; istah acan sicak renkler bilerek yok
SERI = ["#1f6fd6", "#009e86", "#7a5be0", "#d6498f"]
YUKARI, ASAGI, NOTR = "#0a7d57", "#b8235f", "#5b6b80"
MUREKKEP, IZGARA = "#12263F", "#D8E3EF"
IKON = {Sonuc.GUCLU_AL.value: "▲▲", Sonuc.TEMKINLI_AL.value: "▲", Sonuc.BEKLE.value: "■",
        Sonuc.SAT.value: "▼", Sonuc.DEVRE_DISI.value: "⏸", "Veri yetersiz": "–"}
KARAR_RENK = {Sonuc.GUCLU_AL.value: YUKARI, Sonuc.TEMKINLI_AL.value: "#2c7f66", Sonuc.BEKLE.value: NOTR,
              Sonuc.SAT.value: ASAGI, Sonuc.DEVRE_DISI.value: "#5b3fc4", "Veri yetersiz": NOTR}


# ---------------------------------------------------------------- bicim

def sayi(v, hane: int = 2, isaret: bool = False) -> str:
    """Turkce sayi bicimi: 1.234,56"""
    if v is None or not np.isfinite(v):
        return "—"
    s = f"{v:{'+' if isaret else ''},.{hane}f}"
    return s.replace(",", " ").replace(".", ",").replace(" ", ".").replace("-", "−")


def buyuk(v, isaret: bool = False) -> str:
    """Buyuk TL tutari: 12,4 mr / 830 mn"""
    if v is None or not np.isfinite(v):
        return "—"
    for bolen, ek in ((1e12, " tn"), (1e9, " mr"), (1e6, " mn"), (1e3, " bin")):
        if abs(v) >= bolen:
            return sayi(v / bolen, 1, isaret) + ek
    return sayi(v, 0, isaret)


def yuzde(v, hane: int = 1, isaret: bool = True) -> str:
    if v is None or not np.isfinite(v):
        return "—"
    s = sayi(abs(v) * 100, hane)
    return ("−" if v < 0 else "+" if isaret and v > 0 else "") + "%" + s


def deger(ad: str, v) -> str:
    """Degiskeni kendi biciminde yazar."""
    d = KAYIT[ad]
    if v is None or (isinstance(v, float) and not np.isfinite(v)) or pd.isna(v):
        return "—"
    v = float(v)
    if d.bicim == "yuzde":
        return yuzde(v, isaret=v < 0 or d.grup in ("momentum", "trend", "buyume"))
    if d.bicim == "puan":
        return sayi(v, 2, True) + " puan"
    if d.bicim == "tl":
        return buyuk(v) + (" TL" if abs(v) >= 1e3 else "")
    if d.bicim == "isaret":
        return "▲ yukarı" if v > 0 else "▼ aşağı" if v < 0 else "■ arada"
    if d.bicim == "adet":
        return sayi(v, 0)
    return sayi(v, 1 if d.bicim == "sayi" else 2)


def karar_metni(k: str) -> str:
    return f"{IKON.get(k, '•')} {k}"


def karar_stili(v) -> str:
    for k, renk in KARAR_RENK.items():
        if isinstance(v, str) and v.endswith(k):
            return f"color: {renk}; font-weight: 700"
    return ""


def yon_stili(v) -> str:
    if isinstance(v, (int, float)) and np.isfinite(v) and v != 0:
        return f"color: {YUKARI if v > 0 else ASAGI}"
    return ""


def _duzen(fig: go.Figure, yukseklik: int, **ek) -> go.Figure:
    fig.update_layout(height=yukseklik, margin={"l": 8, "r": 8, "t": 28, "b": 8}, paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", font={"color": MUREKKEP, "size": 13}, separators=",.",
                      legend={"orientation": "h", "y": 1.02, "yanchor": "bottom", "x": 0}, **ek)
    fig.update_xaxes(gridcolor=IZGARA, zeroline=False)
    fig.update_yaxes(gridcolor=IZGARA, zeroline=False)
    return fig


# ---------------------------------------------------------------- genel bakis

def isi_haritasi(t: pd.DataFrame, alan: str, sinir: float) -> go.Figure:
    """Sektorlere gore agac haritasi. Alan = piyasa degeri, renk = secilen degisim ya da puan."""
    d = t.copy()
    d["boy"] = d["piyasa_degeri"].fillna(d["hacim_tl"] * 20).fillna(1e9).clip(lower=1e9) ** 0.6
    puan = alan == "puan"
    v = d[alan].astype(float)
    renk = (v - 50) if puan else v
    yazi = [sayi(x, 0) if puan else yuzde(x) for x in v]
    sektor = d.groupby("sektor").agg(boy=("boy", "sum"))
    ort = d.assign(v=renk).groupby("sektor")["v"].median()
    fig = go.Figure(go.Treemap(
        ids=["kok"] + [f"s:{s}" for s in sektor.index] + list(d.index),
        labels=[" "] + list(sektor.index) + list(d.index),
        parents=[""] + ["kok"] * len(sektor) + [f"s:{s}" for s in d["sektor"]],
        values=[sektor["boy"].sum()] + list(sektor["boy"]) + list(d["boy"]), branchvalues="total",
        marker={"colors": [0] + list(ort.reindex(sektor.index).fillna(0)) + list(renk.fillna(0)),
                "colorscale": [[0, "#c23a72"], [0.5, "#e6edf5"], [1, "#1b9a72"]],
                "cmin": -sinir, "cmax": sinir, "line": {"width": 2, "color": "#F7FAFD"}},
        customdata=[["BIST 100", ""]] + [[s, ""] for s in sektor.index] + [[f"{a} ({k})", y] for k, a, y in zip(d.index, d["ad"], yazi)],
        texttemplate="<b>%{label}</b><br>%{customdata[1]}",
        hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]}<extra></extra>",
        tiling={"pad": 2}, pathbar={"visible": False}, maxdepth=3))
    return _duzen(fig, 560)


def genislik_grafigi(g: pd.DataFrame) -> go.Figure:
    fig = go.Figure()
    for (alan, ad), renk in zip((("sma50_ustu", "50 günlük ortalamanın üstünde"),
                                 ("sma200_ustu", "200 günlük ortalamanın üstünde")), SERI):
        fig.add_trace(go.Scatter(x=g["tarih"], y=g[alan], name=ad, mode="lines", line={"width": 2, "color": renk},
                                 hovertemplate="%{y:.0%}"))
    fig.update_yaxes(tickformat=".0%", range=[0, 1])
    return _duzen(fig, 300, hovermode="x unified")


def yatay_cubuk(adlar, degerler, metin, sifir: float = 0.0, yukseklik: int | None = None,
                aralik: tuple[float, float] | None = None) -> go.Figure:
    """Tek olculu yatay cubuk; sifir cizgisinin sagi yesil, solu kirmizi."""
    v = np.asarray(degerler, float)
    fig = go.Figure(go.Bar(y=list(adlar), x=v - sifir, base=sifir, orientation="h", text=list(metin),
                           textposition="outside", cliponaxis=False, marker={"cornerradius": 4},
                           marker_color=[YUKARI if x >= sifir else ASAGI for x in v],
                           hovertemplate="%{y}: %{text}<extra></extra>"))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    if not aralik and np.isfinite(v).any():      # cubuk ucundaki yazi eksen adina binmesin
        lo, hi = min(np.nanmin(v), sifir), max(np.nanmax(v), sifir)
        pay = (hi - lo) * 0.18
        aralik = (lo - pay * (lo < sifir), hi + pay * (hi > sifir))
    if aralik:
        fig.update_xaxes(range=list(aralik))
    return _duzen(fig, yukseklik or 60 + 30 * len(v), bargap=0.35, showlegend=False)


# ---------------------------------------------------------------- hisse

KATMANLAR = ["SMA 20", "SMA 50", "SMA 200", "Bollinger", "Supertrend", "Ichimoku", "Parabolik SAR",
             "VWAP 20", "Donchian 20", "Destek / direnç"]
PANELLER = ["Hacim", "RSI", "MACD", "Stokastik", "ADX", "Para akışı (CMF)", "MFI", "OBV"]


def mum_grafigi(df: pd.DataFrame, katmanlar: list[str], paneller: list[str], gun: int,
                seviye: dict | None = None) -> go.Figure:
    """Mum grafigi + secilen katmanlar + altta gosterge panelleri. Gostergeler butun yayin gecmisiyle
    hesaplanir, son `gun` gun cizilir."""
    c = df["kapanis"]
    g = df.tail(gun)
    x = g.index
    n = len(paneller)
    oran = [0.62] + [0.38 / n] * n if n else [1.0]
    fig = make_subplots(rows=1 + n, cols=1, shared_xaxes=True, vertical_spacing=0.025, row_heights=oran)
    fig.add_trace(go.Candlestick(x=x, open=g["acilis"], high=g["yuksek"], low=g["dusuk"], close=g["kapanis"],
                                 name="Fiyat", increasing_line_color=YUKARI, decreasing_line_color=ASAGI,
                                 increasing_fillcolor=YUKARI, decreasing_fillcolor=ASAGI), row=1, col=1)

    def cizgi(s, ad, renk, satir=1, **ek):
        cizgi_ = {"width": 1.8, "color": renk, **ek.pop("cizgi", {})}
        fig.add_trace(go.Scatter(x=x, y=s.reindex(x), name=ad, mode="lines", line=cizgi_, **ek), row=satir, col=1)

    def bant(ust, alt, ad, renk, dolgu):
        cizgi(ust, ad, renk, legendgroup=ad, cizgi={"width": 1})
        cizgi(alt, ad, renk, legendgroup=ad, showlegend=False, fill="tonexty", fillcolor=dolgu, cizgi={"width": 1})

    for ad, renk, k in (("SMA 20", SERI[0], 20), ("SMA 50", SERI[1], 50), ("SMA 200", SERI[2], 200)):
        if ad in katmanlar:
            cizgi(c.rolling(k, min_periods=k).mean(), ad, renk)
    if "Bollinger" in katmanlar:
        o, s = c.rolling(20).mean(), c.rolling(20).std()
        bant(o + 2 * s, o - 2 * s, "Bollinger", NOTR, "rgba(91,107,128,0.10)")
    if "Donchian 20" in katmanlar:
        bant(df["yuksek"].rolling(20).max(), df["dusuk"].rolling(20).min(), "Donchian 20", SERI[3],
             "rgba(214,73,143,0.08)")
    if "Ichimoku" in katmanlar:
        i = gosterge.ichimoku(df)
        bant(i["bulut_a"], i["bulut_b"], "Ichimoku bulutu", SERI[1], "rgba(0,158,134,0.14)")
        cizgi(i["kijun"], "Kijun", SERI[2], cizgi={"dash": "dot"})
    if "Supertrend" in katmanlar:
        s = gosterge.supertrend(df)
        cizgi(s["cizgi"].where(s["yon"] > 0), "Supertrend (yukarı)", YUKARI)
        cizgi(s["cizgi"].where(s["yon"] < 0), "Supertrend (aşağı)", ASAGI)
    if "Parabolik SAR" in katmanlar:
        fig.add_trace(go.Scatter(x=x, y=gosterge.psar(df).reindex(x), name="Parabolik SAR", mode="markers",
                                 marker={"size": 4, "color": MUREKKEP}), row=1, col=1)
    if "VWAP 20" in katmanlar:
        tp = (df["yuksek"] + df["dusuk"] + c) / 3 * df["hacim"]
        cizgi(tp.rolling(20).sum() / df["hacim"].rolling(20).sum(), "VWAP 20", SERI[3])
    if "Destek / direnç" in katmanlar and seviye:
        for ad, etiket in (("destek1", "Destek 1"), ("destek2", "Destek 2"), ("direnc1", "Direnç 1"),
                           ("direnc2", "Direnç 2")):
            if ad in seviye:
                fig.add_hline(y=seviye[ad], line_dash="dot", line_width=1, row=1, col=1, line_color=NOTR,
                              annotation_text=f"{etiket} {sayi(seviye[ad])}", annotation_position="top left",
                              annotation_font_size=11)

    for i, p in enumerate(paneller, start=2):
        esik: tuple = ()
        if p == "Hacim":
            fig.add_trace(go.Bar(x=x, y=g["hacim"], name="Hacim", showlegend=False, marker_color=[
                YUKARI if a else ASAGI for a in g["kapanis"] >= g["acilis"]], opacity=0.7), row=i, col=1)
        elif p == "RSI":
            cizgi(teknik.rsi(c), "RSI", SERI[0], i, showlegend=False)
            esik = (30, 70)
        elif p == "MACD":
            m = teknik.macd(c)
            fig.add_trace(go.Bar(x=x, y=m["histogram"].reindex(x), name="Histogram", showlegend=False, marker_color=[
                YUKARI if v >= 0 else ASAGI for v in m["histogram"].reindex(x).fillna(0)], opacity=0.6), row=i, col=1)
            cizgi(m["macd"], "MACD", SERI[0], i, showlegend=False)
            cizgi(m["sinyal"], "MACD sinyal", SERI[1], i, showlegend=False)
        elif p == "Stokastik":
            s = teknik.stokastik(df)
            cizgi(s["k"], "%K", SERI[0], i, showlegend=False)
            cizgi(s["d"], "%D", SERI[1], i, showlegend=False)
            esik = (20, 80)
        elif p == "ADX":
            a = teknik.adx(df)
            cizgi(a["adx"], "ADX", MUREKKEP, i, showlegend=False)
            cizgi(a["arti_di"], "+DI", YUKARI, i, showlegend=False)
            cizgi(a["eksi_di"], "−DI", ASAGI, i, showlegend=False)
            esik = (25,)
        elif p == "OBV":
            cizgi((np.sign(c.diff()).fillna(0) * df["hacim"]).cumsum(), "OBV", SERI[0], i, showlegend=False)
        else:
            alan, esik = ("cmf20", (0,)) if p.startswith("Para") else ("mfi14", (20, 80))
            cizgi(gosterge.hesapla(df)[alan], p, SERI[0], i, showlegend=False)
        for e in esik:
            fig.add_hline(y=e, line_dash="dot", line_width=1, line_color=NOTR, row=i, col=1)
        fig.update_yaxes(title_text=p, title_font_size=11, row=i, col=1, nticks=4)
    bos = pd.bdate_range(x[0], x[-1]).difference(x) if len(x) else []
    fig.update_xaxes(rangeslider_visible=False, rangebreaks=[{"bounds": ["sat", "mon"]}, {"values": list(bos)}])
    return _duzen(fig, 470 + 115 * n, hovermode="x unified")


def gunici_grafigi(df: pd.DataFrame) -> go.Figure:
    """Son seansin 5 dakikalik fiyati ve o ana kadarki VWAP."""
    b = df[df.index.normalize() == df.index[-1].normalize()]
    vwap = (b["kapanis"] * b["hacim"]).cumsum() / b["hacim"].cumsum().replace(0, np.nan)
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=b.index, y=b["kapanis"], name="Fiyat", line={"width": 2, "color": SERI[0]}))
    fig.add_trace(go.Scatter(x=b.index, y=vwap, name="VWAP", line={"width": 2, "color": SERI[1], "dash": "dot"}))
    return _duzen(fig, 300, hovermode="x unified")


def hacim_profili(df: pd.DataFrame, kutu: int = 24) -> tuple[pd.DataFrame, float]:
    """Fiyat seviyelerine gore islem hacmi; en cok islem goren seviye (POC) ile."""
    f = df.dropna(subset=["kapanis"])
    lo, hi = float(f["dusuk"].min()), float(f["yuksek"].max())
    if not hi > lo:
        return pd.DataFrame(columns=["fiyat", "tl"]), float("nan")
    kenar = np.linspace(lo, hi, kutu + 1)
    tl = (f["kapanis"] * f["hacim"]).to_numpy(float)
    # Her mumun hacmi, degdigi fiyat kutularina esit dagitilir.
    toplam = np.zeros(kutu)
    a = np.clip(np.searchsorted(kenar, f["dusuk"], "right") - 1, 0, kutu - 1)
    b = np.clip(np.searchsorted(kenar, f["yuksek"], "left") - 1, 0, kutu - 1)
    for i, j, v in zip(a, np.maximum(a, b), np.nan_to_num(tl)):
        toplam[i:j + 1] += v / (j - i + 1)
    p = pd.DataFrame({"fiyat": (kenar[:-1] + kenar[1:]) / 2, "tl": toplam})
    return p, float(p.loc[p["tl"].idxmax(), "fiyat"])


def profil_grafigi(p: pd.DataFrame, poc: float, son: float) -> go.Figure:
    fig = go.Figure(go.Bar(y=p["fiyat"], x=p["tl"], orientation="h", showlegend=False,
                           marker_color=[SERI[0] if f == poc else "#a9cbf3" for f in p["fiyat"]],
                           customdata=[buyuk(v) for v in p["tl"]],
                           hovertemplate="%{y:.2f} TL: %{customdata}<extra></extra>"))
    fig.add_hline(y=son, line_width=2, line_color=MUREKKEP, annotation_text=f"son {sayi(son)}",
                  annotation_position="top right")
    fig.update_xaxes(showticklabels=False, showgrid=False)
    return _duzen(fig, 300, bargap=0.1)


def bilanco_grafigi(b: pd.DataFrame, alan: str, ad: str) -> go.Figure:
    v = b[alan].astype(float)
    fig = go.Figure(go.Bar(x=pd.to_datetime(b["donem"]).dt.strftime("%Y/%m"), y=v, marker={"cornerradius": 4},
                           marker_color=[SERI[0] if x >= 0 else ASAGI for x in v.fillna(0)],
                           customdata=[buyuk(x) for x in v], hovertemplate="%{x}: %{customdata} TL<extra></extra>"))
    fig.update_xaxes(type="category")
    fig.update_layout(title={"text": ad, "font": {"size": 14}})
    return _duzen(fig, 240, showlegend=False)


def cizgi_grafigi(s: pd.Series, ad: str, bicim: str = ",.2f", yukseklik: int = 260) -> go.Figure:
    fig = go.Figure(go.Scatter(x=s.index, y=s.to_numpy(), mode="lines+markers" if len(s) < 40 else "lines",
                               name=ad, line={"width": 2, "color": SERI[0]}, hovertemplate=f"%{{y:{bicim}}}"))
    fig.update_yaxes(tickformat=bicim)
    return _duzen(fig, yukseklik, hovermode="x unified", showlegend=False)


def ortak_grafigi(ortaklar: list[dict]) -> go.Figure:
    o = ortaklar[:8]
    fig = go.Figure(go.Bar(y=[x["ad"][:45] for x in o], x=[x["pay"] for x in o], orientation="h",
                           marker={"color": SERI[0], "cornerradius": 4}, text=[yuzde(x["pay"], isaret=False) for x in o],
                           textposition="outside", cliponaxis=False, hovertemplate="%{y}: %{text}<extra></extra>"))
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(range=[0, min(1.15, max(x["pay"] for x in o) * 1.2)], tickformat=".0%")
    return _duzen(fig, 80 + 34 * len(o), bargap=0.35)


# ---------------------------------------------------------------- karsilastirma ve sinav

def goreli_grafik(kapanis: pd.DataFrame, adlar: dict[str, str] | None = None) -> go.Figure:
    """Ilk gunu 100 sayan kiyas. En cok 4 renkli hisse + gri endeks."""
    fig = go.Figure()
    k = kapanis.dropna(how="all").ffill()
    renk = iter(SERI)
    for c in k:
        s = k[c].dropna()
        if s.empty:
            continue
        endeks = c == "XU100"
        fig.add_trace(go.Scatter(x=s.index, y=s / s.iloc[0] * 100, name=(adlar or {}).get(c, c), mode="lines",
                                 line={"width": 2, "color": NOTR if endeks else next(renk, NOTR),
                                       "dash": "dot" if endeks else "solid"}, hovertemplate="%{y:.1f}"))
    return _duzen(fig, 420, hovermode="x unified")


def korelasyon_haritasi(k: pd.DataFrame) -> go.Figure:
    fig = go.Figure(go.Heatmap(z=k.to_numpy(), x=list(k), y=list(k.index), zmin=-1, zmax=1, xgap=2, ygap=2,
                               colorscale=[[0, "#c23a72"], [0.5, "#e6edf5"], [1, "#1f6fd6"]],
                               text=[[sayi(v) for v in r] for r in k.to_numpy()], texttemplate="%{text}",
                               hovertemplate="%{x} – %{y}: %{text}<extra></extra>", showscale=False))
    fig.update_yaxes(autorange="reversed")
    return _duzen(fig, 120 + 48 * len(k))


def sinav_grafigi(aylik: pd.DataFrame) -> go.Figure:
    """1 TL'nin buyumesi (log eksen): AL sepeti, esit agirlikli evren, BIST 100, dolar."""
    fig = go.Figure()
    for (alan, ad), renk in zip((("al", "AL sepeti"), ("evren", "Tüm hisseler (eşit)"), ("xu100", "BIST 100"),
                                 ("usd", "Dolar")), SERI):
        fig.add_trace(go.Scatter(x=aylik["ay"], y=(1 + aylik[alan].fillna(0)).cumprod(), name=ad, mode="lines",
                                 line={"width": 2, "color": renk}, hovertemplate="%{y:.1f} kat"))
    fig.update_yaxes(type="log", tickvals=[0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500], title_text="1 TL kaç TL oldu (log)")
    return _duzen(fig, 400, hovermode="x unified")


def grup_tablosu(satir: pd.Series, agirlik: dict[str, float]) -> pd.DataFrame:
    return pd.DataFrame([{"Grup": ad, "Puan": satir.get(f"g_{g}"), "Ağırlık": agirlik.get(g, 0.0)}
                         for g, ad in GRUPLAR.items()])
