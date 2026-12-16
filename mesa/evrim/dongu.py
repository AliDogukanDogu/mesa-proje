"""Haftalik evrim dongusu: aday uret -> (paralel) degerlendir -> sec, devreye al, yayinla."""

from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta

import pandas as pd
import yaml

from mesa import llm, yayin
from mesa.ayarlar import (CONFIG, ISTANBUL, _taban_ayarlar, bugun, hisse_kodlari, sampiyon_genomu,
                          sampiyon_yolu)
from mesa.evrim import depo, genom as G, golge, olcut

ADAY_SAYISI = 10

FORMUL_SISTEM = (
    "Borsa Istanbul hisseleri icin yeni, gecmis veriye dayali sayisal degiskenler oneren bir "
    "nicel arastirmacisin. Yalniz asagidaki formul dilini kullan; baska hicbir sey yazma. "
    "Formul dili: adlar kapanis, acilis, yuksek, dusuk, hacim, endeks (hissenin sektor endeksi), "
    "xu100, usdtry, brent, vix, dxy, altin; fonksiyonlar getiri(x,n), fark(x,n), gecikme(x,n), "
    "ort(x,n), std(x,n), enbuyuk(x,n), enkucuk(x,n), ema(x,n), zskor(x,n), sira(x,n), rsi(x,n), "
    "oran(a,b), log(x), mutlak(x), isaret(x); n 1-260 tamsayi; + - * / kullanilabilir. "
    'Yalniz JSON dondur: {"oneriler":[{"id":"kisa_ad","formul":"...","beklenen_yon":'
    '"pozitif|negatif|belirsiz","gerekce":"bir cumle"}]}'
)


def _rng() -> random.Random:
    return random.Random(int(datetime.now(tz=ISTANBUL).strftime("%Y%U")))   # haftaya gore tekrarlanabilir


def sampiyon() -> dict:
    g = sampiyon_genomu()
    return g if g else G.taban_genom()


# ---------------------------------------------------------------- aday uretimi

def yapay_zeka_formulleri(adet: int = 3) -> tuple[list[dict], str]:
    """Ucretsiz LLM zincirinden formul onerisi; olmazsa sablondan rastgele formuller."""
    karneler = yayin.oku_json("karneler.json", [], yerel=True) or []
    ozet = sorted(karneler, key=lambda k: abs(k.get("ic", 0)), reverse=True)[:12]
    istem = ("Su anki en guclu degiskenler (IC = gelecek 5 gun getirisiyle sira korelasyonu):\n"
             + "\n".join(f"- {k['degisken_id']}: IC {k.get('ic', 0):+.4f}, karar {k.get('karar')}"
                         for k in ozet)
             + f"\nBunlardan farkli bilgi tasiyabilecek {adet} yeni degisken oner.")
    veri, kaynak = llm.serbest_json(FORMUL_SISTEM, istem)
    oneriler = (veri or {}).get("oneriler") if isinstance(veri, dict) else None
    if oneriler:
        return list(oneriler)[:adet], kaynak
    rng = _rng()
    return [{"formul": G.rastgele_formul(rng), "gerekce": "sablon"} for _ in range(adet)], \
        "sablon (yapay zeka yok: " + (kaynak or "-")[:120] + ")"


def evren_adaylari(adet: int) -> list[dict]:
    """Havuzdan, evrende olmayan, yeterli gecmisi olan en likit hisseler (fiyatlar indirilmis olmali)."""
    from mesa import veri

    c = yaml.safe_load((CONFIG / "evren_havuzu.yaml").read_text(encoding="utf-8"))
    mevcut = set(hisse_kodlari())
    if len(mevcut) >= int(c.get("en_fazla_hisse", 30)):
        return []
    puanlar = []
    for h in c.get("havuz") or []:
        if h["kod"] in mevcut:
            continue
        f = veri.fiyat_oku(h["kod"])
        if len(f) < int(c.get("en_az_gun", 756)) or f.empty:
            continue
        son = f.iloc[-60:]
        puanlar.append((float((son["kapanis"] * son["hacim"]).mean()), h))
    puanlar.sort(key=lambda x: x[0], reverse=True)
    yer = int(c.get("en_fazla_hisse", 30)) - len(mevcut)
    return [h for _, h in puanlar[:min(adet, yer)]]


def havuzu_indir() -> None:
    from mesa import veri

    c = yaml.safe_load((CONFIG / "evren_havuzu.yaml").read_text(encoding="utf-8"))
    kodlar = [h["kod"] for h in c.get("havuz") or [] if h["kod"] not in set(hisse_kodlari())]
    veri.kodlari_guncelle(kodlar, date.fromisoformat(_taban_ayarlar()["veri"]["baslangic"]))


def adaylari_uret(adet: int = ADAY_SAYISI, indir: bool = True) -> list[dict]:
    rng = _rng()
    taban_ayar = _taban_ayarlar()
    sam = sampiyon()
    pop = depo.populasyon()
    adaylar: list[dict] = []
    notlar = {}

    # 1) yapay zeka / sablon formul degiskenleri (2 aday)
    oneriler, kaynak = yapay_zeka_formulleri(4)
    notlar["formul_kaynagi"] = kaynak
    for parca in (oneriler[:2], oneriler[2:4]):
        if parca:
            adaylar.append(G.formul_ekle(sam, parca, "yapay_zeka" if "sablon" not in kaynak
                                         else "formul"))
    # 2) evren genisletme (1 aday)
    if indir:
        try:
            havuzu_indir()
        except Exception as e:   # indirme sorunu donguyu durdurmaz
            notlar["evren_hata"] = type(e).__name__
    yeni_hisseler = evren_adaylari(int(yaml.safe_load(
        (CONFIG / "evren_havuzu.yaml").read_text(encoding="utf-8")).get("hafta_basina_ekleme", 2)))
    if yeni_hisseler:
        adaylar.append(G.evren_genislet(sam, yeni_hisseler))
    # 3) caprazlama: sampiyon x ileri skoru en iyi golge (1 aday)
    lider = [x["genom"] for x in golge.ileri_liderlik() if x["genom"] in pop
             and pop[x["genom"]].get("durum") == "golge"]
    if lider:
        adaylar.append(G.caprazla(sam, pop[lider[0]]["genom"], rng))
    # 4) temizlik: sampiyonda guclu sekilde elenen degiskenleri cikar (coklu test cezasini azaltir)
    son_karne = (pop.get(sam["id"]) or {}).get("karne_ozet") or []
    zayif = [k["id"] for k in son_karne if k["karar"] == "RED" and k.get("q", 0) >= 0.5]
    if len(zayif) >= 3:
        t = G.dogrula({**sam, "cikarilan_degiskenler": sorted(set(sam.get("cikarilan_degiskenler")
                                                                  or []) | set(zayif))})
        t.update({"id": G.yeni_id(), "ebeveyn": [sam["id"]], "kaynak": "temizlik",
                  "aciklama": "cikarilan: " + ", ".join(zayif)})
        adaylar.append(t)
    # 5) kalanlar mutasyon
    while len(adaylar) < adet:
        adaylar.append(G.mutasyon(sam, taban_ayar, rng))
    # ayni davranisi tanimlayan tekrarlar atilir
    gorulen = {G.parmak_izi(sam)} | {G.parmak_izi(k["genom"]) for k in pop.values()}
    tekil = []
    for a in adaylar:
        iz = G.parmak_izi(a)
        if iz not in gorulen:
            gorulen.add(iz)
            tekil.append(a)
    depo.yaz("adaylar.json", {"tarih": bugun().isoformat(), "sampiyon": sam, "adaylar": tekil,
                              "notlar": notlar})
    return tekil


def matris() -> list[str]:
    """GitHub Actions matrisi icin degerlendirilecek id'ler (sampiyon dahil)."""
    a = depo.oku("adaylar.json", {}) or {}
    return [a["sampiyon"]["id"]] + [x["id"] for x in a.get("adaylar", [])] if a else []


def _genom_bul(gid: str) -> dict:
    a = depo.oku("adaylar.json", {}) or {}
    for g in [a.get("sampiyon")] + list(a.get("adaylar", [])):
        if g and g["id"] == gid:
            return g
    raise KeyError(gid)


def degerlendir_ve_yaz(gid: str, rastgele_n: int = 200) -> dict:
    from mesa.evrim.degerlendir import genom_degerlendir

    sonuc = genom_degerlendir(_genom_bul(gid), rastgele_n=rastgele_n)
    depo.yaz(f"sonuclar/{gid}.json", sonuc)
    return sonuc


# ---------------------------------------------------------------- secim

def sec_ve_uygula() -> dict:
    """Sonuclari karsilastirir; karli ve bilesik olcutte sampiyonu gecen en iyi adayi devreye alir."""
    a = depo.oku("adaylar.json", {}) or {}
    if not a:
        return {"durum": "aday yok"}
    sam = a["sampiyon"]
    sonuclar = {}
    for g in [sam] + a["adaylar"]:
        s = depo.oku(f"sonuclar/{g['id']}.json")
        if s:
            sonuclar[g["id"]] = s
    if sam["id"] not in sonuclar:
        return {"durum": "sampiyon degerlendirilemedi"}
    sm = sonuclar[sam["id"]]["metrikler"]
    w = olcut.agirliklar()
    tablo = []
    for g in a["adaylar"]:
        s = sonuclar.get(g["id"])
        if not s:
            tablo.append({"id": g["id"], "kaynak": g["kaynak"], "aciklama": g.get("aciklama"),
                          "karar": "degerlendirilemedi"})
            continue
        karli, neden = olcut.karli_mi(s["metrikler"])
        puan = olcut.bilesik(s["metrikler"], sm, w)
        tablo.append({"id": g["id"], "kaynak": g["kaynak"], "aciklama": g.get("aciklama"),
                      "metrikler": s["metrikler"], "bilesik": puan, "karli": karli,
                      "neden": neden, "farklar": olcut.farklar(s["metrikler"], sm),
                      "karar": "aday"})
    uygun = [t for t in tablo if t.get("karli") and (t.get("bilesik") or -1) > 0]
    secilen = max(uygun, key=lambda t: t["bilesik"]) if uygun else None
    for t in tablo:
        if t["karar"] == "aday":
            t["karar"] = "sampiyon" if secilen and t["id"] == secilen["id"] else "golge"

    # populasyon: hepsi saklanir (cope atilmaz)
    pop = depo.populasyon()
    simdi = datetime.now(tz=ISTANBUL).isoformat(timespec="seconds")
    for g in [sam] + a["adaylar"]:
        s = sonuclar.get(g["id"])
        onceki = pop.get(g["id"], {})
        pop[g["id"]] = {**onceki, "genom": g,
                        "durum": onceki.get("durum") or ("sampiyon" if g["id"] == sam["id"] else "golge"),
                        "eklenme": onceki.get("eklenme") or simdi,
                        **({"agirliklar": s["agirliklar"], "isaretler": s["isaretler"],
                            "agirlik_kaynagi": s["metrikler"].get("agirlik_kaynagi", "kapi"),
                            "metrikler": s["metrikler"], "karne_ozet": s["karne_ozet"]} if s else {})}
    if sam["id"] not in pop or pop[sam["id"]].get("durum") not in ("sampiyon",):
        pop[sam["id"]]["durum"] = "sampiyon"
    depo.populasyon_yaz(pop)

    ozet = {"tarih": bugun().isoformat(), "sampiyon": sam["id"], "sampiyon_metrik": sm,
            "olcut_agirliklari": w, "adaylar": tablo, "secilen": secilen["id"] if secilen else None}
    if secilen:
        yaris = depo.oku("yaris.json")
        if yaris and yaris.get("durum") == "suruyor":
            ozet["not"] = "onceki yaris surerken yeni sampiyon: onceki yaris kapatildi"
            yaris["durum"] = "yarida_kaldi"
            depo.yaz("yaris.json", yaris)
        golge._sampiyon_yap(pop, secilen["id"], onceki=None)
        pop = depo.populasyon()
        pop[sam["id"]]["durum"] = "onceki_sampiyon"
        depo.populasyon_yaz(pop)
        depo.yaz("yaris.json", {"yeni": secilen["id"], "eski": sam["id"], "durum": "suruyor",
                                "baslangic": (bugun() + timedelta(days=1)).isoformat()})
        depo.gecmis_ekle({"tarih": bugun().isoformat(), "olay": "yeni_sampiyon",
                          "yeni": secilen["id"], "eski": sam["id"], "bilesik": secilen["bilesik"],
                          "aciklama": secilen["aciklama"]})
    else:
        depo.gecmis_ekle({"tarih": bugun().isoformat(), "olay": "degisiklik_yok",
                          "sampiyon": sam["id"], "aday": len(tablo)})
    depo.yaz(f"haftalar/{bugun().isoformat()}.json", ozet)
    meta_ogren()
    yayinla()
    return ozet


def meta_ogren() -> dict:
    """Gecmis haftalardaki her aday icin: gecmis-veri farklari ile sonraki ileri skor farki.
    Olcut agirliklarini hangi metrigin ileriyi dogru tahmin ettigine gore gunceller."""
    skor = golge.ileri_skorlar()
    if skor.empty:
        return olcut.agirliklar()
    kayitlar = []
    islenen = set((depo.oku("olcut.json", {}) or {}).get("islenen_haftalar", []))
    for yol in sorted((depo.kok() / "haftalar").glob("*.json")):
        hafta = json.loads(yol.read_text(encoding="utf-8"))
        bas = pd.Timestamp(hafta["tarih"]) + pd.Timedelta(days=1)
        pencere = skor[skor.index >= bas].iloc[:golge.HAKEM_GUN]
        if yol.stem in islenen or len(pencere) < golge.HAKEM_GUN or hafta["sampiyon"] not in pencere:
            continue
        for t in hafta["adaylar"]:
            if t["id"] in pencere and t.get("farklar"):
                kayitlar.append({"farklar": t["farklar"], "ileri_fark": float(
                    pencere[t["id"]].sum() - pencere[hafta["sampiyon"]].sum())})
        islenen.add(yol.stem)
    w = olcut.meta_guncelle(kayitlar)
    k = depo.oku("olcut.json", {}) or {}
    k["islenen_haftalar"] = sorted(islenen)
    depo.yaz("olcut.json", k)
    return w


# ---------------------------------------------------------------- arayuz

def yayinla() -> dict:
    pop = depo.populasyon()
    sam_id = next((g for g, k in pop.items() if k.get("durum") == "sampiyon"), None)
    haftalar = sorted((depo.kok() / "haftalar").glob("*.json")) if (depo.kok() / "haftalar").exists() else []
    son_hafta = json.loads(haftalar[-1].read_text(encoding="utf-8")) if haftalar else {}
    ozet = {
        "guncelleme": datetime.now(tz=ISTANBUL).isoformat(timespec="minutes"),
        "sampiyon": {"id": sam_id, **({k: pop[sam_id].get(k) for k in ("metrikler",)}
                                      if sam_id else {}),
                     "genom": pop[sam_id]["genom"] if sam_id else None},
        "yaris": depo.oku("yaris.json"),
        "olcut_agirliklari": olcut.agirliklar(),
        "son_hafta": son_hafta,
        "ileri_liderlik": golge.ileri_liderlik(),
        "populasyon": [{"id": g, "durum": k.get("durum"), "kaynak": k["genom"].get("kaynak"),
                        "aciklama": k["genom"].get("aciklama"), "eklenme": k.get("eklenme"),
                        "sharpe": (k.get("metrikler") or {}).get("sharpe")}
                       for g, k in pop.items()],
        "gecmis": (depo.oku("gecmis.json", []) or [])[-50:],
        "sampiyon_dosyasi": str(sampiyon_yolu().name),
    }
    yayin.yaz_json("evrim.json", ozet)
    return ozet
