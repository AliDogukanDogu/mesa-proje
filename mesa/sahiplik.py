"""Hisse kimde, kim aliyor? Herkese acik ortaklik verisi. SORUMLU: B (veri).

Kaynaklar (anahtarsiz, resmi API degil; nazik kullanilir, hata olursa hat durmaz):
  * Is Yatirim hisse arama: yabanci payi ve haftalik/aylik degisimi, halka aciklik (tek istek).
  * Is Yatirim sirket karti: ortaklik yapisi (hisse basina bir istek, haftada bir).
  * KAP: ortak/yonetici islem bildirimleri ve pay geri alimlari (hisse basina bir istek, gunde bir).

Bilerek olmayanlar: araci kurum dagilimi (AKD), hesap bazli takas ve emir defteri (derinlik).
Bunlar Borsa Istanbul ve MKK'nin lisansli verisidir; ucretsiz ve izinli bir kaynagi yoktur.
"""

from __future__ import annotations

import html
import json
import re
from datetime import datetime, timedelta

import requests

IS = "https://www.isyatirim.com.tr"
ARAMA_SAYFASI = f"{IS}/tr-tr/analiz/hisse/Sayfalar/gelismis-hisse-arama.aspx"
ARAMA = (f"{IS}/tr-tr/analiz/_Layouts/15/IsYatirim.Website/StockInfo/CompanyInfoAjax.aspx/"
         "getScreenerDataNEW")
KART = f"{IS}/tr-tr/analiz/hisse/Sayfalar/sirket-karti.aspx"
KAP_SIRKETLER = "https://www.kap.org.tr/tr/bist-sirketler"
KAP_BILDIRIM = "https://www.kap.org.tr/tr/bildirim-sorgu-sonuc"
UA = {"User-Agent": "Mozilla/5.0 (MESA ders projesi)", "Accept-Language": "tr-TR,tr;q=0.9"}
# Is Yatirim olcut no -> alan. 44/45 kaynakta "baz" diye etiketli, ama gelen degerler yuzde puan
# (28 Aralik 2026: 100 hissede haftalik -1,7 .. +2,8). Kendi gecmisimizle denetim: `birim_denetle`.
OLCUT = {"40": "yabanci_oran", "44": "yabanci_1h", "45": "yabanci_1a", "11": "halka_acik"}


def _sayi(v) -> float | None:
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def arama_coz(satirlar: list[dict]) -> dict[str, dict[str, float]]:
    """Hisse arama yaniti -> kod: {yabanci_oran (0-1), yabanci_1h/1a (yuzde puan), halka_acik (0-1)}."""
    sonuc = {}
    for s in satirlar:
        kod = str(s.get("Hisse", "")).split(" - ")[0].strip()
        d = {}
        for no, alan in OLCUT.items():
            v = _sayi(s.get(no))
            if v is not None:
                d[alan] = v if alan in ("yabanci_1h", "yabanci_1a") else v / 100
        if kod and d:
            sonuc[kod] = d
    return sonuc


def birim_denetle(gecmis: dict[str, dict[str, float]], oranlar: dict[str, dict], gun: str) -> str | None:
    """Kaynagin haftalik degisimi, sakladigimiz gunluk paylarla ayni buyuklukte mi? Degilse uyari metni."""
    hedef = (datetime.fromisoformat(gun) - timedelta(days=7)).date().isoformat()
    kaynak, bizim = [], []
    for k, d in oranlar.items():
        eski = {g: v for g, v in gecmis.get(k, {}).items() if g <= hedef}
        if eski and "yabanci_1h" in d and "yabanci_oran" in d:
            kaynak.append(abs(d["yabanci_1h"]))
            bizim.append(abs(d["yabanci_oran"] - eski[max(eski)]) * 100)
    if len(bizim) < 50 or not sum(bizim):
        return None
    kat = sum(kaynak) / sum(bizim)
    return None if 0.2 < kat < 5 else f"Yabancı payı değişiminin birimi şüpheli (kaynak / bizim ölçüm = {kat:.2g})"


def yabanci_oranlari(oturum: requests.Session | None = None) -> dict[str, dict[str, float]]:
    s = oturum or requests.Session()
    sayfa = s.get(ARAMA_SAYFASI, headers=UA, timeout=30)
    baslik = {**UA, "Content-Type": "application/json; charset=UTF-8", "Origin": IS,
              "X-Requested-With": "XMLHttpRequest", "Referer": ARAMA_SAYFASI}
    ozet = re.search(r'id="__REQUESTDIGEST"[^>]*value="([^"]+)"', sayfa.text)
    if ozet:
        baslik["X-RequestDigest"] = ozet.group(1)
    olcutler = [["40", "0", "100", "False"], ["44", "-10000", "10000", "False"],
                ["45", "-10000", "10000", "False"], ["11", "0", "100", "False"]]
    r = s.post(ARAMA, headers=baslik, timeout=40, data=json.dumps(
        {"sektor": "", "endeks": "", "takip": "", "oneri": "", "criterias": olcutler, "lang": "1055"}))
    r.raise_for_status()
    return arama_coz(json.loads(r.json().get("d") or "[]"))


def ortaklik_coz(metin: str) -> list[dict]:
    """Sirket karti HTML'i -> [{ad, pay (0-1)}], buyukten kucuge."""
    m = re.search(r"var OrtaklikYapisidata = \[(.*?)\];", metin, re.DOTALL)
    if not m:
        return []
    bulunan = re.findall(r"name\s*:\s*(['\"])(.*?)\1\s*,\s*y\s*:\s*([\d.,]+)", m.group(1))
    ortaklar = [{"ad": html.unescape(ad).strip(), "pay": (_sayi(y) or 0.0) / 100} for _, ad, y in bulunan]
    return sorted((o for o in ortaklar if o["pay"] > 0), key=lambda o: -o["pay"])


def ortaklar(kod: str, oturum: requests.Session | None = None) -> list[dict]:
    r = (oturum or requests).get(KART, params={"hisse": kod}, headers=UA, timeout=30)
    r.raise_for_status()
    return ortaklik_coz(r.text)


def kap_uyeleri_coz(metin: str) -> dict[str, str]:
    """KAP sirket listesi -> hisse kodu: uye kimligi."""
    metin = metin.replace('\\"', '"')
    harita = {}
    for oid, kodlar in re.findall(r'"mkkMemberOid":"([^"]+)"[^{}]*?"stockCode":"([^"]+)"', metin):
        for k in kodlar.split(","):
            harita[k.strip()] = oid
    return harita


def kap_turu(baslik: str) -> str | None:
    """Bildirim basligi -> 'geri_alim' | 'islem' | None (digerleri)."""
    from mesa.llm import _sade

    s = _sade(baslik)
    if "geri alin" in s or "geri alim" in s:
        return "geri_alim"
    if "pay alim satim" in s or "pay alim-satim" in s:
        return "islem"
    return None


def kap_coz(metin: str) -> list[dict]:
    """KAP bildirim sorgu sayfasi -> [{zaman, no, baslik, tur, url}]."""
    metin = metin.replace('\\"', '"')
    satirlar = re.findall(r'"publishDate":"([^"]+)"[^{}]*?"disclosureIndex":(\d+)[^{}]*?"title":"([^"]+)"', metin)
    sonuc, gorulen = [], set()
    for zaman, no, baslik in satirlar:
        try:
            t = datetime.strptime(zaman, "%d.%m.%Y %H:%M:%S")
        except ValueError:
            continue
        if no in gorulen:
            continue
        gorulen.add(no)
        sonuc.append({"zaman": t.isoformat(timespec="minutes"), "no": int(no), "baslik": baslik,
                      "tur": kap_turu(baslik) or "diger", "url": f"https://www.kap.org.tr/tr/Bildirim/{no}"})
    return sonuc


def kap_uyeleri(oturum: requests.Session | None = None) -> dict[str, str]:
    r = (oturum or requests).get(KAP_SIRKETLER, headers=UA, timeout=40)
    r.raise_for_status()
    return kap_uyeleri_coz(r.text)


def kap_bildirimleri(uye: str, gun: int = 30, oturum: requests.Session | None = None) -> list[dict]:
    r = (oturum or requests).get(KAP_BILDIRIM, params={"member": uye}, headers=UA, timeout=30)
    r.raise_for_status()
    sinir = (datetime.now() - timedelta(days=gun)).isoformat()
    return [b for b in kap_coz(r.text) if b["zaman"] >= sinir]
