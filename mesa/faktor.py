"""Faktor modeli (aylik): literaturde Borsa Istanbul icin desteklenen iliskilerle siralama.

Neden ayri bir model? Gunluk 55 degiskenli model (kanit kapisi + pencere secimi) ayni gecmis veriye
defalarca bakarak secim yapar; sonuclari endeksin cok altinda kalir. Bu model ise:

* Az sayida, EKONOMIK GEREKCESI OLAN ve Borsa Istanbul calismalarinda raporlanmis iliskiyle calisir.
* Isaretler testten ONCE ilan edilir (FAKTORLER). Agirliklar config'te sabittir (faktor.agirliklar):
  momentum 1/2, deger 1/2 (deger tek faktor sayilir; defter/piyasa ve kar getirisi payi boluşur,
  literaturdeki deger+momentum 50/50 standardi). Veriden agirlik ogrenilmez (19 Ara 2026 karari,
  SWOT Tur 9); hold-out yine kilitli.
* Her gun hisseler bilesik skora gore siralanir: ust %20 AL, alt %20 SAT, kalan BEKLE.
* Basari, endekse (XU100), esit agirlikli evrene ve dolara gore olculur.

Kaynaklar (sunum ve formda): deger ve momentum BIST'te tum buyukluk gruplarinda (YOK tez
489824); kar aciklamasi sonrasi suruklenme 60 gunde %2,9 (Ahlatcioglu & Okay, 2021, Borsa Istanbul
Review 21(1)); faiz/kur duyarliligi (Erdogan, Sabanci tezi). Sonuclar donemden doneme degisir;
bu yuzden her faktorun aylik basarisi ayrica raporlanir.

SORUMLU: A (model), C (faktor tanimlari).
"""

from __future__ import annotations

import json
import math
from datetime import date

import numpy as np
import pandas as pd

from mesa.ayarlar import ayarlar, hisse_kodlari
from mesa.tipler import Sonuc

# (id, aciklama, onceden ilan edilen isaret: +1 yuksek deger iyi, -1 dusuk deger iyi)
FAKTORLER: list[tuple[str, str, int]] = [
    ("deger_kar", "Kâr getirisi (F/K'nin tersi): ucuz hisse", +1),
    ("deger_defter", "Defter değeri / piyasa değeri: ucuz hisse", +1),
    ("momentum", "Son 12 ay getirisi (son ay hariç): kazanan kazanmaya devam eder", +1),
    ("geri_donus", "Son 1 ay getirisi: kısa vadede aşırı tepki geri döner", -1),
    ("karlilik", "Özkaynak kârlılığı (ROE): kaliteli şirket", +1),
    ("kar_surprizi", "Açıklanan yıllık kâr büyümesi (açıklamadan sonraki 3 ay)", +1),
    ("dusuk_oynaklik", "Son 60 gün oynaklığı: sakin hisse", -1),
    ("doviz_kazanci", "Dolar duyarlılığı x son 3 ay dolar artışı", +1),
]
ADLAR = {f: a for f, a, _ in FAKTORLER}
ISARET = {f: s for f, _, s in FAKTORLER}
MIN_FAKTOR = 4            # bilesik skor icin en az bu kadar faktor dolu olmali
AL_ORAN = 0.20            # ust %20 AL (ust %10 Guclu AL), alt %20 SAT
GUCLU_ORAN = 0.10
SURPRIZ_GUN = 92          # kar surprizi aciklamadan sonra kac takvim gunu gecerli
TEMEL_TAZELIK = 400


def _ayar() -> dict:
    return ayarlar().get("faktor", {})


# ---------------------------------------------------------------- ham faktorler

def _temel_hizala(t: pd.DataFrame, sutun: str, indeks: pd.Index) -> tuple[pd.Series, pd.Series]:
    """Temel kalemi yayin tarihinden itibaren ileri tasinir; (deger, yayindan beri gecen gun)."""
    bos = pd.Series(np.nan, index=indeks, dtype=float)
    if t is None or t.empty or sutun not in t:
        return bos, bos
    t = t[~t.index.duplicated(keep="last")].sort_index()
    s = t[sutun].astype(float).dropna()
    if s.empty:
        return bos, bos
    birlesik = s.reindex(s.index.union(indeks)).ffill()
    yayin = pd.Series(s.index, index=s.index).reindex(birlesik.index).ffill()
    yas = (birlesik.index.to_series() - yayin).dt.days
    deger = birlesik.where(yas <= TEMEL_TAZELIK)
    return deger.reindex(indeks), yas.reindex(indeks)


def hisse_faktorleri(kapanis: pd.Series, temel: pd.DataFrame | None, usd: pd.Series,
                     pay_adedi: float | None = None) -> pd.DataFrame:
    """Bir hissenin gunluk ham faktorleri. t gunundeki deger yalniz t ve oncesini kullanir."""
    c = kapanis.astype(float)
    idx = c.index
    getiri = c.pct_change()
    f = pd.DataFrame(index=idx)
    f["momentum"] = c.shift(21) / c.shift(252) - 1.0
    f["geri_donus"] = c / c.shift(21) - 1.0
    f["dusuk_oynaklik"] = getiri.rolling(60, min_periods=40).std() * math.sqrt(252)
    # Dolar duyarliligi: 250 gunluk beta (hisse getirisi ~ USD/TRY getirisi) x son 63 gun USD artisi
    u = usd.reindex(idx).ffill()
    ug = u.pct_change()
    beta = getiri.rolling(250, min_periods=150).cov(ug) / ug.rolling(250, min_periods=150).var()
    f["doviz_kazanci"] = beta * (u / u.shift(63) - 1.0)
    if temel is not None and not temel.empty:
        # Fiyatlar bolunme/bedelsiz duzeltmeli (auto_adjust). Duzeltilmis fiyat x SON sermaye,
        # o gunun gercek piyasa degerine esittir (bedelsizde pay sayisi ile fiyat ters orantili).
        # Gunun sermayesiyle carpmak gecmis piyasa degerini olduğundan kucuk gosterirdi.
        sermaye = t_son(temel, "odenmis_sermaye") or pay_adedi
        if sermaye and sermaye > 0:
            pd_deger = c * sermaye
            kar, _ = _temel_hizala(temel, "net_kar_ttm", idx)
            ozk, _ = _temel_hizala(temel, "ozkaynak", idx)
            f["deger_kar"] = kar / pd_deger
            f["deger_defter"] = ozk / pd_deger
        roe, _ = _temel_hizala(temel, "roe", idx)
        f["karlilik"] = roe
        buyume, yas = _temel_hizala(temel, "kar_buyume", idx)
        f["kar_surprizi"] = buyume.where(yas <= SURPRIZ_GUN)
    for ad in ADLAR:
        if ad not in f:
            f[ad] = np.nan
    return f[list(ADLAR)].replace([np.inf, -np.inf], np.nan)


def t_son(temel: pd.DataFrame, sutun: str) -> float | None:
    if temel is None or sutun not in temel:
        return None
    s = temel[sutun].dropna()
    return float(s.iloc[-1]) if len(s) else None


def panel(fiyatlar: dict[str, pd.DataFrame], piyasa: pd.DataFrame,
          temel: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """MultiIndex (tarih, kod) x faktor ham degerleri."""
    from mesa import veri

    usd = piyasa["USDTRY"] if "USDTRY" in piyasa else pd.Series(dtype=float)
    paylar = veri.pay_adetleri()
    parcalar = []
    for kod, df in fiyatlar.items():
        if df is None or df.empty:
            continue
        f = hisse_faktorleri(df["kapanis"], temel.get(kod), usd, paylar.get(kod))
        f["kod"] = kod
        parcalar.append(f.rename_axis("tarih").reset_index())
    if not parcalar:
        return pd.DataFrame(columns=list(ADLAR))
    return pd.concat(parcalar).set_index(["tarih", "kod"]).sort_index()


# ---------------------------------------------------------------- skor ve karar

def kullanilan() -> list[str]:
    """Canli modelde kullanilan faktorler (config: faktor.kullanilan). Varsayilan: literaturde
    BIST icin tum buyukluk gruplarinda raporlanan momentum ve deger (defter/piyasa, kar getirisi)."""
    secim = _ayar().get("kullanilan") or ["momentum", "deger_defter", "deger_kar"]
    return [f for f in secim if f in ADLAR]


def min_faktor(sayi: int) -> int:
    return int(_ayar().get("min_faktor", min(MIN_FAKTOR, max(1, sayi - 1))))


def agirliklar() -> dict[str, float]:
    """Config'teki sabit faktor agirliklari (faktor.agirliklar). Listede olmayan faktor 1 sayilir."""
    return {str(k): float(v) for k, v in (_ayar().get("agirliklar") or {}).items()}


def skorla(p: pd.DataFrame, en_az: int | None = None,
           agirlik: dict[str, float] | None = None) -> tuple[pd.Series, pd.DataFrame]:
    """Her gun her faktor hisseler arasinda siralanir (0..1, ortasi 0), ilan edilen isaretle
    cevrilir ve dolu faktorlerin (agirlikli) ortalamasi alinir. agirlik verilmezse esit.
    Donus: (bilesik skor, faktor katkilari)."""
    en_az = MIN_FAKTOR if en_az is None else en_az
    if p.empty:
        return pd.Series(dtype=float), pd.DataFrame()
    p = _deger_sektor_icinde(p)
    sira = p.groupby(level="tarih").rank(pct=True)
    adet = p.groupby(level="tarih").transform("count")
    sira = sira.where(adet >= 5)                          # 5'ten az hissede siralama anlamsiz
    katki = (sira - 0.5) * pd.Series(ISARET)[sira.columns].to_numpy()
    dolu = katki.notna().sum(axis=1)
    if agirlik:
        w = pd.Series({c: float(agirlik.get(c, 1.0)) for c in katki.columns})
        pay = (katki.fillna(0.0) * w).sum(axis=1)
        payda = (katki.notna() * w).sum(axis=1)
        ortalama = (pay / payda.where(payda > 0))
    else:
        ortalama = katki.mean(axis=1)
    skor = ortalama.where(dolu >= en_az)
    return skor.dropna(), katki


def _deger_sektor_icinde(p: pd.DataFrame) -> pd.DataFrame:
    """Deger olculeri bankalar ve diger sirketler icinde AYRI siralanir (Fama-French'te finansal
    sirketlerin ayri tutulmasi gibi): bankanin defter/piyasa orani kaldiraci yuzunden yapisal
    olarak yuksektir; tum kesitte siralansa bankalar surekli "ucuz" gorunurdu."""
    from mesa import temel

    deger = [c for c in ("deger_kar", "deger_defter") if c in p]
    if not deger:
        return p
    kod = p.index.get_level_values("kod")
    grup = np.where([temel.banka_mi(k) for k in kod], "banka", "diger")
    q = p.copy()
    for c in deger:
        q[c] = p[c].groupby([p.index.get_level_values("tarih"), grup]).rank(pct=True)
    return q


def kararlar(skor: pd.Series) -> pd.Series:
    """Gun icinde skor sirasina gore: ust %10 Guclu AL, ust %20 Temkinli AL, alt %20 SAT."""
    yuzde = skor.groupby(level="tarih").rank(pct=True, method="first")
    n = skor.groupby(level="tarih").transform("size")
    # 20 hissede tam 2 Guclu AL, 2 Temkinli AL, 4 SAT olacak sekilde (sira/n esikleri)
    k = pd.Series(Sonuc.BEKLE.value, index=skor.index)
    k[yuzde > 1 - AL_ORAN] = Sonuc.TEMKINLI_AL.value
    k[yuzde > 1 - GUCLU_ORAN] = Sonuc.GUCLU_AL.value
    k[yuzde <= AL_ORAN] = Sonuc.SAT.value
    return k.where(n >= 5, Sonuc.BEKLE.value)


# ---------------------------------------------------------------- aylik sinav

def _ay_basi_gunleri(tarihler: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Her ayin ilk islem gunu."""
    s = pd.Series(tarihler, index=tarihler)
    return pd.DatetimeIndex(s.groupby(tarihler.to_period("M")).min().to_numpy())


def aylik_sinav(skor: pd.Series, kapanis: pd.DataFrame, piyasa: pd.DataFrame,
                bas: str, bit: str, maliyet: float) -> pd.DataFrame:
    """Her ayin ilk islem gununun kapanisinda bir onceki gunun skoruyla portfoy kurulur,
    sonraki ayin ilk islem gunune kadar tutulur (ileriye bakis yok).
    Satirlar: ay, AL sepeti, SAT sepeti, esit agirlikli evren, XU100, USD/TRY getirileri."""
    tarihler = kapanis.loc[bas:bit].index
    ay_bas = _ay_basi_gunleri(tarihler)
    skor_g = skor.unstack("kod").reindex(kapanis.index).ffill(limit=3)
    satir, onceki_al, onceki_sat = [], pd.Series(dtype=float), pd.Series(dtype=float)
    for t0, t1 in zip(ay_bas[:-1], ay_bas[1:]):
        konum = kapanis.index.get_loc(t0)
        if konum == 0:
            continue
        s = skor_g.iloc[konum - 1].dropna()
        g = (kapanis.loc[t1] / kapanis.loc[t0] - 1.0)[s.index].dropna()
        s = s[g.index]
        if len(s) < 5:
            continue
        yuzde = s.rank(pct=True, method="first")
        al, sat = yuzde[yuzde > 1 - AL_ORAN].index, yuzde[yuzde <= AL_ORAN].index
        w_al = pd.Series(1.0 / len(al), index=al)
        w_sat = pd.Series(1.0 / len(sat), index=sat)
        devir_al = w_al.sub(onceki_al, fill_value=0).abs().sum()
        devir_sat = w_sat.sub(onceki_sat, fill_value=0).abs().sum()
        onceki_al, onceki_sat = w_al, w_sat
        endeks = piyasa["XU100"] if "XU100" in piyasa else None
        usd = piyasa["USDTRY"] if "USDTRY" in piyasa else None

        def _g(seri):
            if seri is None:
                return np.nan
            a, b = seri.asof(t0), seri.asof(t1)
            return float(b / a - 1.0) if a and b and a > 0 else np.nan

        satir.append({
            "ay": t0.strftime("%Y-%m"),
            "al": float(g[al].mean() - maliyet * devir_al),
            "sat": float(g[sat].mean() - maliyet * devir_sat),
            "evren": float(g.mean()),
            "xu100": _g(endeks),
            "usd": _g(usd),
            "al_hisseler": ",".join(sorted(al)),
            "sat_hisseler": ",".join(sorted(sat)),
        })
    return pd.DataFrame(satir)


def faktor_raporu(p: pd.DataFrame, kapanis: pd.DataFrame, bas: str, bit: str) -> list[dict]:
    """Her faktorun tek basina aylik basarisi: ay basi siralama ile sonraki ay getirisi
    arasindaki Spearman korelasyonu (ilan edilen isaretle). Ortalama, t degeri, isabet."""
    tarihler = kapanis.loc[bas:bit].index
    ay_bas = _ay_basi_gunleri(tarihler)
    p = _deger_sektor_icinde(p)
    sonuc = []
    for ad, aciklama, isaret in FAKTORLER:
        ic = []
        for t0, t1 in zip(ay_bas[:-1], ay_bas[1:]):
            konum = kapanis.index.get_loc(t0)
            if konum == 0:
                continue
            onceki = kapanis.index[konum - 1]
            try:
                x = p.xs(onceki, level="tarih")[ad].dropna()
            except KeyError:
                continue
            y = (kapanis.loc[t1] / kapanis.loc[t0] - 1.0).reindex(x.index).dropna()
            x = x[y.index]
            if len(x) >= 8:
                ic.append(isaret * x.rank().corr(y.rank()))
        ic = pd.Series(ic, dtype=float).dropna()
        n = len(ic)
        ort = float(ic.mean()) if n else float("nan")
        t = float(ort / (ic.std(ddof=1) / math.sqrt(n))) if n > 2 and ic.std() > 0 else float("nan")
        sonuc.append({"faktor": ad, "aciklama": aciklama, "isaret": isaret, "ay": n,
                      "ort_ic": round(ort, 4), "t": round(t, 2),
                      "isabet": round(float((ic > 0).mean()), 3) if n else None,
                      "karar": ("destekleniyor" if t >= 2 else "zayıf destek" if t >= 1
                                else "desteklenmiyor" if n else "veri yok")})
    return sonuc


def _yillik(getiriler: pd.Series) -> float:
    g = getiriler.dropna()
    if g.empty:
        return float("nan")
    return float((1 + g).prod() ** (12 / len(g)) - 1)


def _dusus(getiriler: pd.Series) -> float:
    e = (1 + getiriler.fillna(0)).cumprod()
    return float((e / e.cummax() - 1).min())


def ozet(aylik: pd.DataFrame) -> dict:
    if aylik.empty:
        return {}
    a = aylik
    fazla = a["al"] - a["evren"]
    ls = a["al"] - a["sat"]
    usd_al = (1 + a["al"]) / (1 + a["usd"]) - 1
    usd_xu = (1 + a["xu100"]) / (1 + a["usd"]) - 1

    def t_degeri(s):
        s = s.dropna()
        return round(float(s.mean() / (s.std(ddof=1) / math.sqrt(len(s)))), 2) if len(s) > 2 else None

    return {
        "ay_sayisi": int(len(a)), "bas": a["ay"].iloc[0], "bit": a["ay"].iloc[-1],
        "kat": {k: round(float((1 + a[k].fillna(0)).prod()), 2) for k in ("al", "evren", "xu100", "usd", "sat")},
        "yillik": {k: round(_yillik(a[k]), 4) for k in ("al", "evren", "xu100", "usd", "sat")},
        "yillik_usd": {"al": round(_yillik(usd_al), 4), "xu100": round(_yillik(usd_xu), 4)},
        "evrene_gore_yillik_fazla": round(_yillik(a["al"]) - _yillik(a["evren"]), 4),
        "xu100e_gore_yillik_fazla": round(_yillik(a["al"]) - _yillik(a["xu100"]), 4),
        "evreni_gecen_ay_orani": round(float((fazla > 0).mean()), 3),
        "fazla_getiri_t": t_degeri(fazla),
        "al_sat_farki_aylik": round(float(ls.mean()), 4),
        "al_sat_farki_t": t_degeri(ls),
        "en_buyuk_dusus": {k: round(_dusus(a[k]), 4) for k in ("al", "evren", "xu100")},
    }


# ---------------------------------------------------------------- calistirma

def _veriler(kesim: date | None = None):
    from mesa import temel as temel_mod
    from mesa import veri

    kodlar = hisse_kodlari()
    fiyatlar = {k: veri.fiyat_oku(k) for k in kodlar}
    fiyatlar = {k: v for k, v in fiyatlar.items() if v is not None and not v.empty}
    piyasa = {}
    for k in ("XU100", "USDTRY"):
        df = veri.fiyat_oku(k)
        if df is not None and not df.empty:
            piyasa[k] = df["kapanis"]
    piyasa = pd.DataFrame(piyasa).sort_index()
    temel = temel_mod.tablolar(kesim)
    if kesim is not None:
        kes = pd.Timestamp(kesim)
        fiyatlar = {k: v[v.index < kes] for k, v in fiyatlar.items()}
        piyasa = piyasa[piyasa.index < kes]
    kapanis = pd.DataFrame({k: v["kapanis"] for k, v in fiyatlar.items()}).sort_index()
    return fiyatlar, piyasa, temel, kapanis


def calistir() -> dict:
    """Aylik sinav (hold-out oncesi) + faktor raporu + bugunun siralamasi; yayina yazar."""
    from mesa import yayin

    a = _ayar()
    kesim = date.fromisoformat(ayarlar()["veri"]["holdout_baslangic"])
    maliyet = float(ayarlar()["backtest"]["maliyet"])
    bas = str(a.get("sinav_baslangic", "2015-01-01"))
    fiyatlar, piyasa, temel, kapanis = _veriler(kesim)
    p = panel(fiyatlar, piyasa, temel)
    secim = kullanilan()
    skor, _ = skorla(p[secim], min_faktor(len(secim)), agirliklar())
    bit = (pd.Timestamp(kesim) - pd.Timedelta(days=1)).date().isoformat()
    aylik = aylik_sinav(skor, kapanis, piyasa, bas, bit, maliyet)
    rapor = faktor_raporu(p, kapanis, bas, bit)
    yari = aylik["ay"].iloc[len(aylik) // 2] if len(aylik) else None
    tum, _ = skorla(p)
    karsilastirma = {
        "kullanilan": ozet(aylik),
        "esit_agirlik_3_faktor": ozet(aylik_sinav(skorla(p[secim], min_faktor(len(secim)))[0], kapanis,
                                                  piyasa, bas, bit, maliyet)),
        "tum_8_faktor": ozet(aylik_sinav(tum, kapanis, piyasa, bas, bit, maliyet)),
        "yalniz_momentum": ozet(aylik_sinav(skorla(p[["momentum"]], 1)[0], kapanis, piyasa, bas, bit,
                                            maliyet)),
        "ilk_yari": ozet(aylik[aylik["ay"] < yari]) if yari else {},
        "ikinci_yari": ozet(aylik[aylik["ay"] >= yari]) if yari else {},
    }
    sonuc = {"model": "faktor", "kullanilan": secim, "agirliklar": agirliklar(), "maliyet": maliyet, "sinav_donemi": [bas, bit],
             "hold_out": f"{kesim.isoformat()} sonrası kullanılmadı",
             "ozet": karsilastirma["kullanilan"], "karsilastirma": karsilastirma, "faktorler": rapor,
             "kurallar": {"al_oran": AL_ORAN, "guclu_oran": GUCLU_ORAN,
                          "min_faktor": min_faktor(len(secim)),
                          "yeniden_dengeleme": "aylık (ayın ilk işlem günü)"}}
    yayin.yaz_json("faktor.json", sonuc)
    yayin.yaz_tablo("faktor_aylik.parquet", aylik)
    return sonuc


def sinyal_tablosu(bas, bit) -> pd.DataFrame:
    """Gunluk sinyal gunlugu bicimi: tarih, kod, skor, ayarli_skor, sonuc, katkilar."""
    from mesa import sinyal

    fiyatlar, piyasa, temel, _ = _veriler(None)
    p = panel(fiyatlar, piyasa, temel)
    secim = kullanilan()
    skor, katki = skorla(p[secim], min_faktor(len(secim)), agirliklar())
    bas, bit = pd.Timestamp(bas), pd.Timestamp(bit)
    tarihler = skor.index.get_level_values("tarih")
    secim = (tarihler >= bas) & (tarihler <= bit)
    skor, katki = skor[secim], katki.loc[skor[secim].index]
    karar = kararlar(skor)
    rejim_piyasa = _rejim_piyasasi()
    rejim_gun = {t: sinyal.rejim_aktif_mi(rejim_piyasa, t.date())
                 for t in skor.index.get_level_values("tarih").unique()} if rejim_piyasa is not None else {}
    satirlar = []
    w = agirliklar()
    for (t, kod), s in skor.items():
        k = katki.loc[(t, kod)].dropna()
        # Katki = faktorun skora gercek payi (agirlik x sira); katkilar toplami skoru verir.
        wk = pd.Series({c: w.get(c, 1.0) for c in k.index}, dtype=float)
        k = k * wk / wk.sum() if wk.sum() > 0 else k
        en = k.reindex(k.abs().sort_values(ascending=False).index)[:3]
        sonuc = Sonuc.DEVRE_DISI.value if rejim_gun.get(t) else karar[(t, kod)]
        satirlar.append({"tarih": t, "kod": kod, "skor": round(float(s), 6),
                         "ayarli_skor": round(float(s), 6), "sonuc": sonuc,
                         "katkilar": json.dumps([[a, round(float(v), 3)] for a, v in en.items()])})
    return pd.DataFrame(satirlar)


def _rejim_piyasasi():
    from mesa import veri
    from mesa.ayarlar import tum_piyasa_serileri

    seriler = {}
    for k in tum_piyasa_serileri():
        df = veri.fiyat_oku(k)
        if df is not None and not df.empty:
            seriler[k] = df["kapanis"]
    return pd.DataFrame(seriler).sort_index() if seriler else None
