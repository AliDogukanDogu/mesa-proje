"""Genom: bir MESA surumunu tanimlayan ust katman ayarlari ve mutasyon/caprazlama.

Genom alanlari:
  id, ebeveyn, kaynak (taban|mutasyon|yapay_zeka|formul|evren|caprazlama), aciklama,
  ayarlar               - config/ayarlar.yaml uzerine derin birlesim (yalniz PARAMETRELER)
  ek_degiskenler        - guvenli formul dilinde yeni degiskenler (kaynak: formul)
  cikarilan_degiskenler - adaylardan cikarilan degisken id'leri
  ek_hisseler           - evrene eklenen hisseler (BIST 30 havuzundan)
"""

from __future__ import annotations

import copy
import hashlib
import json
import random
from datetime import datetime

from mesa import formul
from mesa.ayarlar import ISTANBUL, derin_birlestir

# yol -> (alt, ust, tur). Evrim yalniz bu ayarlari degistirebilir; sinirlar disina cikamaz.
PARAMETRELER: dict[str, tuple] = {
    "degerlendirme.ic_esik": (0.015, 0.05, float),
    "degerlendirme.q_esik": (0.005, 0.05, float),
    "degerlendirme.q_izleme": (0.02, 0.10, float),
    "degerlendirme.istikrar_oran": (0.3, 0.8, float),
    "degerlendirme.isaret_tutarlilik": (0.5, 0.8, float),
    "degerlendirme.korelasyon_esik": (0.6, 0.95, float),
    "degerlendirme.ufuk": ((1, 5, 10, 20), None, "secim"),
    "agirlik.tek_degisken_max": (0.08, 0.30, float),
    "agirlik.tek_grup_max": (0.20, 0.60, float),
    "sinyal.esik": (0.2, 0.8, float),
    "sinyal.uyum_min": (0.4, 0.8, float),
    "sinyal.haber_veto_z": (-2.0, -0.5, float),
    "sinyal.tuzak_z": (-2.0, -0.5, float),
    "sinyal.zarar_kes_atr": (1.0, 4.0, float),
    # SWOT tur 6: rejim (sistem devre disi) esikleri de arama alanina girdi
    "sinyal.vix_rejim": (22.0, 45.0, float),
    "sinyal.xu100_sok": (-0.10, -0.03, float),
    "sinyal.usdtry_sok": (0.015, 0.06, float),
    "sinyal.sok_sure_gun": (2, 10, int),
    "backtest.max_tutma_gun": (5, 40, int),
}
# Evrimin acip kapatabildigi ek testler (degerlendirme.py > EK_TESTLER)
EK_TESTLER = ("son_yil_uyumu", "uzun_gecmis")

FORMUL_SABLONLARI = (
    "zskor(getiri(kapanis, {a}) - getiri(endeks, {a}), {c})",
    "oran(ort(hacim, {a}), ort(hacim, {b}))",
    "getiri(kapanis, {a}) - getiri(kapanis, {b})",
    "zskor(oran(kapanis, enbuyuk(kapanis, {b})), {c})",
    "oran(ema(getiri(kapanis, 1), {a}), std(getiri(kapanis, 1), {b}))",
    "sira(getiri(kapanis, {a}), {c})",
    "zskor(oran(std(getiri(kapanis, 1), {a}), std(getiri(kapanis, 1), {b})), {c})",
    "getiri(kapanis, {a}) - getiri(xu100, {a})",
    "oran(kapanis - enkucuk(kapanis, {b}), enbuyuk(kapanis, {b}) - enkucuk(kapanis, {b}))",
    "zskor(getiri(kapanis, {a}) * oran(hacim, ort(hacim, {b})), {c})",
)


def yeni_id(on_ek: str = "g") -> str:
    zaman = datetime.now(tz=ISTANBUL).strftime("%Y%m%d%H%M%S")
    return f"{on_ek}-{zaman}-{random.getrandbits(24):06x}"


def parmak_izi(genom: dict) -> str:
    """Iki genom ayni davranisi tanimliyorsa ayni iz (id, aciklama, kaynak haric)."""
    cekirdek = {k: genom.get(k) for k in ("ayarlar", "ek_degiskenler", "cikarilan_degiskenler",
                                          "ek_hisseler")}
    return hashlib.sha1(json.dumps(cekirdek, sort_keys=True, default=str).encode()).hexdigest()[:12]


def taban_genom() -> dict:
    return {"id": "taban", "ebeveyn": [], "kaynak": "taban",
            "aciklama": "config/*.yaml temel ayarlari", "ayarlar": {}, "ek_degiskenler": [],
            "cikarilan_degiskenler": [], "ek_hisseler": []}


def _al(d: dict, yol: str):
    for parca in yol.split("."):
        if not isinstance(d, dict) or parca not in d:
            return None
        d = d[parca]
    return d


def _koy(d: dict, yol: str, deger) -> None:
    parcalar = yol.split(".")
    for parca in parcalar[:-1]:
        d = d.setdefault(parca, {})
    d[parcalar[-1]] = deger


def etkin_deger(genom: dict, yol: str, taban_ayar: dict):
    v = _al(genom.get("ayarlar") or {}, yol)
    return v if v is not None else _al(taban_ayar, yol)


def sinirla(yol: str, deger):
    alt, ust, tur = PARAMETRELER[yol]
    if tur == "secim":
        return deger if deger in alt else alt[0]
    deger = min(max(deger, alt), ust)
    return int(round(deger)) if tur is int else round(float(deger), 4)


def dogrula(genom: dict) -> dict:
    """Genomu sinirlar icine ceker, gecersiz formulleri ve bilinmeyen ayarlari atar."""
    g = copy.deepcopy(genom)
    temiz: dict = {}
    for yol in PARAMETRELER:
        v = _al(g.get("ayarlar") or {}, yol)
        if v is not None:
            _koy(temiz, yol, sinirla(yol, v))
    ek_testler = [t for t in (_al(g.get("ayarlar") or {}, "degerlendirme.ek_testler") or [])
                  if t in EK_TESTLER]
    if ek_testler:
        _koy(temiz, "degerlendirme.ek_testler", sorted(set(ek_testler)))
    g["ayarlar"] = temiz
    gecerli = []
    for d in g.get("ek_degiskenler") or []:
        try:
            d["formul"] = formul.dogrula(d["formul"], _izinli_seriler())
        except (formul.FormulHatasi, KeyError):
            continue
        d.setdefault("grup", 9)
        d.update({"kaynak": "formul", "dalga": 1, "durum": "aday",
                  "olcum": d.get("olcum") if d.get("olcum") in ("kesitsel", "havuz") else "kesitsel"})
        d.setdefault("beklenen_yon", "belirsiz")
        if d["beklenen_yon"] not in ("negatif", "pozitif", "belirsiz"):
            d["beklenen_yon"] = "belirsiz"
        d.setdefault("hesap", d["formul"])
        gecerli.append(d)
    g["ek_degiskenler"] = gecerli[:15]
    g["cikarilan_degiskenler"] = sorted(set(g.get("cikarilan_degiskenler") or []))
    g["ek_hisseler"] = g.get("ek_hisseler") or []
    return g


def _izinli_seriler() -> set[str]:
    from mesa.ayarlar import tum_piyasa_serileri
    return {k.lower() for k in tum_piyasa_serileri()}


# ---------------------------------------------------------------- uretim

def mutasyon(ebeveyn: dict, taban_ayar: dict, rng: random.Random, kac: int | None = None) -> dict:
    """1-3 ayari sinirlar icinde rastgele kaydirir; bazen ek testi acar/kapatir."""
    g = copy.deepcopy(ebeveyn)
    g.update({"id": yeni_id(), "ebeveyn": [ebeveyn["id"]], "kaynak": "mutasyon"})
    degisen = []
    for yol in rng.sample(list(PARAMETRELER), kac or rng.randint(1, 3)):
        alt, ust, tur = PARAMETRELER[yol]
        simdiki = etkin_deger(g, yol, taban_ayar)
        if tur == "secim":
            yeni = rng.choice([x for x in alt if x != simdiki] or list(alt))
        else:
            olcek = (ust - alt) * 0.15
            yeni = sinirla(yol, (simdiki if simdiki is not None else (alt + ust) / 2)
                           + rng.gauss(0, olcek))
        g.setdefault("ayarlar", {})
        _koy(g["ayarlar"], yol, yeni)
        degisen.append(f"{yol}: {simdiki} -> {yeni}")
    if rng.random() < 0.25:
        mevcut = set(_al(g["ayarlar"], "degerlendirme.ek_testler") or [])
        test = rng.choice(EK_TESTLER)
        mevcut ^= {test}
        _koy(g["ayarlar"], "degerlendirme.ek_testler", sorted(mevcut))
        degisen.append(f"ek test {test}: {'acik' if test in mevcut else 'kapali'}")
    g["aciklama"] = "; ".join(degisen)
    return dogrula(g)


def rastgele_formul(rng: random.Random) -> str:
    a = rng.choice((3, 5, 10, 20))
    b = rng.choice((20, 40, 60, 120))
    c = rng.choice((60, 120, 250))
    return rng.choice(FORMUL_SABLONLARI).format(a=a, b=max(b, a + 1), c=c)


def formul_ekle(ebeveyn: dict, oneriler: list[dict], kaynak: str) -> dict:
    """Ebeveyne yeni formul degiskenleri ekler (aynisi varsa eklemez)."""
    g = copy.deepcopy(ebeveyn)
    mevcut = {d["formul"] for d in g.get("ek_degiskenler") or []}
    eklenen = []
    for o in oneriler:
        try:
            f = formul.dogrula(o["formul"], _izinli_seriler())
        except (formul.FormulHatasi, KeyError):
            continue
        if f in mevcut:
            continue
        kimlik = o.get("id") or "f_" + hashlib.sha1(f.encode()).hexdigest()[:8]
        kimlik = "f_" + "".join(ch for ch in str(kimlik).lower() if ch.isalnum() or ch == "_")[:30].removeprefix("f_")
        g.setdefault("ek_degiskenler", []).append({
            "id": kimlik, "formul": f, "grup": 9, "beklenen_yon": o.get("beklenen_yon", "belirsiz"),
            "hesap": o.get("gerekce") or f})
        mevcut.add(f)
        eklenen.append(f"{kimlik} = {f}")
    g.update({"id": yeni_id(), "ebeveyn": [ebeveyn["id"]], "kaynak": kaynak,
              "aciklama": "yeni degisken: " + " | ".join(eklenen) if eklenen else "ekleme yok"})
    return dogrula(g)


def caprazla(a: dict, b: dict, rng: random.Random) -> dict:
    """Iki genomun ayarlarini rastgele karistirir, formul degiskenlerini birlestirir."""
    g = copy.deepcopy(a)
    for yol in PARAMETRELER:
        vb = _al(b.get("ayarlar") or {}, yol)
        if vb is not None and rng.random() < 0.5:
            _koy(g.setdefault("ayarlar", {}), yol, vb)
    gorulen = {d["formul"] for d in g.get("ek_degiskenler") or []}
    for d in b.get("ek_degiskenler") or []:
        if d["formul"] not in gorulen:
            g.setdefault("ek_degiskenler", []).append(copy.deepcopy(d))
    kodlar = {h["kod"] for h in g.get("ek_hisseler") or []}
    g["ek_hisseler"] = (g.get("ek_hisseler") or []) + [h for h in b.get("ek_hisseler") or []
                                                        if h["kod"] not in kodlar]
    g.update({"id": yeni_id(), "ebeveyn": [a["id"], b["id"]], "kaynak": "caprazlama",
              "aciklama": f"{a['id']} x {b['id']}"})
    return dogrula(g)


def evren_genislet(ebeveyn: dict, yeni_hisseler: list[dict]) -> dict:
    g = copy.deepcopy(ebeveyn)
    kodlar = {h["kod"] for h in g.get("ek_hisseler") or []}
    eklenen = [h for h in yeni_hisseler if h["kod"] not in kodlar]
    g["ek_hisseler"] = (g.get("ek_hisseler") or []) + eklenen
    g.update({"id": yeni_id(), "ebeveyn": [ebeveyn["id"]], "kaynak": "evren",
              "aciklama": "evrene eklenen: " + ", ".join(h["kod"] for h in eklenen)})
    return dogrula(g)


def birlestirilmis_ayar(genom: dict, taban_ayar: dict) -> dict:
    return derin_birlestir(taban_ayar, genom.get("ayarlar") or {})
