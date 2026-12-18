"""Servis katmani: arayuzun ve komut satirinin cagirdigi TEK giris noktasi. SORUMLU: A.

D (arayuz) yalniz bu dosyadaki fonksiyonlari kullanir.
Yayinlanmis gercek veri (mesa.yayin) bulunamazsa ornek_* fonksiyonlari sahte veri dondurur ve
servis.ORNEK_MOD True doner; arayuz bunu kullaniciya bildirir.
"""

import json
from dataclasses import asdict
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
from sqlalchemy import text

from mesa import yayin
from mesa.ayarlar import ayarlar, bugun, hisse_kodlari
from mesa.tipler import Karar, Karne, Metrikler, Sinyal, Sonuc



def _ornek_mi() -> bool:
    """Yayinlanmis veri yoksa ornek mod. Yayin okumasi 15 dk onbelleklenir; bu yuzden
    calisan uygulama yeni veri yayinlandiginda yeniden baslatilmadan gercek moda gecer."""
    return not yayin.mevcut_mu()


def __getattr__(ad: str):
    # servis.ORNEK_MOD her okunusta yeniden hesaplanir (arayuz bunu kullanir).
    if ad == "ORNEK_MOD":
        return _ornek_mi()
    raise AttributeError(f"module 'mesa.servis' has no attribute {ad!r}")


# ---------- Arayuzun kullandigi fonksiyonlar ----------

def gunun_sinyalleri() -> list[Sinyal]:
    """Pano sayfasi: 20 hissenin bugunku sinyali."""
    return _ornek_sinyaller() if _ornek_mi() else _gercek_sinyaller()


def hisse_gecmisi(kod: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Hisse detayi: (fiyat tablosu, gecmis sinyaller tablosu)."""
    return _ornek_gecmis(kod) if _ornek_mi() else _gercek_gecmis(kod)


def karneler() -> list[Karne]:
    """Karne sayfasi."""
    return _ornek_karneler() if _ornek_mi() else _gercek_karneler()


def backtest_ozeti() -> tuple[pd.Series, Metrikler]:
    """Backtest sayfasi: (ozsermaye egrisi, metrikler).

    Gercek modda egri iki sutunlu bir tablodur: strateji (ozsermaye) ve xu100 (endeks).
    """
    return _ornek_backtest() if _ornek_mi() else _gercek_backtest()


def durum() -> dict:
    """Son guncelleme, veri tarihi, rejim bayragi ve hold-out sonucu (meta.json)."""
    return yayin.oku_json("meta.json", {}) or {}


# ---------- Komut satirinin kullandigi fonksiyonlar ----------

def _karne_sozluk(k: Karne) -> dict:
    d = asdict(k)
    d["karar"] = k.karar.value
    d["marjinal_guven_araligi"] = list(k.marjinal_guven_araligi)
    return d


def _karne_nesne(d: dict) -> Karne:
    d = dict(d)
    d["karar"] = Karar(d.get("karar", "RED"))
    d["marjinal_guven_araligi"] = tuple(d.get("marjinal_guven_araligi", (0.0, 0.0)))
    alanlar = Karne.__dataclass_fields__
    return Karne(**{k: v for k, v in d.items() if k in alanlar})


def _holdout_kesimi() -> date | None:
    """Hold-out calismadan once degerlendirme hold-out donemine dokunmaz."""
    from mesa import backtest

    if backtest._kilit_yolu().exists():
        return None
    return date.fromisoformat(ayarlar()["veri"]["holdout_baslangic"])


def degerlendirmeyi_calistir() -> None:
    """Ozellikler, 7 test, karneler ve agirliklar; sonuclar yayina ve veritabanina yazilir."""
    from mesa import db, degerlendirme

    kesim = _holdout_kesimi()
    onceki = (yayin.oku_json("agirliklar.json", {}, yerel=True) or {}).get("agirliklar")
    b = degerlendirme.baglam_olustur(kesim=kesim)
    karne_listesi = degerlendirme.karneleri_uret(b, onceki)
    yayin.yaz_json("karneler.json", [_karne_sozluk(k) for k in karne_listesi])
    golge, golge_isaret = degerlendirme.golge_agirliklari(karne_listesi)
    from mesa import backtest

    w, isaret, kaynak = backtest.canli_agirliklar(b, karne_listesi, kesim)
    yayin.yaz_json("agirliklar.json", {
        "agirliklar": w,
        "isaretler": isaret,
        "agirlik_kaynagi": kaynak,
        "golge": golge,
        "golge_isaretler": golge_isaret,
        "kesim": kesim.isoformat() if kesim else None,
        "tarih": datetime.now().isoformat(timespec="seconds"),
    })
    gun = bugun().isoformat()
    db.tablolari_olustur()
    with db.baglanti().begin() as baglan:
        baglan.execute(text(
            "INSERT OR REPLACE INTO karne (degisken_id, calisma_tarihi, ic, q_degeri, istikrar, "
            "isaret_tutarlilik, en_iyi_ufuk, tekrar_ile, marjinal_sharpe_farki, karar, agirlik) "
            "VALUES (:degisken_id, :calisma_tarihi, :ic, :q_degeri, :istikrar, :isaret_tutarlilik, "
            ":en_iyi_ufuk, :tekrar_ile, :marjinal_sharpe_farki, :karar, :agirlik)"),
            [{**{a: getattr(k, a) for a in ("degisken_id", "ic", "q_degeri", "istikrar",
                                            "isaret_tutarlilik", "en_iyi_ufuk", "tekrar_ile",
                                            "marjinal_sharpe_farki", "agirlik")},
              "karar": k.karar.value, "calisma_tarihi": gun} for k in karne_listesi])
    for k in karne_listesi:
        print(f"  {k.degisken_id:20s} IC={k.ic:+.4f} q={k.q_degeri:.4f} {k.karar.value:15s} "
              f"w={k.agirlik:.3f} veri={k.veri_durumu} ({k.gozlem_gun} gun)")


def backtesti_calistir(holdout: bool = False) -> None:
    """Walk-forward raporu ya da (holdout=True) tek seferlik hold-out testi."""
    from mesa import backtest, db, degerlendirme

    if holdout:
        ag = yayin.oku_json("agirliklar.json", {}, yerel=True) or {}
        resmi = ag.get("kesim") == ayarlar()["veri"]["holdout_baslangic"] and ag.get("agirliklar")
        m = backtest.holdout_calistir(agirliklar=ag["agirliklar"] if resmi else None,
                                      ic_isaretleri=ag.get("isaretler") if resmi else None)
        kayit = json.loads(backtest._kilit_yolu().read_text(encoding="utf-8"))
        yayin.yaz_json("holdout.json", kayit)
        print(f"  Hold-out: Sharpe={m.sharpe} kar faktoru={m.kar_faktoru} islem={m.islem_sayisi} "
              f"-> {kayit['karar']}")
        return

    kesim = date.fromisoformat(ayarlar()["veri"]["holdout_baslangic"])
    b = degerlendirme.baglam_olustur(kesim=kesim)
    sonuc = backtest.walk_forward(b)
    egri: pd.Series = sonuc["egri"]
    rastgele = backtest.rastgele_sonuclar(sonuc["sinyaller"], b.fiyatlar, gunler=egri.index)
    m: Metrikler = sonuc["metrik"]
    m.rastgele_dagilim = [g for _, g in rastgele]
    xu = b.piyasa["XU100"] if "XU100" in b.piyasa else pd.Series(dtype=float)
    tablo = pd.DataFrame({"strateji": egri,
                          "xu100": xu.reindex(xu.index.union(egri.index)).ffill().reindex(egri.index)})
    tablo.index.name = "tarih"
    yayin.yaz_tablo("backtest_egri.parquet", tablo.reset_index())
    rastgele_sharpe = [s for s, _ in rastgele]
    yayin.yaz_json("backtest.json", {
        **{a: getattr(m, a) for a in ("isabet_orani", "kar_faktoru", "sharpe", "max_dusus",
                                      "islem_sayisi", "rastgele_dagilim")},
        "rastgele_sharpe": rastgele_sharpe,
        "rastgele_sharpe_yuzdelik": float(np.mean(np.array(rastgele_sharpe) <= m.sharpe))
        if rastgele_sharpe else None,
        "pencere_sayisi": sonuc["pencere_sayisi"],
        "donem": [egri.index.min().date().isoformat(), egri.index.max().date().isoformat()],
        "maliyet": ayarlar()["backtest"]["maliyet"],
        "nakit_faizli": bool(sonuc.get("nakit_faizli")),
        "tarih": datetime.now().isoformat(timespec="seconds"),
    })
    db.tablolari_olustur()
    with db.baglanti().begin() as baglan:
        calisma = baglan.execute(text(
            "INSERT INTO backtest_calisma (tarih, tur, parametreler, metrikler) "
            "VALUES (:tarih, 'walk-forward', :p, :m)"),
            {"tarih": bugun().isoformat(), "p": json.dumps(ayarlar()["backtest"]),
             "m": json.dumps({k: v for k, v in m.__dict__.items() if k != "rastgele_dagilim"})})
        cid = calisma.lastrowid
        if sonuc["islemler"]:
            baglan.execute(text(
                "INSERT INTO islem (calisma_id, kod, giris_tarihi, giris_fiyati, cikis_tarihi, "
                "cikis_fiyati, getiri, cikis_nedeni) VALUES (:cid, :kod, :gt, :gf, :ct, :cf, :g, :n)"),
                [{"cid": cid, "kod": i.kod, "gt": i.giris_tarihi.isoformat(), "gf": i.giris_fiyati,
                  "ct": i.cikis_tarihi.isoformat(), "cf": i.cikis_fiyati, "g": i.getiri,
                  "n": i.cikis_nedeni} for i in sonuc["islemler"]])
    print(f"  Walk-forward: {sonuc['pencere_sayisi']} pencere, {m.islem_sayisi} islem, "
          f"Sharpe={m.sharpe}, kar faktoru={m.kar_faktoru}, max dusus={m.max_dusus}")


def gunluk_calistir() -> None:
    """Yeni gunu indirir, sinyalleri uretir, sinyal gunlugune ekler ve yayin dosyalarini yazar.

    Sinyal gunlugu yalniz eklenerek buyur: gecmis gunlerin sinyali bir daha degismez. Tek istisna
    gunlukteki EN SON gundur: o gun her calismada yeniden hesaplanir, cunku gun icinde (yarim mumla)
    ya da eski ayarlarla yazilmis olabilir ve uzerine henuz islem acilmamistir. Gunluk bossa son bir yil, mevcut agirliklarla "geri hesap" olarak doldurulur.
    """
    from mesa import backtest, db, degerlendirme, veri

    veri.hepsini_guncelle(date.fromisoformat(ayarlar()["veri"]["baslangic"]))
    ag = yayin.oku_json("agirliklar.json", None, yerel=True)
    if not ag:
        degerlendirmeyi_calistir()
        ag = yayin.oku_json("agirliklar.json", {}, yerel=True)
    karne_listesi = [_karne_nesne(d) for d in yayin.oku_json("karneler.json", [], yerel=True)]
    b = degerlendirme.baglam_olustur()
    tarihler = b.yuzdelik.index.get_level_values("tarih")
    son_gun = tarihler.max()

    gunluk = yayin.oku_tablo("sinyaller.parquet", yerel=True)
    model = ayarlar()["sinyal"].get("model", "kanit")
    if gunluk is not None and not gunluk.empty:
        # Model degistiyse eski modelin satirlari gunlukten cikar; son bir yil yeni modelle
        # "geri hesap" olarak yeniden uretilir (ayni hissede iki farkli modelin skoru karismaz).
        eski_model = gunluk["model"] if "model" in gunluk.columns else pd.Series("kanit", index=gunluk.index)
        if (eski_model.fillna("kanit") != model).any():
            print(f"  Sinyal gunlugu {model} modeline gore yeniden hesaplaniyor (son 1 yil)")
            gunluk = gunluk.iloc[0:0]
            with db.baglanti().begin() as baglan:
                baglan.execute(text("DELETE FROM sinyal"))
    if gunluk is None or gunluk.empty:
        bas = son_gun - pd.Timedelta(days=365)
    else:
        gunluk["tarih"] = pd.to_datetime(gunluk["tarih"])
        # Fiyati artik olmayan gunler (silinmis yarim mumla uretilmis) gunlukten de cikar.
        gunluk = gunluk[gunluk["tarih"] <= son_gun]
        with db.baglanti().begin() as baglan:
            baglan.execute(text("DELETE FROM sinyal WHERE tarih > :t"),
                           {"t": pd.Timestamp(son_gun).date().isoformat()})
        bas = gunluk["tarih"].max() if not gunluk.empty else son_gun - pd.Timedelta(days=365)
        if bas <= son_gun:
            gunluk = gunluk[gunluk["tarih"] < bas]
            with db.baglanti().begin() as baglan:
                baglan.execute(text("DELETE FROM sinyal WHERE tarih >= :t"),
                               {"t": bas.date().isoformat()})
    yeni = pd.DataFrame()
    if bas <= son_gun:
        # Aktif degisken yoksa agirliklar bostur: motor tanimi geregi her hisse icin S = 0 ve
        # BEKLE uretir (ya da rejim bayragi aciksa "Sistem devre disi").
        if ayarlar()["sinyal"].get("model", "kanit") == "faktor":
            from mesa import faktor

            yeni = faktor.sinyal_tablosu(bas, son_gun)
        else:
            yeni = backtest.sinyal_tablosu(b, ag.get("agirliklar", {}), ag.get("isaretler", {}),
                                           bas, son_gun, karne_listesi)
        bos_gunluk = gunluk is None or gunluk.empty
        yeni["kaynak"] = np.where((yeni["tarih"] < son_gun) & bos_gunluk, "geri hesap", "canlı")
        yeni["model"] = model
    parcalar = [d for d in (gunluk, yeni) if d is not None and not d.empty]
    if parcalar:
        gunluk = (pd.concat(parcalar, ignore_index=True)
                  .drop_duplicates(["tarih", "kod"], keep="first").sort_values(["tarih", "kod"]))
        yayin.yaz_tablo("sinyaller.parquet", gunluk)
    if not yeni.empty:
        satirlar = []
        for r in yeni.itertuples():
            k1, k2, k3 = _katki_metinleri(r.katkilar)
            satirlar.append({"kod": r.kod, "tarih": pd.Timestamp(r.tarih).date().isoformat(),
                             "S": r.skor, "Sa": r.ayarli_skor, "sonuc": r.sonuc,
                             "k1": k1, "k2": k2, "k3": k3})
        with db.baglanti().begin() as baglan:
            baglan.execute(text(
                "INSERT OR IGNORE INTO sinyal (kod, tarih, S, S_ayarli, sonuc, katki_1, katki_2, "
                "katki_3) VALUES (:kod, :tarih, :S, :Sa, :sonuc, :k1, :k2, :k3)"), satirlar)

    try:
        from mesa import faktor

        faktor.calistir()
    except Exception as hata:  # rapor yazilamazsa gunluk sinyal yine yayinlanir
        print(f"  ! faktor raporu yazilamadi: {hata}")
    _golge_yaz(b, ag, son_gun)
    _yayini_tamamla(b, son_gun)
    _analiz_yaz(b.fiyatlar)
    print(f"  Gunluk: {len(yeni)} yeni sinyal satiri, son veri gunu {son_gun.date()}")


def _golge_yaz(b, ag: dict, son_gun: pd.Timestamp, gun: int = 60) -> None:
    """Golge skor (sinyal DEGIL): golge adaylarla son `gun` takvim gunu icin ayni formul.

    Sinyal gunlugunden ayridir ve her calismada bastan yazilir; resmi sinyali etkilemez.
    """
    from mesa import backtest

    golge = ag.get("golge") or {}
    if not golge:
        yayin.yaz_tablo("golge.parquet", pd.DataFrame(columns=["tarih", "kod", "golge_skor"]))
        return
    tablo = backtest.sinyal_tablosu(b, golge, ag.get("golge_isaretler", {}),
                                    son_gun - pd.Timedelta(days=gun), son_gun)
    tablo = tablo.rename(columns={"ayarli_skor": "golge_skor"})[["tarih", "kod", "golge_skor",
                                                                 "katkilar"]]
    yayin.yaz_tablo("golge.parquet", tablo)


def _analiz_yaz(fiyatlar: dict[str, pd.DataFrame]) -> None:
    """Hisse detayi icin teknik ve temel ozet: yayin/analiz.json (sinyal DEGIL, bilgi amacli)."""
    from mesa import teknik, temel

    tablolar = temel.tablolar()
    cikti = {}
    for kod, df in fiyatlar.items():
        if df is None or df.empty:
            continue
        son = float(df["kapanis"].iloc[-1])
        cikti[kod] = {"tarih": df.index[-1].date().isoformat(), "fiyat": round(son, 4),
                      "teknik": teknik.ozet(df), "temel": temel.ozet(tablolar.get(kod), son)}
    yayin.yaz_json("analiz.json", cikti)


def canli_durum() -> tuple[dict, pd.DataFrame]:
    """Pano: (canli.json, canli.parquet). Bugune ait degilse bos doner (bayat on sinyal gosterilmez)."""
    meta = yayin.oku_json("canli.json", {}) or {}
    if not meta or meta.get("gun") != bugun().isoformat():
        return {}, pd.DataFrame()
    tablo = yayin.oku_tablo("canli.parquet")
    return meta, (tablo if tablo is not None else pd.DataFrame())


def hisse_analizi(kod: str) -> dict:
    """Hisse detayi sayfasi: {'teknik': [...], 'temel': {...}}; veri yoksa bos sozluk."""
    return (yayin.oku_json("analiz.json", {}) or {}).get(kod, {})


def golge_skorlari() -> pd.DataFrame:
    """Pano: son gunun golge skorlari (kod, tarih, golge_skor). Ornek modda bos tablo."""
    if _ornek_mi():
        return pd.DataFrame(columns=["kod", "tarih", "golge_skor"])
    tablo = yayin.oku_tablo("golge.parquet")
    if tablo is None or tablo.empty:
        return pd.DataFrame(columns=["kod", "tarih", "golge_skor"])
    tablo["tarih"] = pd.to_datetime(tablo["tarih"])
    return tablo[tablo["tarih"] == tablo["tarih"].max()].reset_index(drop=True)


def _katki_metinleri(katkilar_json: str) -> list[str | None]:
    metin = [f"{a}:{v}" for a, v in json.loads(katkilar_json or "[]")][:3]
    return metin + [None] * (3 - len(metin))


def _yayini_tamamla(b, son_gun: pd.Timestamp) -> None:
    from mesa import backtest, sinyal, veri

    satirlar = []
    alt_sinir = son_gun - pd.Timedelta(days=3 * 365)
    for kod, df in b.fiyatlar.items():
        parca = df.loc[df.index >= alt_sinir, ["kapanis"]].copy()
        parca["kod"] = kod
        satirlar.append(parca.reset_index())
    if satirlar:
        yayin.yaz_tablo("fiyatlar.parquet", pd.concat(satirlar, ignore_index=True))
    kalite = veri.kalite_raporu()
    holdout = yayin.oku_json("holdout.json", None, yerel=True)
    ag = yayin.oku_json("agirliklar.json", {}, yerel=True) or {}
    yayin.yaz_json("meta.json", {
        "guncelleme": datetime.now().isoformat(timespec="seconds"),
        "son_veri_gunu": son_gun.date().isoformat(),
        "rejim_nedeni": sinyal.rejim_nedeni(b.piyasa, son_gun.date()),
        "askidaki_seriler": kalite.loc[kalite["askida"], "seri"].tolist() if not kalite.empty else [],
        "aktif_degisken_sayisi": len(ag.get("agirliklar") or {}),
        "agirlik_kaynagi": ag.get("agirlik_kaynagi"),
        "sinyal_esik": ayarlar()["sinyal"]["esik"],
        "sinyal_modeli": ayarlar()["sinyal"].get("model", "kanit"),
        "agirlik_kesimi": ag.get("kesim"),
        "agirlik_tarihi": ag.get("tarih"),
        "holdout_karari": holdout.get("karar") if holdout else None,
        "kilit": backtest._kilit_yolu().exists(),
    })


def baglamdan_sinyal(kod: str, tarih: date) -> Sinyal:
    """sinyal.sinyal_uret icin: veritabani ve guncel agirliklarla tek sinyal."""
    from mesa import backtest, degerlendirme

    ag = yayin.oku_json("agirliklar.json", {}, yerel=True) or {}
    karne_listesi = [_karne_nesne(d) for d in yayin.oku_json("karneler.json", [], yerel=True)]
    b = degerlendirme.baglam_olustur(kesim=tarih + timedelta(days=1))
    tablo = backtest.sinyal_tablosu(b, ag.get("agirliklar", {}), ag.get("isaretler", {}),
                                    tarih, tarih, karne_listesi)
    satir = tablo[tablo["kod"] == kod]
    if satir.empty:
        raise ValueError(f"{kod} icin {tarih} tarihinde veri yok")
    r = satir.iloc[0]
    return Sinyal(kod=kod, tarih=tarih, skor=float(r["skor"]), ayarli_skor=float(r["ayarli_skor"]),
                  sonuc=Sonuc(r["sonuc"]), katkilar=[tuple(k) for k in json.loads(r["katkilar"])])


# ---------- Gercek baglantilar ----------

def _sinyal_satirindan(r) -> Sinyal:
    return Sinyal(kod=r["kod"], tarih=pd.Timestamp(r["tarih"]).date(), skor=float(r["skor"]),
                  ayarli_skor=float(r["ayarli_skor"]), sonuc=Sonuc(r["sonuc"]),
                  katkilar=[tuple(k) for k in json.loads(r["katkilar"] or "[]")])


def _gercek_sinyaller() -> list[Sinyal]:
    gunluk = yayin.oku_tablo("sinyaller.parquet")
    if gunluk is None or gunluk.empty:
        return []
    gunluk["tarih"] = pd.to_datetime(gunluk["tarih"])
    son = gunluk[gunluk["tarih"] == gunluk["tarih"].max()]
    sira = {k: i for i, k in enumerate(hisse_kodlari())}
    son = son.sort_values("kod", key=lambda s: s.map(sira).fillna(99))
    return [_sinyal_satirindan(r) for _, r in son.iterrows()]


def _yon(sonuc: str) -> str:
    if sonuc in (Sonuc.GUCLU_AL.value, Sonuc.TEMKINLI_AL.value):
        return "AL"
    if sonuc == Sonuc.SAT.value:
        return "SAT"
    return "BEKLE"


def _gercek_gecmis(kod: str):
    fiyatlar = yayin.oku_tablo("fiyatlar.parquet")
    gunluk = yayin.oku_tablo("sinyaller.parquet")
    fiyat = pd.DataFrame(columns=["tarih", "kapanis"])
    if fiyatlar is not None and not fiyatlar.empty:
        fiyat = fiyatlar[fiyatlar["kod"] == kod][["tarih", "kapanis"]].copy()
        fiyat["tarih"] = pd.to_datetime(fiyat["tarih"])
        fiyat = fiyat.sort_values("tarih").set_index(fiyat["tarih"].rename(None))
    gecmis = pd.DataFrame(columns=["tarih", "sinyal", "durum", "skor", "ayarli_skor", "katkilar"])
    if gunluk is not None and not gunluk.empty:
        g = gunluk[gunluk["kod"] == kod].copy()
        g["tarih"] = pd.to_datetime(g["tarih"])
        gecmis = pd.DataFrame({
            "tarih": g["tarih"],
            "sinyal": g["sonuc"].map(_yon),
            "durum": g["sonuc"],
            "skor": g["skor"].round(4),
            "ayarli_skor": g["ayarli_skor"].round(4),
            "katkilar": g["katkilar"].map(lambda s: [tuple(k) for k in json.loads(s or "[]")]),
        }).sort_values("tarih").reset_index(drop=True)
    return fiyat, gecmis


def _gercek_karneler() -> list[Karne]:
    return [_karne_nesne(d) for d in yayin.oku_json("karneler.json", []) or []]


def _gercek_backtest():
    tablo = yayin.oku_tablo("backtest_egri.parquet")
    ozet = yayin.oku_json("backtest.json", {}) or {}
    if tablo is None or tablo.empty:
        egri = pd.DataFrame(columns=["strateji", "xu100"])
    else:
        tablo["tarih"] = pd.to_datetime(tablo["tarih"])
        egri = tablo.set_index("tarih")[["strateji", "xu100"]]
    m = Metrikler(isabet_orani=float(ozet.get("isabet_orani", 0.0)),
                  kar_faktoru=float(ozet.get("kar_faktoru", 0.0)),
                  sharpe=float(ozet.get("sharpe", 0.0)),
                  max_dusus=float(ozet.get("max_dusus", 0.0)),
                  islem_sayisi=int(ozet.get("islem_sayisi", 0)),
                  rastgele_dagilim=list(ozet.get("rastgele_dagilim", [])))
    return egri, m


# ---------- Ornek (sahte) veri: yalniz gelistirme icin ----------

_rng = np.random.default_rng(42)


def _ornek_sinyaller() -> list[Sinyal]:
    tarih = bugun()
    sonuclar = [Sonuc.GUCLU_AL, Sonuc.TEMKINLI_AL, Sonuc.BEKLE, Sonuc.BEKLE, Sonuc.SAT, Sonuc.TUZAK]
    sinyaller = []
    for i, kod in enumerate(hisse_kodlari()):
        s = float(_rng.uniform(-1, 1))
        sinyaller.append(Sinyal(
            kod=kod, tarih=tarih, skor=s, ayarli_skor=s * 0.8,
            sonuc=sonuclar[i % len(sonuclar)],
            katkilar=[("z_sapma_20", 0.21), ("rsi_14", 0.12), ("vix_5g", -0.05)],
        ))
    return sinyaller


def _ornek_gecmis(kod: str):
    gunler = pd.bdate_range(end=bugun(), periods=250)
    kapanis = 100 * np.exp(np.cumsum(_rng.normal(0, 0.02, len(gunler))))
    fiyat = pd.DataFrame({"kapanis": kapanis}, index=gunler)
    secilen = gunler[::25]
    gecmis = pd.DataFrame({
        "tarih": secilen,
        "sonuc": [Sonuc.GUCLU_AL.value if i % 2 == 0 else Sonuc.SAT.value for i in range(len(secilen))],
    })
    return fiyat, gecmis


def _ornek_karneler() -> list[Karne]:
    return [
        Karne("z_sapma_20", ic=-0.06, q_degeri=0.004, istikrar=0.9, isaret_tutarlilik=0.8,
              karar=Karar.AKTIF, agirlik=0.15),
        Karne("rsi_14", ic=-0.04, q_degeri=0.008, istikrar=0.6, isaret_tutarlilik=0.7,
              karar=Karar.AKTIF, agirlik=0.10),
        Karne("rastgele_kontrol", ic=0.002, q_degeri=0.81, istikrar=0.1, isaret_tutarlilik=0.5,
              karar=Karar.RED, agirlik=0.0),
    ]


def _ornek_backtest():
    gunler = pd.bdate_range(end=bugun() - timedelta(days=365), periods=1500)
    egri = pd.Series(100_000 * np.exp(np.cumsum(_rng.normal(0.0003, 0.01, len(gunler)))), index=gunler)
    return egri, Metrikler(isabet_orani=0.54, kar_faktoru=1.35, sharpe=0.8, max_dusus=-0.12,
                           islem_sayisi=240)


def yakin_adaylar(sinyaller, esik: float, adet: int = 5):
    """Hic AL yoksa ayarli skoru pozitif olan en yuksek hisseler ve esige yakinlik (0-1)."""
    if not sinyaller or any(s.sonuc.value in ("Güçlü AL", "Temkinli AL") for s in sinyaller):
        return None
    adaylar = sorted((s for s in sinyaller if s.ayarli_skor > 0), key=lambda s: -s.ayarli_skor)[:adet]
    if not adaylar or esik <= 0:
        return None
    return pd.DataFrame([{"Hisse": s.kod, "Ayarlı skor": round(s.ayarli_skor, 2),
                          "Eşiğe yakınlık": min(1.0, s.ayarli_skor / esik),
                          "En büyük katkı": ", ".join(f"{a} ({v:+.2f})" for a, v in s.katkilar[:2]) or "-"}
                         for s in adaylar])
