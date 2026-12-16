"""Guvenli formul dili: evrim dongusunun (ve yapay zekanin) onerdigi degiskenler icin.

Ornek: "zskor(getiri(kapanis, 5) - getiri(endeks, 5), 60)"

Kurallar (dogrulama hepsini zorlar; kod calistirilmaz, yalniz izinli islemler degerlendirilir):
  * Adlar: fiyat alanlari (kapanis, acilis, yuksek, dusuk, hacim), hissenin sektor endeksi
    (endeks) ve piyasa/sektor serileri (xu100, usdtry, brent, xbank ...; kucuk harf).
  * Fonksiyonlar: asagidaki FONKSIYONLAR sozlugu. Pencere/gecikme argumani 1..260 tamsayi.
  * Islemler: + - * / ve tekli eksi. Sayi sabitleri.
  * Butun islemler yalniz gecmisi kullanir (gelecege kaydirma yoktur): look-ahead imkansiz.
  * En fazla 40 dugum.
"""

from __future__ import annotations

import ast

import numpy as np
import pandas as pd

FIYAT_ALANLARI = ("kapanis", "acilis", "yuksek", "dusuk", "hacim")
MAKS_DUGUM = 40
MAKS_PENCERE = 260


class FormulHatasi(ValueError):
    pass


def _n(x) -> int:
    return int(x)


def _rsi(s: pd.Series, n: int) -> pd.Series:
    from mesa.teknik import rsi
    return rsi(s, n)


# ad -> (seri arg sayisi, pencere arg var mi, fonksiyon)
FONKSIYONLAR = {
    "getiri": (1, True, lambda s, n: s.pct_change(_n(n), fill_method=None)),
    "fark": (1, True, lambda s, n: s - s.shift(_n(n))),
    "gecikme": (1, True, lambda s, n: s.shift(_n(n))),
    "ort": (1, True, lambda s, n: s.rolling(_n(n), min_periods=_n(n)).mean()),
    "std": (1, True, lambda s, n: s.rolling(_n(n), min_periods=_n(n)).std(ddof=1)),
    "enbuyuk": (1, True, lambda s, n: s.rolling(_n(n), min_periods=_n(n)).max()),
    "enkucuk": (1, True, lambda s, n: s.rolling(_n(n), min_periods=_n(n)).min()),
    "ema": (1, True, lambda s, n: s.ewm(span=_n(n), adjust=False, min_periods=_n(n)).mean()),
    "zskor": (1, True, lambda s, n: (s - s.rolling(_n(n), min_periods=_n(n)).mean())
              / s.rolling(_n(n), min_periods=_n(n)).std(ddof=1).replace(0.0, np.nan)),
    "sira": (1, True, lambda s, n: s.rolling(_n(n), min_periods=_n(n)).rank(pct=True)),
    "rsi": (1, True, _rsi),
    "oran": (2, False, lambda a, b: a / b.replace(0.0, np.nan)),
    "log": (1, False, lambda s: np.log(s.where(s > 0))),
    "mutlak": (1, False, lambda s: s.abs()),
    "isaret": (1, False, lambda s: np.sign(s)),
}
_IKILI = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b,
          ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b}


def _agac(formul: str) -> ast.Expression:
    if not isinstance(formul, str) or not formul.strip() or len(formul) > 400:
        raise FormulHatasi("formul bos ya da cok uzun")
    try:
        return ast.parse(formul.strip(), mode="eval")
    except SyntaxError as e:
        raise FormulHatasi(f"sozdizimi hatasi: {e.msg}") from None


def adlar(formul: str) -> set[str]:
    return {d.id for d in ast.walk(_agac(formul)) if isinstance(d, ast.Name)
            and d.id not in FONKSIYONLAR}


def dogrula(formul: str, izinli_seriler: set[str] | None = None) -> str:
    """Formulu dogrular; gecerliyse sadelestirilmis metni dondurur, degilse FormulHatasi."""
    agac = _agac(formul)
    izinli = set(FIYAT_ALANLARI) | {"endeks"} | {s.lower() for s in (izinli_seriler or set())}
    dugumler = list(ast.walk(agac))
    if len(dugumler) > MAKS_DUGUM:
        raise FormulHatasi(f"formul cok karmasik ({len(dugumler)} dugum > {MAKS_DUGUM})")

    def denetle(d, seri_bekleniyor=True):
        if isinstance(d, ast.Expression):
            return denetle(d.body)
        if isinstance(d, ast.Constant):
            if not isinstance(d.value, (int, float)) or isinstance(d.value, bool):
                raise FormulHatasi("yalniz sayi sabitleri")
            return
        if isinstance(d, ast.Name):
            if d.id not in izinli:
                raise FormulHatasi(f"bilinmeyen seri: {d.id}")
            return
        if isinstance(d, ast.UnaryOp) and isinstance(d.op, ast.USub):
            return denetle(d.operand)
        if isinstance(d, ast.BinOp) and type(d.op) in _IKILI:
            denetle(d.left)
            denetle(d.right)
            return
        if isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id in FONKSIYONLAR:
            seri_say, pencereli, _ = FONKSIYONLAR[d.func.id]
            if d.keywords:
                raise FormulHatasi("anahtar kelimeli arguman yok")
            if len(d.args) != seri_say + (1 if pencereli else 0):
                raise FormulHatasi(f"{d.func.id}: arguman sayisi yanlis")
            for a in d.args[:seri_say]:
                denetle(a)
            if pencereli:
                p = d.args[-1]
                if not (isinstance(p, ast.Constant) and isinstance(p.value, int)
                        and not isinstance(p.value, bool) and 1 <= p.value <= MAKS_PENCERE):
                    raise FormulHatasi(f"{d.func.id}: pencere 1..{MAKS_PENCERE} tamsayi olmali")
            return
        raise FormulHatasi(f"izin verilmeyen ifade: {type(d).__name__}")

    denetle(agac)
    return ast.unparse(agac)


def hesapla(formul: str, fiyat: pd.DataFrame, seriler: dict[str, pd.Series]) -> pd.Series:
    """Dogrulanmis formulu degerlendirir. seriler: kucuk harfli ad -> islem gunlerine hizali seri."""
    agac = _agac(dogrula(formul, set(seriler)))
    indeks = fiyat.index

    def deger(d):
        if isinstance(d, ast.Expression):
            return deger(d.body)
        if isinstance(d, ast.Constant):
            return float(d.value)
        if isinstance(d, ast.Name):
            if d.id in FIYAT_ALANLARI:
                return (fiyat[d.id].astype(float) if d.id in fiyat
                        else pd.Series(np.nan, index=indeks, dtype=float))
            return seriler.get(d.id, pd.Series(np.nan, index=indeks, dtype=float))
        if isinstance(d, ast.UnaryOp):
            return -deger(d.operand)
        if isinstance(d, ast.BinOp):
            return _IKILI[type(d.op)](deger(d.left), deger(d.right))
        seri_say, pencereli, fn = FONKSIYONLAR[d.func.id]
        argumanlar = [deger(a) for a in d.args[:seri_say]]
        argumanlar = [a if isinstance(a, pd.Series) else pd.Series(a, index=indeks, dtype=float)
                      for a in argumanlar]
        if pencereli:
            argumanlar.append(d.args[-1].value)
        return fn(*argumanlar)

    sonuc = deger(agac)
    if not isinstance(sonuc, pd.Series):
        sonuc = pd.Series(float(sonuc), index=indeks)
    return sonuc.astype(float).replace([np.inf, -np.inf], np.nan)
