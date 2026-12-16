"""Yapay zekanin yazdigi Python degisken onerileri: OTOMATIK CALISTIRILMAZ.

Oneri `oneriler/kod/<id>.py` dosyasina yazilir ve evrim is akisi bunu ayri bir dalda pull request
olarak acar. Dosya hicbir yerden ice aktarilmaz ve testlerde calistirilmaz; kullanici inceleyip
birlestirir, isterse `config/degiskenler.yaml`'a `kaynak: python` kaydi ekler.
Gerekce: haber basliklari gibi dis girdiler yapay zekayi zararli kod yazmaya yoneltebilir; bu kod
depoya yazma yetkisiyle kendiliginden calismamali.
"""

from __future__ import annotations

import ast
import re

from mesa import llm
from mesa.ayarlar import KOK, bugun

SISTEM = (
    "Borsa Istanbul icin yeni bir gunluk hisse degiskeni oneren nicel arastirmacisin. Yalniz "
    "pandas ve numpy kullanan tek bir Python fonksiyonu yaz: "
    "def hesapla(fiyat: pd.DataFrame, piyasa: dict[str, pd.DataFrame]) -> pd.Series. "
    "fiyat sutunlari: acilis, yuksek, dusuk, kapanis, hacim (tarih indeksli). piyasa: XU100, "
    "USDTRY, BRENT ... -> ayni sutunlar. t gunundeki deger yalniz t ve onceki gunleri kullanmali "
    "(shift(-n) yasak). Dosya, ag, sistem cagrisi yok. "
    'Yalniz JSON dondur: {"id":"kisa_ad","aciklama":"bir paragraf","kod":"...python..."}'
)
YASAK = re.compile(r"\b(import\s+(?!numpy|pandas)|__|open\(|exec|eval|compile|subprocess|socket|"
                   r"requests|urllib|shift\(\s*-)")


def denetle(kod: str) -> str | None:
    """Kabaca guvenlik/bicim denetimi. Sorun varsa aciklama, yoksa None."""
    if YASAK.search(kod):
        return "yasak ifade"
    try:
        agac = ast.parse(kod)
    except SyntaxError as e:
        return f"sozdizimi: {e.msg}"
    if not any(isinstance(d, ast.FunctionDef) and d.name == "hesapla" for d in agac.body):
        return "hesapla fonksiyonu yok"
    return None


def oneri_uret() -> dict | None:
    veri, kaynak = llm.serbest_json(SISTEM, "Mevcut degiskenlerden farkli bilgi tasiyan bir oneri yap.")
    if not isinstance(veri, dict) or not veri.get("kod"):
        return None
    sorun = denetle(str(veri["kod"]))
    if sorun:
        return {"durum": "reddedildi", "neden": sorun, "kaynak": kaynak}
    kimlik = re.sub(r"[^a-z0-9_]", "", str(veri.get("id", "oneri")).lower())[:30] or "oneri"
    ad = f"{bugun():%Y%m%d}_{kimlik}"
    yol = KOK / "oneriler" / "kod" / f"{ad}.py"
    yol.parent.mkdir(parents=True, exist_ok=True)
    aciklama = str(veri.get("aciklama", "")).replace('"""', "'")
    yol.write_text(f'"""Yapay zeka onerisi ({kaynak}, {bugun()}). INCELENMEDEN KULLANILMAZ.\n\n'
                   f'{aciklama}\n"""\n\n{veri["kod"].strip()}\n', encoding="utf-8")
    return {"durum": "yazildi", "dosya": str(yol.relative_to(KOK)), "ad": ad, "kaynak": kaynak,
            "aciklama": aciklama}
