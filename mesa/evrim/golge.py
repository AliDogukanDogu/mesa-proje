"""Golge mod ve ileri tarihli yaris: DEGISMEYEN SON HAKEM.

Her is gunu, populasyondaki her genom (sampiyon, onceki sampiyon, golge adaylar) kendi ayarlari
ve agirliklariyla o gunun sinyalini uretir; sinyaller kaydedilir. Sonraki gunun gercek fiyatlari
gelince her genomun 'ileri skoru' hesaplanir:

    gunluk skor = AL denen hisselerin ertesi gun getirisi - o gun evrenin ortalama getirisi
                  (AL yoksa 0: o gun piyasaya gore fark yaratmadi)

Yeni sampiyon, eski sampiyonla HAKEM_GUN islem gunu yarisir; toplam ileri skoru daha dusukse
otomatik geri donulur. Bu tanim kodda sabittir; evrim dongusu degistiremez.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from mesa.ayarlar import (ayarlar, bugun, hisse_kodlari, sampiyon_yolu, tum_piyasa_serileri,
                          ust_katman_ile)
from mesa.evrim import depo

HAKEM_GUN = 5            # yaris suresi (islem gunu) - kullanici karari: 1 hafta
# SWOT tur 4: sinyal vermeyen piyasada 0-0 beraberlik kanit degildir. Yarisin karara
# baglanmasi icin en az HAKEM_KANIT gun, yarisan surumlerden en az birinin AL secimi olmali;
# yoksa yaris HAKEM_MAX_GUN'e kadar uzar. O da dolarsa gecmis veri sinavinin karari gecerli
# kalir (yeni surum kalir) ve bu ayrica kaydedilir.
HAKEM_KANIT = 3
HAKEM_MAX_GUN = 20
GOLGE_MAX = 8            # her gun golge sinyali uretilen en fazla genom
GECMIS_GUN = 900
AL = ("Güçlü AL", "Temkinli AL")
KAYIT = "golge_kayit.parquet"


def _kayit_oku() -> pd.DataFrame:
    yol = depo.kok() / KAYIT
    if not yol.exists():
        return pd.DataFrame(columns=["tarih", "genom", "kod", "sonuc", "ayarli_skor"])
    df = pd.read_parquet(yol)
    df["tarih"] = pd.to_datetime(df["tarih"])
    return df


def _kayit_yaz(df: pd.DataFrame) -> None:
    df.to_parquet(depo.kok() / KAYIT, index=False)


def izlenenler(pop: dict) -> list[str]:
    """Bugun golge sinyali uretilecek genomlar: sampiyon, yaristaki eski sampiyon, en yeni golgeler."""
    oncelik = {"sampiyon": 0, "onceki_sampiyon": 1, "golge": 2}
    adaylar = [(oncelik[k["durum"]], -pd.Timestamp(k.get("eklenme", "2000-01-01")).value, gid)
               for gid, k in pop.items() if k.get("durum") in oncelik]
    return [gid for _, _, gid in sorted(adaylar)[:GOLGE_MAX]]


def golge_sinyalleri(gun: date | None = None, fiyat_onbellek: dict | None = None) -> pd.DataFrame:
    """Izlenen her genom icin gunun sinyalini uretip kayda ekler. Donus: yeni satirlar."""
    from mesa import backtest, degerlendirme, haber, temel, veri

    pop = depo.populasyon()
    if not pop:
        return pd.DataFrame()
    gun = pd.Timestamp(gun or bugun())
    onb = fiyat_onbellek if fiyat_onbellek is not None else {}

    def fiyat(k):
        if k not in onb:
            onb[k] = veri.fiyat_oku(k).iloc[-GECMIS_GUN:]
        return onb[k]

    haber_t, temel_t = haber.gunluk_tablolar(), temel.tablolar()
    satirlar = []
    degisti = False
    for gid in izlenenler(pop):
        kayit = pop[gid]
        if not kayit.get("agirliklar") and "agirlik_kaynagi" not in kayit:
            # Eski yontemle (yalniz 7-test kapisi) bos kalmis agirliklar: backtest'le ayni
            # pencere secimiyle bir kez tamamlanir (hold-out oncesi veriyle).
            with ust_katman_ile(kayit["genom"]):
                kesim = date.fromisoformat(ayarlar()["veri"]["holdout_baslangic"])
                w, i, kaynak = backtest.canli_agirliklar(
                    degerlendirme.baglam_olustur(kesim=kesim), [], kesim)
            kayit.update(agirliklar=w, isaretler=i, agirlik_kaynagi=kaynak)
            degisti = True
        with ust_katman_ile(kayit["genom"]):
            fiyatlar = {k: fiyat(k) for k in hisse_kodlari()}
            piyasa = {k: fiyat(k) for k in tum_piyasa_serileri()}
            makro = {s: veri.makro_oku(s, gun.date()) for s in ("politika_faizi", "tufe",
                                                                  "tuketici_guven")}
            b = degerlendirme.baglam_olustur(fiyatlar=fiyatlar, piyasa=piyasa, makro=makro,
                                             haber_tablolari=haber_t, temel_tablolari=temel_t)
            son = b.yuzdelik.index.get_level_values("tarih").max()
            t = backtest.sinyal_tablosu(b, kayit.get("agirliklar") or {},
                                        kayit.get("isaretler") or {}, son, son)
        if not t.empty:
            satirlar.append(t.assign(genom=gid)[["tarih", "genom", "kod", "sonuc", "ayarli_skor"]])
    if degisti:
        depo.populasyon_yaz(pop)
    yeni = pd.concat(satirlar, ignore_index=True) if satirlar else pd.DataFrame()
    if not yeni.empty:
        kayit = pd.concat([_kayit_oku(), yeni], ignore_index=True)
        kayit["tarih"] = pd.to_datetime(kayit["tarih"])
        kayit = kayit.drop_duplicates(["tarih", "genom", "kod"], keep="last")
        _kayit_yaz(kayit.sort_values(["tarih", "genom", "kod"]))
    return yeni


def ileri_skorlar(kayit: pd.DataFrame | None = None) -> pd.DataFrame:
    """tarih x genom gunluk ileri skor tablosu (ertesi gunun getirisi bilinen gunler)."""
    from mesa import veri

    kayit = _kayit_oku() if kayit is None else kayit
    if kayit.empty:
        return pd.DataFrame()
    getiriler = {}
    for kod in kayit["kod"].unique():
        k = veri.fiyat_oku(kod)["kapanis"].astype(float)
        getiriler[kod] = k.shift(-1) / k - 1.0          # t'deki sinyalin ertesi gun sonucu
    satirlar = []
    for (t, gid), g in kayit.groupby(["tarih", "genom"]):
        r = pd.Series({kod: getiriler[kod].get(t, np.nan) for kod in g["kod"]}).dropna()
        if r.empty:
            continue                                    # ertesi gun henuz yok
        secili = g[g["sonuc"].isin(AL)]["kod"]
        aktif = (r.reindex(secili).dropna().mean() - r.mean()) if len(secili) else 0.0
        satirlar.append({"tarih": t, "genom": gid, "skor": float(0.0 if np.isnan(aktif) else aktif)})
    if not satirlar:
        return pd.DataFrame()
    return pd.DataFrame(satirlar).pivot(index="tarih", columns="genom", values="skor").sort_index()


def al_sayilari(kayit: pd.DataFrame | None = None) -> pd.DataFrame:
    """tarih x genom: o gun AL denen hisse sayisi."""
    kayit = _kayit_oku() if kayit is None else kayit
    if kayit.empty:
        return pd.DataFrame()
    al = kayit.assign(al=kayit["sonuc"].isin(AL).astype(int))
    return al.pivot_table(index="tarih", columns="genom", values="al", aggfunc="sum").sort_index()


def yaris_kontrol() -> dict | None:
    """Suren yarisi degerlendirir; HAKEM_GUN dolduysa karar verir (gerekirse geri alir)."""
    yaris = depo.oku("yaris.json")
    if not yaris or yaris.get("durum") != "suruyor":
        return yaris
    skor = ileri_skorlar()
    yeni, eski = yaris["yeni"], yaris["eski"]
    if skor.empty or yeni not in skor or eski not in skor:
        return yaris
    pencere = skor[skor.index >= pd.Timestamp(yaris["baslangic"])][[yeni, eski]].dropna()
    yaris["gun"] = int(len(pencere))
    yaris["yeni_skor"] = round(float(pencere[yeni].sum()), 6)
    yaris["eski_skor"] = round(float(pencere[eski].sum()), 6)
    sayi = al_sayilari()
    if not sayi.empty and yeni in sayi and eski in sayi:
        s2 = sayi.reindex(pencere.index)[[yeni, eski]].fillna(0)
        yaris["kanitli_gun"] = int(((s2[yeni] + s2[eski]) > 0).sum())
    else:
        yaris["kanitli_gun"] = 0
    yeterli = yaris["kanitli_gun"] >= HAKEM_KANIT
    if len(pencere) < HAKEM_GUN or (not yeterli and len(pencere) < HAKEM_MAX_GUN):
        if len(pencere) >= HAKEM_GUN:
            yaris["not"] = (f"Kanit yetersiz ({yaris['kanitli_gun']}/{HAKEM_KANIT} sinyalli gun); "
                            f"yaris en fazla {HAKEM_MAX_GUN} gune uzatildi")
        depo.yaz("yaris.json", yaris)
        return yaris
    pop = depo.populasyon()
    if not yeterli:
        if eski in pop and pop[eski].get("durum") == "onceki_sampiyon":
            pop[eski]["durum"] = "golge"
        depo.populasyon_yaz(pop)
        yaris["durum"] = "kanit_yok"
        olay = "yaris_kanitsiz_bitti"
    elif yaris["yeni_skor"] < yaris["eski_skor"]:
        _sampiyon_yap(pop, eski, onceki=yeni)
        yaris["durum"] = "geri_alindi"
        olay = "geri_alma"
    else:
        if eski in pop and pop[eski].get("durum") == "onceki_sampiyon":
            pop[eski]["durum"] = "golge"
        depo.populasyon_yaz(pop)
        yaris["durum"] = "kazandi"
        olay = "yaris_kazanildi"
    yaris["bitis"] = bugun().isoformat()
    depo.yaz("yaris.json", yaris)
    depo.gecmis_ekle({"tarih": yaris["bitis"], "olay": olay, "yeni": yeni, "eski": eski,
                      "yeni_skor": yaris["yeni_skor"], "eski_skor": yaris["eski_skor"],
                      "gun": yaris["gun"]})
    return yaris


def _sampiyon_yap(pop: dict, gid: str, onceki: str | None) -> None:
    import yaml

    for k in pop.values():
        if k.get("durum") == "sampiyon":
            k["durum"] = "golge"
    pop[gid]["durum"] = "sampiyon"
    if onceki and onceki in pop:
        pop[onceki]["durum"] = "golge"
    depo.populasyon_yaz(pop)
    yol = sampiyon_yolu()
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(yaml.safe_dump(pop[gid]["genom"], allow_unicode=True, sort_keys=False),
                   encoding="utf-8")


def ileri_liderlik(gun_sayisi: int = 20) -> list[dict]:
    """Son gun_sayisi islem gununde genomlarin toplam ileri skoru (arayuz icin)."""
    skor = ileri_skorlar()
    if skor.empty:
        return []
    son = skor.iloc[-gun_sayisi:]
    return sorted(({"genom": g, "skor": round(float(son[g].sum()), 6),
                    "gun": int(son[g].notna().sum())} for g in son.columns),
                  key=lambda x: x["skor"], reverse=True)

