"""M7 - Walk-forward backtest. SORUMLU: B (motor, gorev B-6), A (metrikler, hold-out).

Kurallar (Kapsam belgesi "Degerlendirme motoru ve walk-forward backtest"):
- Egitim 3 yil, test 6 ay, 6 ay kaydirma.
- Sinyal ertesi gunun ACILIS fiyatiyla islenir.
- Cikis: SAT, S<=0, zarar-kes (2 x ATR) veya 20 islem gunu.
- Islem basi risk %1; toplam maruziyet <= %100; aciga satis yok.
- Maliyet yon basina %0,2. Bostaki nakit politika faizi kadar kazanir (makro veri yoksa 0).

Not (entegrasyon, A): B'nin motor iskeleti mesa_rolB_Kerem/backtest.py'de. Sinyal motoruna
baglanabilmesi icin pencere, simulasyon ve ozsermaye fonksiyonlari burada yazildi.
Ozsermaye egrisi kapanan islemlerle (gerceklesen kar/zarar) guncellenir.
"""

import json
import math
import os
import warnings
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from mesa import db, sinyal
from mesa.ayarlar import ayarlar
from mesa.tipler import Islem, Karar, Karne, Metrikler, Sonuc

AL = (Sonuc.GUCLU_AL, Sonuc.TEMKINLI_AL)


# ---------------------------------------------------------------- B: motor

def pencereler(baslangic: str, bitis: str) -> list[tuple[str, str, str, str]]:
    """(egitim_bas, egitim_bit, test_bas, test_bit) listesi.

    Son test penceresi veri bitisini asarsa (en az 4 hafta kaldiysa) bitis tarihine kisaltilir.
    """
    c = ayarlar()["backtest"]
    eb = pd.Timestamp(baslangic)
    son = pd.Timestamp(bitis)
    gun = pd.Timedelta(days=1)
    sonuc = []
    while True:
        ebit = eb + pd.DateOffset(years=int(c["egitim_yil"])) - gun
        tb = ebit + gun
        tbit = tb + pd.DateOffset(months=int(c["test_ay"])) - gun
        if tb > son:
            break
        if tbit > son:
            if (son - tb).days < 28:
                break
            tbit = son
        sonuc.append(tuple(t.date().isoformat() for t in (eb, ebit, tb, tbit)))
        eb = eb + pd.DateOffset(months=int(c["test_ay"]))
    return sonuc


def _atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    onceki = df["kapanis"].shift(1)
    tr = pd.concat([df["yuksek"] - df["dusuk"], (df["yuksek"] - onceki).abs(),
                    (df["dusuk"] - onceki).abs()], axis=1).max(axis=1)
    return tr.rolling(n, min_periods=n).mean()


def islemleri_simule_et(sinyaller: pd.DataFrame, fiyatlar: dict[str, pd.DataFrame]) -> list[Islem]:
    """Sinyallere gore al-sat yapilmis gibi hesaplar; her islemi kaydeder.

    sinyaller: sutunlar tarih, kod, ayarli_skor, sonuc.
    """
    if sinyaller is None or sinyaller.empty:
        return []
    cb, cs = ayarlar()["backtest"], ayarlar()["sinyal"]
    maliyet, max_tut = float(cb["maliyet"]), int(cb["max_tutma_gun"])
    risk, zk = float(cs["risk_payi"]), float(cs["zarar_kes_atr"])

    acilis, dusuk, kapanis, atr = {}, {}, {}, {}
    for kod, df in fiyatlar.items():
        if df is None or df.empty:
            continue
        acilis[kod] = df["acilis"].to_dict()
        dusuk[kod] = df["dusuk"].to_dict()
        kapanis[kod] = df["kapanis"].to_dict()
        atr[kod] = _atr(df).to_dict()

    sig = sinyaller.copy()
    sig["tarih"] = pd.to_datetime(sig["tarih"])
    sinyal_tablosu = {(r.tarih, r.kod): (r.sonuc, r.ayarli_skor) for r in sig.itertuples()}
    tum_gunler = sorted(set().union(*[set(v) for v in kapanis.values()]) if kapanis else set())
    bas, son = sig["tarih"].min(), sig["tarih"].max()
    gunler = [t for t in tum_gunler if bas <= t <= son + pd.Timedelta(days=10)]

    def kapat(kod: str, poz: dict, t, fiyat: float, neden: str) -> Islem:
        getiri = fiyat * (1 - maliyet) / (poz["fiyat"] * (1 + maliyet)) - 1.0
        return Islem(kod=kod, giris_tarihi=poz["tarih"].date(), giris_fiyati=round(poz["fiyat"], 4),
                     cikis_tarihi=t.date(), cikis_fiyati=round(float(fiyat), 4),
                     getiri=round(getiri, 6), cikis_nedeni=neden, agirlik=round(poz["agirlik"], 6))

    acik: dict[str, dict] = {}
    bekleyen_giris: dict[str, float] = {}   # kod -> sinyal gunundeki ATR
    bekleyen_cikis: dict[str, str] = {}
    islemler: list[Islem] = []
    for t in gunler:
        # 1) Bir onceki gunun kararlari bugunun acilisinda islenir.
        for kod in list(bekleyen_cikis):
            px = acilis.get(kod, {}).get(t)
            if kod in acik and px == px and px is not None:
                islemler.append(kapat(kod, acik.pop(kod), t, px, bekleyen_cikis.pop(kod)))
        for kod, atr_v in list(bekleyen_giris.items()):
            px = acilis.get(kod, {}).get(t)
            bekleyen_giris.pop(kod)
            if kod in acik or px is None or px != px or not atr_v or atr_v != atr_v or px <= 0:
                continue
            kapasite = 1.0 - sum(p["agirlik"] for p in acik.values())
            pay = min(risk / (zk * atr_v / px), kapasite)
            if pay > 0.001:
                acik[kod] = {"tarih": t, "fiyat": float(px), "stop": float(px - zk * atr_v),
                             "gun": 0, "agirlik": pay}
        # 2) Gun icinde zarar-kes.
        for kod in list(acik):
            poz = acik[kod]
            lo = dusuk.get(kod, {}).get(t)
            if lo is not None and lo == lo and lo <= poz["stop"]:
                ac = acilis[kod].get(t, poz["stop"])
                cikis = min(ac, poz["stop"]) if ac == ac else poz["stop"]
                islemler.append(kapat(kod, acik.pop(kod), t, cikis, "zarar-kes"))
                bekleyen_cikis.pop(kod, None)
        # 3) Gun sonu sinyaller: cikis ve giris kararlari ertesi gune.
        for kod, poz in acik.items():
            if t not in kapanis.get(kod, {}):
                continue
            poz["gun"] += 1
            sonuc, skor = sinyal_tablosu.get((t, kod), (None, None))
            if sonuc == Sonuc.SAT:
                bekleyen_cikis[kod] = "SAT"
            elif skor is not None and skor <= 0:
                bekleyen_cikis[kod] = "skor<=0"
            elif poz["gun"] >= max_tut:
                bekleyen_cikis[kod] = "sure"
        if t <= son:
            for kod in kapanis:
                sonuc, _ = sinyal_tablosu.get((t, kod), (None, None))
                if sonuc in AL and kod not in acik:
                    bekleyen_giris[kod] = atr[kod].get(t)
    # Donem sonunda acik kalanlar son kapanisla kapatilir.
    for kod, poz in list(acik.items()):
        gecerli = [d for d in kapanis[kod] if d <= gunler[-1]] if gunler else []
        if gecerli:
            t = max(gecerli)
            islemler.append(kapat(kod, poz, t, kapanis[kod][t], "sure"))
    return sorted(islemler, key=lambda i: (i.cikis_tarihi, i.kod))


def ozsermaye_egrisi(islemler: list[Islem], baslangic_sermaye: float = 100_000,
                     gunler: pd.DatetimeIndex | None = None,
                     nakit_faiz: pd.Series | None = None) -> pd.Series:
    """Gunluk ozsermaye serisi (kapanan islemlerin payiyla bilesik).

    nakit_faiz: yillik faiz (ondalik, gunluk seri). Verilirse pozisyonda olmayan sermaye payi her
    islem gunu (1+r)^(1/252)-1 kazanir; verilmezse nakit 0 getirir (eski davranis).
    """
    if gunler is None:
        if not islemler:
            return pd.Series([baslangic_sermaye], index=pd.DatetimeIndex([pd.Timestamp.today().normalize()]))
        gunler = pd.bdate_range(min(i.giris_tarihi for i in islemler),
                                max(i.cikis_tarihi for i in islemler))
    degisim = pd.Series(1.0, index=gunler)
    acik_pay = pd.Series(0.0, index=gunler)
    for i in islemler:
        t = pd.Timestamp(i.cikis_tarihi)
        konum = degisim.index.searchsorted(t)
        pay = i.agirlik if i.agirlik > 0 else 0.05
        if konum < len(degisim):
            degisim.iloc[konum] *= 1.0 + pay * i.getiri
        acik_pay[(acik_pay.index >= pd.Timestamp(i.giris_tarihi)) & (acik_pay.index < t)] += pay
    if nakit_faiz is not None and len(nakit_faiz):
        r = nakit_faiz.reindex(gunler).ffill().fillna(0.0).clip(lower=0.0)
        gunluk_faiz = (1.0 + r) ** (1.0 / 252.0) - 1.0
        degisim *= 1.0 + (1.0 - acik_pay.clip(upper=1.0)) * gunluk_faiz
    return (baslangic_sermaye * degisim.cumprod()).rename("strateji")


def risksiz_gunluk(nakit_faiz: pd.Series | None) -> pd.Series | None:
    """Sharpe icin gunluk risksiz getiri (nakit getirisi eklenen egride Sharpe fazla getiriden)."""
    if nakit_faiz is None or not len(nakit_faiz):
        return None
    return (1.0 + nakit_faiz.clip(lower=0.0)) ** (1.0 / 252.0) - 1.0


# ---------------------------------------------------------------- A: metrikler ve hold-out

def metrikleri_hesapla(egri: pd.Series, islemler: list[Islem], risksiz: pd.Series | None = None) -> Metrikler:
    """Isabet, kar faktoru, Sharpe (risksize gore), max dusus, islem sayisi."""
    getiriler = np.array([i.getiri for i in islemler], dtype=float)
    isabet = float((getiriler > 0).mean()) if len(getiriler) else 0.0
    kazanc = getiriler[getiriler > 0].sum()
    kayip = -getiriler[getiriler < 0].sum()
    kar_faktoru = float(kazanc / kayip) if kayip > 0 else (99.0 if kazanc > 0 else 0.0)
    gunluk = egri.pct_change().dropna()
    if risksiz is not None and len(risksiz):
        gunluk = gunluk - risksiz.reindex(gunluk.index).fillna(0.0)
    std = gunluk.std(ddof=1)
    # std ~0 (or. yalniz faiz kazanan egri): yuvarlama gurultusu Sharpe uretmesin
    sharpe = float(gunluk.mean() / std * math.sqrt(252)) if len(gunluk) > 1 and std > 1e-12 else 0.0
    max_dusus = float((egri / egri.cummax() - 1.0).min()) if len(egri) else 0.0
    return Metrikler(isabet_orani=round(isabet, 4), kar_faktoru=round(kar_faktoru, 4),
                     sharpe=round(sharpe, 4), max_dusus=round(max_dusus, 4),
                     islem_sayisi=len(islemler))


def _karistir(sinyaller: pd.DataFrame, rng: np.random.Generator) -> pd.DataFrame:
    """Her hissenin (sonuc, skor) ciftlerini tarihler arasinda karistirir; sayilar korunur."""
    parcalar = []
    for _, g in sinyaller.groupby("kod", sort=False):
        g = g.copy()
        sira = rng.permutation(len(g))
        g["sonuc"] = g["sonuc"].to_numpy()[sira]
        g["ayarli_skor"] = g["ayarli_skor"].to_numpy()[sira]
        parcalar.append(g)
    return pd.concat(parcalar)


def rastgele_sonuclar(sinyaller: pd.DataFrame, fiyatlar: dict[str, pd.DataFrame],
                      n: int | None = None,
                      gunler: pd.DatetimeIndex | None = None) -> list[tuple[float, float]]:
    """n rastgele strateji: (Sharpe, toplam getiri %) listesi."""
    n = int(n or os.getenv("MESA_RASTGELE", ayarlar()["backtest"]["rastgele_simulasyon"]))
    rng = np.random.default_rng(int(ayarlar()["degerlendirme"]["tohum"]))
    nakit = _nakit(gunler)            # strateji ile ayni nakit kurali: adil kiyas
    risksiz = risksiz_gunluk(nakit)
    sonuc = []
    for _ in range(n):
        islemler = islemleri_simule_et(_karistir(sinyaller, rng), fiyatlar)
        egri = ozsermaye_egrisi(islemler, gunler=gunler, nakit_faiz=nakit)
        m = metrikleri_hesapla(egri, islemler, risksiz)
        sonuc.append((m.sharpe, round((float(egri.iloc[-1]) / float(egri.iloc[0]) - 1) * 100, 4)))
    return sonuc


def rastgele_kiyas(sinyaller: pd.DataFrame, n: int = 1000,
                   fiyatlar: dict[str, pd.DataFrame] | None = None) -> list[float]:
    """Sinyalleri karistirip n kez backtest; Sharpe dagilimini dondurur."""
    if fiyatlar is None:
        from mesa import veri
        fiyatlar = {k: veri.fiyat_oku(k) for k in sinyaller["kod"].unique()}
    return [s for s, _ in rastgele_sonuclar(sinyaller, fiyatlar, n)]


# ---------------------------------------------------------------- Sinyal uretimi (backtest icin)

def rejim_serisi(piyasa: pd.DataFrame) -> pd.Series:
    """sinyal.rejim_aktif_mi'nin tum tarihler icin vektorel karsiligi."""
    c = ayarlar()["sinyal"]
    n = int(c["sok_sure_gun"])
    bayrak = pd.Series(False, index=piyasa.index)
    if "VIX" in piyasa:
        bayrak |= piyasa["VIX"].ffill() > float(c["vix_rejim"])
    if "XU100" in piyasa:
        xu = piyasa["XU100"].dropna()
        r = (xu / xu.shift(n) - 1.0).reindex(piyasa.index).ffill()
        bayrak |= r <= float(c["xu100_sok"])
    if "USDTRY" in piyasa:
        usd = piyasa["USDTRY"].dropna()
        r = (usd / usd.shift(n) - 1.0).reindex(piyasa.index).ffill()
        bayrak |= r >= float(c["usdtry_sok"])
    return bayrak.fillna(False)


def sinyal_tablosu(baglam, agirliklar: dict[str, float], ic_isaretleri: dict[str, int],
                   bas: str | date, bit: str | date, karneler: list[Karne] | None = None) -> pd.DataFrame:
    """[bas, bit] araligindaki her gun ve hisse icin sinyal (sinyal.sinyal_hesapla ile)."""
    tarihler = baglam.yuzdelik.index.get_level_values("tarih")
    maske = (tarihler >= pd.Timestamp(bas)) & (tarihler <= pd.Timestamp(bit))
    p = baglam.yuzdelik.loc[maske, [k for k in agirliklar if k in baglam.yuzdelik.columns]]
    gun_listesi = pd.DatetimeIndex(np.unique(tarihler[maske]))
    rejim = rejim_serisi(baglam.piyasa)
    rejim_gun = (rejim.reindex(rejim.index.union(gun_listesi)).ffill().reindex(gun_listesi)
                 .fillna(False).astype(bool).to_dict()) if len(rejim) else {}
    rejim_tablosu = baglam.rejim
    oynaklik = {kod: sinyal.oynaklik_olcutleri(df["kapanis"]) for kod, df in baglam.fiyatlar.items()}
    kosullu_var = bool(karneler) and any(k.karar == Karar.KOSULLU for k in karneler)
    # Dalga 3 haber filtresi: agirligi olmasa da, olagan disi olumsuz haber (z <= esik) gunu
    # GUCLU AL'i TEMKINLI AL'a indirir. Yalniz frenler, hicbir zaman alim sinyali uretmez.
    veto_z = float(ayarlar()["sinyal"].get("haber_veto_z", -1.0))
    haber_z = (baglam.z["haber_skoru"] if "haber_skoru" in baglam.z.columns
               else pd.Series(dtype=float))
    # Grup 3 tuzak bayragi: kar olagan disi kotulesiyorsa (z <= esik) AL -> "Tuzak riski".
    tuzak_z = float(ayarlar()["sinyal"].get("tuzak_z", -1.0))
    kar_z = (baglam.z["kar_buyume"] if "kar_buyume" in baglam.z.columns
             else pd.Series(dtype=float))
    satirlar = []
    for (t, kod), satir in p.iterrows():
        s20, med = oynaklik[kod]
        w = agirliklar
        if kosullu_var:
            etiket = set()
            if t in rejim_tablosu.index:
                etiket = {v for v in rejim_tablosu.loc[t].tolist() if isinstance(v, str)}
            w = sinyal.etkin_agirliklar(agirliklar, karneler, etiket)
        rj = bool(rejim_gun.get(t, False))
        hz = haber_z.get((t, kod), np.nan) if len(haber_z) else np.nan
        hb = (-1.0 if hz <= veto_z else 0.0) if np.isfinite(hz) else None
        kz = kar_z.get((t, kod), np.nan) if len(kar_z) else np.nan
        sg = sinyal.sinyal_hesapla(kod, t.date(), satir.to_dict(), ic_isaretleri, w,
                                   float(s20.get(t, np.nan)), float(med.get(t, np.nan)), rj,
                                   tuzak=bool(np.isfinite(kz) and kz <= tuzak_z), haber=hb)
        satirlar.append({"tarih": t, "kod": kod, "skor": sg.skor, "ayarli_skor": sg.ayarli_skor,
                         "sonuc": sg.sonuc.value, "katkilar": json.dumps(sg.katkilar, ensure_ascii=False)})
    return pd.DataFrame(satirlar, columns=["tarih", "kod", "skor", "ayarli_skor", "sonuc", "katkilar"])


def pencere_agirliklari(baglam, egitim: tuple[str, str], anahtar) -> tuple[dict[str, float], dict[str, int]]:
    """Pencere ici hizli secim: egitim doneminde Test 1 ve Test 3'u gecen degiskenler.

    Tam degerlendirme (permutasyon, Test 7) her pencerede tekrarlanmaz; secim ve agirliklar
    yalniz egitim verisiyle yapilir, test donemine bakilmaz.
    """
    from mesa import agirlik, degerlendirme

    c = ayarlar()["degerlendirme"]
    tarihler = baglam.z.index.get_level_values("tarih")
    maske = (tarihler >= pd.Timestamp(egitim[0])) & (tarihler <= pd.Timestamp(egitim[1]))
    karneler, isaretler = [], {}
    yontem = degerlendirme._yontem_haritasi(baglam)
    for d in baglam.z.columns:
        with degerlendirme.olcum_yontemi(yontem.get(d, degerlendirme.ic_yontemi())):
            ic = degerlendirme._egitim_ic(baglam, anahtar, egitim, d)
            if abs(ic) < float(c["ic_esik"]):
                continue
            oran, tut = degerlendirme.test3_istikrar(baglam.z.loc[maske, d], baglam.getiri)
        if oran >= float(c["istikrar_oran"]) and tut >= float(c["isaret_tutarlilik"]):
            karneler.append(Karne(d, ic=ic, istikrar=oran, isaret_tutarlilik=tut, karar=Karar.AKTIF))
            isaretler[d] = 1 if ic > 0 else -1
    return agirlik.agirliklari_hesapla(karneler), isaretler


def canli_agirliklar(baglam, karneler: list[Karne], kesim=None) -> tuple[dict, dict, str]:
    """Canli sinyalin agirliklari (SWOT tur 3: backtest-canli tutarliligi).

    Resmi 7-test kapisindan gecen degisken varsa onlar kullanilir ('kapi'). Yoksa backtest'in
    her pencerede yaptigi secimin AYNISI, hold-out oncesi son egitim penceresinde yapilir
    ('pencere'). Boylece canli sinyal, gecmiste dogrulanan yontemle uretilir; hold-out'a
    yine dokunulmaz.
    """
    w = {k.degisken_id: k.agirlik for k in karneler if k.agirlik > 0}
    if w:
        return w, {k.degisken_id: (1 if k.ic > 0 else -1) for k in karneler if k.agirlik > 0}, "kapi"
    tarihler = baglam.z.index.get_level_values("tarih")
    if not len(tarihler):
        return {}, {}, "yok"
    son = pd.Timestamp(kesim) - pd.Timedelta(days=1) if kesim else tarihler.max()
    son = min(son, tarihler.max())
    bas = son - pd.DateOffset(years=int(ayarlar()["backtest"]["egitim_yil"]))
    w, isaret = pencere_agirliklari(baglam, (bas.date().isoformat(), son.date().isoformat()), "canli")
    return w, isaret, ("pencere" if w else "yok")


def walk_forward(baglam) -> dict:
    """Tum pencerelerde sinyal + simulasyon. Donus: sinyaller, islemler, egri, metrik, pencere sayisi."""
    tarihler = baglam.z.index.get_level_values("tarih")
    pen = pencereler(tarihler.min().date().isoformat(), tarihler.max().date().isoformat())
    parcalar = []
    for no, (eb, ebit, tb, tbit) in enumerate(pen):
        w, isaret = pencere_agirliklari(baglam, (eb, ebit), no)
        if w:
            parcalar.append(sinyal_tablosu(baglam, w, isaret, tb, tbit))
    sinyaller = pd.concat(parcalar, ignore_index=True) if parcalar else pd.DataFrame(
        columns=["tarih", "kod", "skor", "ayarli_skor", "sonuc", "katkilar"])
    islemler = islemleri_simule_et(sinyaller, baglam.fiyatlar)
    if pen:
        gunler = pd.bdate_range(pen[0][2], pen[-1][3])
    else:
        gunler = None
    nakit = _nakit(gunler)
    egri = ozsermaye_egrisi(islemler, gunler=gunler, nakit_faiz=nakit)
    return {"sinyaller": sinyaller, "islemler": islemler, "egri": egri,
            "metrik": metrikleri_hesapla(egri, islemler, risksiz_gunluk(nakit)),
            "pencere_sayisi": len(pen), "nakit_faizli": nakit is not None}


def _nakit(gunler: pd.DatetimeIndex | None) -> pd.Series | None:
    """Politika faizi varsa nakit getirisi serisi; yoksa None (nakit %0)."""
    if gunler is None or len(gunler) == 0:
        return None
    from mesa import makro

    try:
        faiz = makro.nakit_faizi(gunler)
    except Exception:   # makro tablo/CSV okunamadi: eski davranis
        return None
    return faiz if float(faiz.abs().sum()) > 0 else None


def _kilit_yolu():
    return db.veritabani_yolu().parent / "holdout_kilit.json"


def holdout_calistir(baglam=None, agirliklar: dict[str, float] | None = None,
                     ic_isaretleri: dict[str, int] | None = None) -> Metrikler:
    """Hold-out donemini YALNIZ BIR KEZ calistirir; ikinci denemede uyarir ve kaydeder.

    Agirliklar hold-out baslangicindan onceki veriyle belirlenir (verilmezse pencere ici hizli
    secimle). Sonuc ve go / no-go karari data/holdout_kilit.json'a yazilir.
    """
    yol = _kilit_yolu()
    simdi = datetime.now().isoformat(timespec="seconds")
    if yol.exists():
        kayit = json.loads(yol.read_text(encoding="utf-8"))
        kayit.setdefault("tekrar_denemeleri", []).append(simdi)
        yol.write_text(json.dumps(kayit, ensure_ascii=False, indent=2), encoding="utf-8")
        warnings.warn(f"Hold-out {kayit['tarih']} tarihinde zaten calistirildi; yeniden "
                      "calistirilmadi. Bu deneme kayda gecti.", stacklevel=2)
        m = kayit["metrikler"]
        return Metrikler(**{k: m[k] for k in ("isabet_orani", "kar_faktoru", "sharpe",
                                              "max_dusus", "islem_sayisi")})
    from mesa import degerlendirme

    v = ayarlar()["veri"]
    hb, hbit = date.fromisoformat(v["holdout_baslangic"]), date.fromisoformat(v["holdout_bitis"])
    b = baglam or degerlendirme.baglam_olustur(kesim=hbit + timedelta(days=1))
    if agirliklar is None:
        ilk = b.z.index.get_level_values("tarih").min().date()
        agirliklar, ic_isaretleri = pencere_agirliklari(
            b, (ilk.isoformat(), (hb - timedelta(days=1)).isoformat()), "holdout")
    sinyaller = sinyal_tablosu(b, agirliklar, ic_isaretleri or {}, hb, hbit)
    islemler = islemleri_simule_et(sinyaller, b.fiyatlar)
    gunler = pd.bdate_range(hb, hbit)
    nakit = _nakit(gunler)
    egri = ozsermaye_egrisi(islemler, gunler=gunler, nakit_faiz=nakit)
    m = metrikleri_hesapla(egri, islemler, risksiz_gunluk(nakit))
    kullanilir = m.sharpe > 0.7 and m.kar_faktoru > 1.3 and m.islem_sayisi > 100
    kayit = {"tarih": simdi, "donem": [hb.isoformat(), hbit.isoformat()],
             "metrikler": m.__dict__, "karar": "kullanılır" if kullanilir else "kullanılmaz",
             "agirliklar": agirliklar}
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(json.dumps(kayit, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return m
