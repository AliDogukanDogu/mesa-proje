"""Dalga 2 - TCMB EVDS makro verisi. SORUMLU: B (veri), A (entegrasyon).

EVDS 3 web servisi (2026): taban adres https://evds3.tcmb.gov.tr/igmevdsms-dis/ ; anahtar URL'de
DEGIL, "key" HTTP basliginda gider (05.04.2024'ten beri zorunlu). Eski evds2 adresi veri yerine
HTML dondurur; bu modul HTML gelirse acik bir hata verir.

Yayin gecikmesi (look-ahead onlemi): her deger, kaynaginin kamuya acikladigi tahmini gunden
itibaren kullanilir (ornegin Kasim TUFE'si Aralik basinda aciklanir). Gecikmeler config'te.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import requests
from sqlalchemy import text

from mesa import anahtarlar, db
from mesa.ayarlar import ayarlar, bugun

TABAN = "https://evds3.tcmb.gov.tr/igmevdsms-dis/"


class EvdsHatasi(Exception):
    pass


def _seriler() -> dict:
    return (ayarlar().get("makro") or {}).get("seriler", {})


def evds_coz(veri: dict, kod: str) -> pd.Series:
    """EVDS JSON -> tarih indeksli seri. Sutun adi kodun '.' yerine '_' konmus halidir."""
    ogeler = veri.get("items") if isinstance(veri, dict) else None
    if ogeler is None:
        raise EvdsHatasi("EVDS yanitinda 'items' yok")
    sutun = kod.replace(".", "_")
    tarihler, degerler = [], []
    for o in ogeler:
        ham = o.get(sutun)
        if ham in (None, "", "null"):
            continue
        t = str(o.get("Tarih", ""))
        try:
            if t.count("-") == 2:                       # gunluk: GG-AA-YYYY
                zaman = pd.to_datetime(t, format="%d-%m-%Y")
            else:                                       # aylik: YYYY-A
                yil, ay = t.split("-")
                zaman = pd.Timestamp(int(yil), int(ay), 1)
            degerler.append(float(str(ham).replace(",", ".")))
            tarihler.append(zaman)
        except (ValueError, TypeError):
            continue
    return pd.Series(degerler, index=pd.DatetimeIndex(tarihler, name="tarih"),
                     name=kod, dtype=float).sort_index()


def evds_cek(kod: str, bas: date, bit: date, frekans: int | None = None,
             anahtar: str | None = None, oturum: requests.Session | None = None) -> pd.Series:
    anahtar = anahtar or anahtarlar.al("EVDS_API_KEY")
    if not anahtar:
        raise EvdsHatasi("EVDS_API_KEY tanimli degil (bkz. `mesa kurulum`)")
    yol = (f"series={kod}&startDate={bas:%d-%m-%Y}&endDate={bit:%d-%m-%Y}&type=json"
           + (f"&frequency={frekans}" if frekans else ""))
    r = (oturum or requests).get(TABAN + yol, headers={"key": anahtar}, timeout=60)
    if r.status_code == 403:
        raise EvdsHatasi("EVDS 403: anahtar gecersiz ya da basliga eklenmedi")
    r.raise_for_status()
    if "json" not in r.headers.get("content-type", "") and r.text.lstrip().startswith("<"):
        raise EvdsHatasi("EVDS JSON yerine HTML dondurdu (adres degismis olabilir)")
    return evds_coz(r.json(), kod)


def donustur(seri: pd.Series, donusum: str) -> pd.Series:
    """duzey | yillik_yuzde (12 ay once ile % degisim; aylik endeksler icin)."""
    if donusum == "yillik_yuzde":
        return (seri / seri.shift(12) - 1.0).mul(100.0).dropna()
    return seri


def yayin_tarihleri(seri: pd.Series, gecikme_gun: int) -> pd.Series:
    return pd.Series([(t + timedelta(days=int(gecikme_gun))).date().isoformat() for t in seri.index],
                     index=seri.index)


def makro_guncelle(bas: date | None = None) -> dict[str, int]:
    """Tanimli tum serileri EVDS'den ceker ve `makro` tablosuna yazar. Donus: seri -> satir sayisi."""
    bas = bas or date.fromisoformat(ayarlar()["veri"]["baslangic"]) - timedelta(days=400)
    bit = bugun()
    oturum = requests.Session()
    sonuc = {}
    db.tablolari_olustur()
    for ad, c in _seriler().items():
        ham = evds_cek(c["kod"], bas, bit, c.get("frekans"), oturum=oturum)
        seri = donustur(ham, c.get("donusum", "duzey"))
        yayin = yayin_tarihleri(seri, int(c.get("gecikme_gun", 0)))
        with db.baglanti().begin() as b:
            b.execute(text("INSERT OR REPLACE INTO makro (seri, tarih, deger, yayin_tarihi) "
                           "VALUES (:seri, :tarih, :deger, :yayin)"),
                      [{"seri": ad, "tarih": t.date().isoformat(), "deger": float(v),
                        "yayin": yayin[t]} for t, v in seri.items()])
        sonuc[ad] = len(seri)
    return sonuc


def evds_test() -> tuple[bool, str]:
    """`mesa anahtar-test` icin: her seriden son 60 gunu ister."""
    try:
        mesajlar = []
        for ad, c in _seriler().items():
            s = evds_cek(c["kod"], bugun() - timedelta(days=120), bugun(), c.get("frekans"))
            mesajlar.append(f"{ad}: {len(s)} gozlem" + (f", son {s.iloc[-1]:.2f}" if len(s) else ""))
        return True, "; ".join(mesajlar)
    except (EvdsHatasi, requests.RequestException) as e:
        return False, str(e) or type(e).__name__


def nakit_faizi(gunler: pd.DatetimeIndex) -> pd.Series:
    """Backtest icin yillik politika faizi (ondalik), islem gunlerine ileri doldurulmus.
    Makro veri yoksa 0 (eski davranis)."""
    from mesa import veri

    if len(gunler) == 0:
        return pd.Series(dtype=float)
    faiz = veri.makro_oku("politika_faizi", gunler.max().date())
    if faiz.empty:
        return pd.Series(0.0, index=gunler)
    faiz = faiz[~faiz.index.duplicated(keep="last")]
    return (faiz.reindex(faiz.index.union(gunler)).ffill().reindex(gunler).fillna(0.0) / 100.0)
