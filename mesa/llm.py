"""Haber basliklarini yon ve siddete gore siniflandirir. SORUMLU: A.

Saglayici zinciri (config/haber.yaml > llm_sirasi), hepsi ucretsiz: Gemini -> Groq -> Cloudflare
Workers AI -> OpenRouter -> Z.ai -> NVIDIA NIM -> Cohere -> Hugging Face -> Pollinations
(anahtarsiz) -> FinTurkBERT (yerel model) -> sozluk. Biri cevap vermezse (anahtar yok, ag hatasi,
429/5xx, zaman asimi, gecersiz JSON, gunluk sinir dolu) siradakine sorulur. Son iki halka
internete/anahtara bagli degildir; sistem hicbir anahtar olmadan da haber skoru uretir.

Her sonuc, hangi saglayicinin cevap verdigini kaydeder (saydamlik: raporda ve arayuzde gorunur).
"""

from __future__ import annotations

import json
import math
import os
import re
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache

import requests
import yaml

from mesa import anahtarlar
from mesa.ayarlar import CONFIG, bugun

OLAYLAR = ("bilanco", "temettu", "sozlesme", "yatirim", "dava_ceza", "yonetim",
           "sermaye", "derecelendirme", "makro", "diger")

SISTEM = (
    "Sen Borsa Istanbul haberlerini siniflandiran bir analistsin. Her baslik icin, basligin "
    "ilgili hissenin fiyatina kisa vadede etkisini degerlendir. Yalniz JSON dondur: "
    '{"sonuclar":[{"i":<sira>,"yon":<-1..1 ondalik>,"siddet":<1..5 tamsayi>,'
    '"olay":"<' + "|".join(OLAYLAR) + '>","ilgili":<true|false>}]}. '
    "yon: -1 cok olumsuz, 0 notr, +1 cok olumlu. ilgili: baslik gercekten o sirketle ilgiliyse true. "
    "Yatirim tavsiyesi verme, yalniz siniflandir."
)


@dataclass
class Sonuc:
    yon: float
    siddet: int
    olay: str
    ilgili: bool
    saglayici: str


@dataclass
class Gunluk:
    """Bir calismada hangi saglayicinin kac paket cevapladigi / neden atlandigi."""
    cevap: Counter = field(default_factory=Counter)
    hata: dict = field(default_factory=dict)


class SaglayiciHatasi(Exception):
    pass


@lru_cache
def ayar() -> dict:
    return yaml.safe_load((CONFIG / "haber.yaml").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- yanit cozumleme

def _json_ayikla(metin: str) -> dict:
    """Model ciktisindan JSON nesnesini cikarir (``` bloklari, on/son metin toleransi)."""
    metin = metin.strip()
    metin = re.sub(r"^```(?:json)?\s*|\s*```$", "", metin, flags=re.S)
    try:
        return json.loads(metin)
    except json.JSONDecodeError:
        bas, son = metin.find("{"), metin.rfind("}")
        if bas == -1 or son <= bas:
            raise SaglayiciHatasi("yanitta JSON yok") from None
        try:
            return json.loads(metin[bas:son + 1])
        except json.JSONDecodeError as e:
            raise SaglayiciHatasi(f"gecersiz JSON: {e}") from None


def yanit_dogrula(veri: dict | list, n: int, saglayici: str) -> list[Sonuc]:
    """Yaniti dogrular ve kirpar; eksik/bozuk bir oge varsa tum paket reddedilir."""
    ogeler = veri.get("sonuclar") if isinstance(veri, dict) else veri
    if not isinstance(ogeler, list):
        raise SaglayiciHatasi("'sonuclar' listesi yok")
    sirali: dict[int, Sonuc] = {}
    for o in ogeler:
        try:
            i = int(o["i"])
            yon = max(-1.0, min(1.0, float(o["yon"])))
            siddet = max(1, min(5, int(round(float(o.get("siddet", 1))))))
        except (KeyError, TypeError, ValueError) as e:
            raise SaglayiciHatasi(f"bozuk oge: {o!r}") from e
        olay = str(o.get("olay", "diger")).lower()
        olay = olay if olay in OLAYLAR else "diger"
        ilgili = bool(o.get("ilgili", True))
        if 0 <= i < n:
            sirali[i] = Sonuc(round(yon, 3), siddet, olay, ilgili, saglayici)
    if len(sirali) != n:
        raise SaglayiciHatasi(f"{n} basliktan {len(sirali)} tanesi yanitlandi")
    return [sirali[i] for i in range(n)]


def _istem(basliklar: list[dict]) -> str:
    satirlar = [f'{i}. [{b["kod"]} - {b.get("ad", b["kod"])}] {b["baslik"]}'
                for i, b in enumerate(basliklar)]
    return "Basliklar:\n" + "\n".join(satirlar)


# ---------------------------------------------------------------- saglayicilar

def _model(ad: str, c: dict) -> str:
    return os.getenv(f"MESA_MODEL_{ad.upper()}") or c["model"]


def _post(adres: str, govde: dict, basliklar: dict, zaman_asimi: float) -> dict:
    for deneme in range(2):
        try:
            r = requests.post(adres, json=govde, headers=basliklar, timeout=zaman_asimi)
        except requests.RequestException as e:
            if deneme == 0:
                continue
            raise SaglayiciHatasi(f"ag hatasi: {type(e).__name__}") from None
        if r.status_code in (429, 500, 502, 503, 504) and deneme == 0:
            time.sleep(float(r.headers.get("retry-after", 2) or 2))
            continue
        if r.status_code >= 400:
            raise SaglayiciHatasi(f"HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError:
            raise SaglayiciHatasi("JSON olmayan HTTP yaniti") from None
    raise SaglayiciHatasi("yanit alinamadi")


def _mesaj(basliklar) -> tuple[str, str]:
    """Haber basliklari listesi ya da serbest {'sistem', 'istem'} istegi."""
    if isinstance(basliklar, dict):
        return basliklar["sistem"], basliklar["istem"]
    return SISTEM, _istem(basliklar)


def _openai_uyumlu(ad: str, c: dict, anahtar: str | None, basliklar,
                   zaman_asimi: float) -> str:
    sistem, istem = _mesaj(basliklar)
    govde = {"model": _model(ad, c), "temperature": 0,
             "messages": [{"role": "system", "content": sistem},
                          {"role": "user", "content": istem}]}
    if c.get("json_modu"):
        govde["response_format"] = {"type": "json_object"}
    adres = c["adres"]
    if "{hesap}" in adres:
        hesap = anahtarlar.al(c.get("ek_anahtar", ""))
        if not hesap:
            raise SaglayiciHatasi(f"{c.get('ek_anahtar')} yok")
        adres = adres.format(hesap=hesap)
    basliklar_http = {"Content-Type": "application/json"}
    if anahtar:
        basliklar_http["Authorization"] = f"Bearer {anahtar}"
    veri = _post(adres, govde, basliklar_http, zaman_asimi)
    try:
        return veri["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        raise SaglayiciHatasi("beklenmeyen yanit bicimi") from None


def _gemini(ad: str, c: dict, anahtar: str, basliklar, zaman_asimi: float) -> str:
    sistem, istem = _mesaj(basliklar)
    govde = {"systemInstruction": {"parts": [{"text": sistem}]},
             "contents": [{"role": "user", "parts": [{"text": istem}]}],
             "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}}
    veri = _post(c["adres"].format(model=_model(ad, c)), govde,
                 {"x-goog-api-key": anahtar, "Content-Type": "application/json"}, zaman_asimi)
    try:
        return "".join(p.get("text", "") for p in veri["candidates"][0]["content"]["parts"])
    except (KeyError, IndexError, TypeError):
        raise SaglayiciHatasi("beklenmeyen yanit bicimi") from None


@lru_cache(maxsize=1)
def _yerel_boru(model: str):
    """FinTurkBERT (ya da config'teki baska model) icin transformers pipeline'i; bir kez yuklenir."""
    try:
        from transformers import pipeline
    except ImportError:
        raise SaglayiciHatasi("transformers kurulu degil (requirements-yerel.txt)") from None
    try:
        return pipeline("text-classification", model=model, top_k=None, truncation=True,
                        max_length=64)
    except Exception as e:   # indirme/yukleme hatasi
        raise SaglayiciHatasi(f"model yuklenemedi: {type(e).__name__}") from None


_ETIKET = {"negative": -1, "label_0": -1, "neutral": 0, "label_1": 0, "positive": 1, "label_2": 1}


def yerel_sonuc(olasiliklar: list[dict], baslik: str, ad: str = "finturkbert") -> Sonuc:
    """[{label, score}, ...] -> Sonuc. yon = P(olumlu) - P(olumsuz); siddet guvenle artar."""
    p = {-1: 0.0, 0: 0.0, 1: 0.0}
    for o in olasiliklar:
        yon = _ETIKET.get(str(o["label"]).lower())
        if yon is None:
            raise SaglayiciHatasi(f"bilinmeyen etiket {o['label']}")
        p[yon] += float(o["score"])
    yon = p[1] - p[-1]
    baskin = max(p, key=p.get)
    siddet = 1 if baskin == 0 else int(round(1 + 4 * max(p[1], p[-1]) ** 2))
    return Sonuc(round(yon, 3), max(1, min(5, siddet)), _olay(_sade(baslik)), True, ad)


def _yerel(ad: str, c: dict, basliklar: list[dict]) -> list[Sonuc]:
    boru = _yerel_boru(_model(ad, c))
    metinler = [b["baslik"] for b in basliklar]
    try:
        cikti = boru(metinler)
    except Exception as e:
        raise SaglayiciHatasi(f"model calismadi: {type(e).__name__}") from None
    return [yerel_sonuc(o if isinstance(o, list) else [o], m, ad) for o, m in zip(cikti, metinler)]


TURLER = {"openai": _openai_uyumlu, "gemini": _gemini}


# ---------------------------------------------------------------- sozluk (cevrimdisi yedek)

def _sade(metin: str) -> str:
    metin = metin.replace("İ", "i").replace("I", "ı").lower()
    tablo = str.maketrans("çğıöşü", "cgiosu")
    metin = unicodedata.normalize("NFKD", metin.translate(tablo))
    return "".join(ch for ch in metin if not unicodedata.combining(ch))


# kok -> (yon, siddet). Kokler sadelestirilmis (Turkce harfsiz) yazilir; ek almis bicimleri yakalar.
OLUMLU = {
    "rekor": (0.7, 3), "artis": (0.4, 2), "yukseli": (0.4, 2), "kar acikla": (0.5, 3),
    "net kar": (0.3, 2), "temettu": (0.5, 3), "kar payi": (0.5, 3), "sozlesme imza": (0.6, 3),
    "ihale kazan": (0.7, 4), "anlasma": (0.4, 2), "siparis": (0.5, 3), "ihracat": (0.3, 2),
    "geri alim": (0.6, 3), "pay geri": (0.6, 3), "not artir": (0.7, 4), "hedef fiyat yukselt": (0.6, 3),
    "al tavsiye": (0.5, 3), "notu yukselt": (0.7, 4), "notunu yukselt": (0.7, 4),
    "notu artir": (0.7, 4), "notunu artir": (0.7, 4), "bedelsiz": (0.5, 3), "buyume": (0.3, 2), "yatirim": (0.3, 2),
    "teslimat": (0.3, 2), "ortaklik": (0.3, 2), "onay": (0.3, 2), "beklenti ust": (0.6, 3),
    "guclu": (0.3, 2), "toparlan": (0.3, 2), "zirve": (0.4, 2),
}
OLUMSUZ = {
    "zarar": (-0.6, 3), "dusus": (-0.4, 2), "geriledi": (-0.4, 2), "dustu": (-0.4, 2),
    "ceza": (-0.6, 3), "sorusturma": (-0.7, 4), "dava": (-0.5, 3), "iflas": (-1.0, 5),
    "konkordato": (-0.9, 5), "grev": (-0.6, 3), "kaza": (-0.6, 3), "iptal": (-0.5, 3),
    "not dusur": (-0.7, 4), "notu dusur": (-0.7, 4), "notunu dusur": (-0.7, 4), "hedef fiyat dusur": (-0.6, 3), "sat tavsiye": (-0.5, 3),
    "bedelli": (-0.3, 2), "istifa": (-0.4, 2), "uyari": (-0.3, 2), "kayip": (-0.5, 3),
    "beklenti alt": (-0.6, 3), "zayif": (-0.3, 2), "satis baski": (-0.4, 2), "durdur": (-0.5, 3),
    "spk": (-0.2, 1), "yaptirim": (-0.6, 3), "geri cagir": (-0.5, 3), "sert dus": (-0.6, 3),
}
OLAY_IPUCU = {"bilanco": ("bilanco", "kar acikla", "net kar", "ceyrek", "zarar"),
              "temettu": ("temettu", "kar payi"),
              "sozlesme": ("sozlesme", "ihale", "siparis", "anlasma"),
              "yatirim": ("yatirim", "fabrika", "kapasite"),
              "dava_ceza": ("dava", "ceza", "sorusturma", "yaptirim"),
              "yonetim": ("genel mudur", "istifa", "atama", "yonetim kurulu"),
              "sermaye": ("bedelli", "bedelsiz", "sermaye", "geri alim"),
              "derecelendirme": ("not artir", "not dusur", "notu", "notunu", "hedef fiyat",
                                 "tavsiye")}


def sozluk_siniflandir(baslik: str) -> Sonuc:
    s = _sade(baslik)
    puanlar = [v for k, v in {**OLUMLU, **OLUMSUZ}.items() if k in s]
    if not puanlar:
        return Sonuc(0.0, 1, _olay(s), True, "sozluk")
    yon = math.tanh(sum(p[0] for p in puanlar))   # birden cok ipucu: doygun toplama
    siddet = max(p[1] for p in puanlar)
    return Sonuc(round(yon, 3), siddet, _olay(s), True, "sozluk")


def _olay(s: str) -> str:
    for olay, ipuclari in OLAY_IPUCU.items():
        if any(ip in s for ip in ipuclari):
            return olay
    return "diger"


# ---------------------------------------------------------------- zincir

class Zincir:
    """Saglayicilari sirayla dener; gunluk sinirlari bir calisma boyunca sayar."""

    def __init__(self, sira: list[str] | None = None, sayac: dict[str, int] | None = None):
        c = ayar()
        self.sira = list(sira or c["llm_sirasi"])
        self.sayac = Counter(sayac or {})
        self.gunluk = Gunluk()
        self.zaman_asimi = float(c.get("zaman_asimi_sn", 40))

    def _dene(self, ad: str, basliklar: list[dict]) -> list[Sonuc]:
        if ad == "sozluk":
            return [sozluk_siniflandir(b["baslik"]) for b in basliklar]
        c = ayar()["saglayicilar"].get(ad)
        if c is None:
            raise SaglayiciHatasi("tanimsiz saglayici")
        if c["tur"] == "yerel":
            return _yerel(ad, c, basliklar)
        anahtar = None if c.get("anahtarsiz") else anahtarlar.al(c["anahtar"])
        if not anahtar and not c.get("anahtarsiz"):
            raise SaglayiciHatasi("anahtar yok")
        if self.sayac[ad] >= int(c.get("gunluk_max", 10**9)):
            raise SaglayiciHatasi("gunluk sinir doldu")
        self.sayac[ad] += 1
        metin = TURLER[c["tur"]](ad, c, anahtar, basliklar, self.zaman_asimi)
        return yanit_dogrula(_json_ayikla(metin), len(basliklar), ad)

    def siniflandir(self, basliklar: list[dict]) -> list[Sonuc]:
        """basliklar: [{"kod", "ad", "baslik"}]. Her zaman len(basliklar) sonuc doner."""
        if not basliklar:
            return []
        boy = int(ayar().get("paket_boyu", 20))
        sonuc: list[Sonuc] = []
        for bas in range(0, len(basliklar), boy):
            paket = basliklar[bas:bas + boy]
            for ad in self.sira:
                try:
                    cevap = self._dene(ad, paket)
                except SaglayiciHatasi as e:
                    self.gunluk.hata[ad] = str(e)
                    continue
                except Exception as e:   # beklenmeyen hata da hatti durdurmaz: siradakine gec
                    self.gunluk.hata[ad] = f"beklenmeyen {type(e).__name__}"
                    continue
                self.gunluk.cevap[ad] += 1
                sonuc.extend(cevap)
                break
            else:   # sozluk sirada yoksa bile sonuc garanti edilir
                sonuc.extend(sozluk_siniflandir(b["baslik"]) for b in paket)
                self.gunluk.cevap["sozluk"] += 1
        return sonuc


def serbest_json(sistem: str, istem: str, sira: list[str] | None = None) -> tuple[dict | None, str]:
    """Serbest istek: saglayicilari sirayla dener, ilk gecerli JSON nesnesini dondurur.
    Yerel model ve sozluk bu is icin kullanilamaz. Donus: (veri ya da None, cevaplayan/neden)."""
    c = ayar()
    sira = sira or [s for s in c["llm_sirasi"] if c["saglayicilar"].get(s, {}).get("tur") in
                    ("openai", "gemini")]
    z = Zincir(sira=sira)
    nedenler = []
    for ad in sira:
        sc = c["saglayicilar"][ad]
        anahtar = None if sc.get("anahtarsiz") else anahtarlar.al(sc.get("anahtar", ""))
        if not anahtar and not sc.get("anahtarsiz"):
            nedenler.append(f"{ad}: anahtar yok")
            continue
        try:
            metin = TURLER[sc["tur"]](ad, sc, anahtar, {"sistem": sistem, "istem": istem},
                                      z.zaman_asimi)
            return _json_ayikla(metin), ad
        except SaglayiciHatasi as e:
            nedenler.append(f"{ad}: {e}")
        except Exception as e:   # beklenmeyen hata da zinciri durdurmaz
            nedenler.append(f"{ad}: {type(e).__name__}")
    return None, "; ".join(nedenler)


def saglayici_test(ad: str) -> tuple[bool, str]:
    """`mesa anahtar-test` icin: tek ornek baslikla saglayiciyi dener."""
    ornek = [{"kod": "THYAO", "ad": "Turk Hava Yollari",
              "baslik": "THY yolcu sayisinda rekor artis acikladi"}]
    z = Zincir(sira=[ad])
    try:
        s = z._dene(ad, ornek)[0]
    except SaglayiciHatasi as e:
        return False, str(e)
    except Exception as e:   # beklenmeyen: yine de tum testi durdurma
        return False, f"{type(e).__name__}: {e}"
    return True, f"yon={s.yon:+.2f} siddet={s.siddet} olay={s.olay}"


def bugun_iso() -> str:
    d: date = bugun()
    return d.isoformat()
