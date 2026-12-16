"""Bilesik 'daha iyi' olcutu ve olcutun kendini sorgulamasi (meta ogrenme).

Gecmis-veri kapisi: aday ile sampiyon arasindaki her metrik farki olcekle bolunup agirlikla
toplanir. Agirliklar sabit degildir: her metrigin, ileri tarihli yarista gercekte kimin iyi
cikacagini ne siklikla dogru tahmin ettigi sayilir ve agirlik (dogru+1)/(toplam+2) ile buna
kaydirilir. Son hakem (ileri tarihli sonuc) bu modulde DEGIL, golge.py'dedir ve degismez.
"""

from __future__ import annotations

import math

from mesa.evrim import depo

# metrik -> olcek (bir 'birim' iyilesme). Hepsinde buyuk deger daha iyi
# (max_dusus negatiftir: -0.20, -0.30'dan iyidir).
METRIKLER = {
    "sharpe": 0.20,
    "kar_faktoru": 0.10,
    "isabet": 0.02,
    "rastgele_yuzdelik": 0.05,
    "max_dusus": 0.05,
    "istikrar": 0.20,
    "toplam_getiri": 0.10,
}
MIN_ISLEM = 30


def agirliklar() -> dict[str, float]:
    return agirliklar_from((depo.oku("olcut.json", {}) or {}).get("sayac") or {})


def farklar(aday: dict, sampiyon: dict) -> dict[str, float]:
    sonuc = {}
    for m, olcek in METRIKLER.items():
        a, s = aday.get(m), sampiyon.get(m)
        if a is None or s is None or not all(map(math.isfinite, (a, s))):
            continue
        sonuc[m] = (a - s) / olcek
    return sonuc


def bilesik(aday: dict, sampiyon: dict, w: dict[str, float] | None = None) -> float:
    w = w or agirliklar()
    f = farklar(aday, sampiyon)
    if not f:
        return float("-inf")
    return round(sum(w.get(m, 1.0) * v for m, v in f.items()) / sum(w.get(m, 1.0) for m in f), 4)


def karli_mi(m: dict) -> tuple[bool, str]:
    """Kullanicinin kurali: 'kar oldugu an gecilebilir'. Karli = toplam getiri > 0, kar faktoru > 1
    ve sonuca guvenmeye yetecek islem sayisi."""
    if (m.get("islem_sayisi") or 0) < MIN_ISLEM:
        return False, f"islem sayisi {m.get('islem_sayisi')} < {MIN_ISLEM}"
    if (m.get("toplam_getiri") or 0) <= 0:
        return False, "toplam getiri <= 0"
    if (m.get("kar_faktoru") or 0) <= 1:
        return False, "kar faktoru <= 1"
    return saglam_mi(m)


def saglam_mi(m: dict) -> tuple[bool, str]:
    """Secim yanliligina karsi kapi (SWOT tur 1): 10 adayin en iyisi sansla iyi gorunebilir.
    Kar; donemin IKI yarisinda da ve maliyet duyarliliginin ust sinirinda da surmeli.
    Bu metrikleri tasimayan eski sonuclar (geriye uyum) kapidan muaf tutulur."""
    if "yari1_getiri" in m and min(m["yari1_getiri"], m["yari2_getiri"]) <= 0:
        return False, "donemin bir yarisinda zarar (tutarsiz)"
    if "yuksek_maliyet_getiri" in m and (m["yuksek_maliyet_getiri"] <= 0
                                          or m.get("yuksek_maliyet_kf", 0) <= 1):
        return False, "yuksek islem maliyetinde zarar"
    return True, "karli ve saglam"


def meta_guncelle(fark_kayitlari: list[dict]) -> dict:
    """fark_kayitlari: [{'farklar': {metrik: fark}, 'ileri_fark': aday - sampiyon ileri skor}].
    Her metrik icin isaret dogru tahmin edildiyse 'dogru' sayaci artar."""
    kayit = depo.oku("olcut.json", {}) or {}
    sayac = kayit.setdefault("sayac", {})
    for r in fark_kayitlari:
        ileri = r.get("ileri_fark")
        if ileri is None or ileri == 0:
            continue
        for m, f in (r.get("farklar") or {}).items():
            if f == 0:
                continue
            s = sayac.setdefault(m, {"dogru": 0, "toplam": 0})
            s["toplam"] += 1
            s["dogru"] += int((f > 0) == (ileri > 0))
    kayit.setdefault("gecmis", []).append({"agirliklar": agirliklar_from(sayac)})
    kayit["gecmis"] = kayit["gecmis"][-104:]
    depo.yaz("olcut.json", kayit)
    return agirliklar()


def agirliklar_from(sayac: dict) -> dict[str, float]:
    ham = {m: (sayac.get(m, {}).get("dogru", 0) + 1) / (sayac.get(m, {}).get("toplam", 0) + 2)
           for m in METRIKLER}
    toplam = sum(ham.values())
    return {m: round(v / toplam * len(ham), 4) for m, v in ham.items()}
