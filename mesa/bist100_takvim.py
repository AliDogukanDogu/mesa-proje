"""BIST 100 guncelleme takvimi: gunde uc yayin (sabah, ogle, aksam). SORUMLU: A.

GitHub'in zamanlayicisi isleri saatlerce geciktirebiliyor ya da atlayabiliyor (Aralik 2026'da
16:00 UTC isi cogu gun 21:00 UTC'de basladi). Bu yuzden is akisi bir pencerede bircok kez
tetiklenir; bu modul "siradaki yayin yapildi mi?" diye bakar, yapildiysa is hemen biter.
Yalniz standart kitapligi kullanir: is akisi paketleri kurmadan once calistirir.

Kullanim: python mesa/bist100_takvim.py <meta.json> [en_fazla_dk]   -> gerekli yayinin adi ya da bos satir
en_fazla_dk: dilim acilali bundan uzun sure gectiyse bos doner (saat.yml, bozuk bir hatti sonsuza
kadar yeniden baslatmasin diye).
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

ISTANBUL = ZoneInfo("Europe/Istanbul")
SAATLER = {"sabah": "10:30", "ogle": "14:00", "aksam": "18:45"}   # config/bist100.yaml ile ayni


def _an(gun: date, saat: str) -> datetime:
    return datetime.combine(gun, time.fromisoformat(saat), tzinfo=ISTANBUL)


def son_yayin_dilimi(simdi: datetime, saatler: dict[str, str] | None = None) -> tuple[date, str]:
    """Simdiden once acilmis en son dilim (is gunu, ad). Gece ve hafta sonu bir onceki is
    gununun aksam dilimine duser; geciken aksam isi boylece kaybolmaz."""
    saatler = saatler or SAATLER
    simdi = simdi.astimezone(ISTANBUL)
    gun = simdi.date()
    while True:
        if gun.weekday() < 5:
            acik = [ad for ad, s in saatler.items() if _an(gun, s) <= simdi]
            if acik:
                return gun, max(acik, key=lambda ad: saatler[ad])
        gun -= timedelta(days=1)


def gerekli_dilim(meta: dict | None, simdi: datetime | None = None, en_fazla_dk: int | None = None) -> str | None:
    """Son dilim henuz yayinlanmadiysa adi, yayinlandiysa None."""
    simdi = simdi or datetime.now(tz=ISTANBUL)
    gun, ad = son_yayin_dilimi(simdi)
    if en_fazla_dk is not None and simdi - _an(gun, SAATLER[ad]) > timedelta(minutes=en_fazla_dk):
        return None
    yapilan = ((meta or {}).get("dilimler") or {}).get(ad)
    return None if yapilan and yapilan >= gun.isoformat() else ad


if __name__ == "__main__":
    try:
        with open(sys.argv[1], encoding="utf-8") as f:
            okunan = json.load(f)
    except (IndexError, OSError, ValueError):
        okunan = None
    print(gerekli_dilim(okunan, en_fazla_dk=int(sys.argv[2]) if len(sys.argv) > 2 else None) or "")
