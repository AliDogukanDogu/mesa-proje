"""Degisken envanteri: her degiskenin kaynagi, guncellenme sikligi ve canlilik durumu.

`mesa degisken-raporu` -> DEGISKENLER.md (forma ve sunuma dogrudan eklenebilir).
"""

from __future__ import annotations

from mesa import kayit
from mesa.ayarlar import sektorler, tum_piyasa_serileri

KAYNAK = {
    "fiyat": ("Yahoo Finance gunluk OHLCV", "Kapanis + seans ici 30 dk (15 dk gecikmeli)"),
    "piyasa": ("Yahoo Finance (VIX, DXY, ABD 10Y, emtia, USD/TRY)", "Kapanis + seans ici 30 dk"),
    "makro": ("TCMB EVDS 3", "Gunluk/aylik; aciklandigi gunden itibaren"),
    "haber": ("Google News, Turk RSS, NewsData, GNews, Currents, Marketaux, GDELT + ucretsiz LLM",
              "Gunluk + seans ici 30 dk (anahtarsiz kaynaklar)"),
    "temel": ("Is Yatirim MaliTablo (KAP finansal tablolari)",
              "Ceyreklik; KAP suresi dolunca (Mart/Eylul +50, Haziran +70, Aralik +75 gun)"),
    "takvim": ("Resmi tatil takvimi (holidays paketi)", "Takvime gore, onceden bilinir"),
    "yok": ("Sabit tohumlu rastgele sayi (kontrol)", "-"),
}


def _sektor_kaynagi(k: dict) -> tuple[str, str]:
    seri = str((k.get("surucu") or {}).get("seri", ""))
    if seri.startswith("makro:"):
        return KAYNAK["makro"][0] + f" ({seri[6:]})", KAYNAK["makro"][1]
    if seri.startswith("temel:"):
        return KAYNAK["temel"][0] + f" ({seri[6:]})", KAYNAK["temel"][1]
    if seri == "endeks":
        return "Yahoo Finance: hissenin BIST sektor endeksi", KAYNAK["fiyat"][1]
    if seri == "crack":
        return "Yahoo Finance: RB=F, HO=F, BZ=F (3-2-1 crack spread)", KAYNAK["piyasa"][1]
    return f"Yahoo Finance: {tum_piyasa_serileri().get(seri, seri)}", KAYNAK["piyasa"][1]


def satirlar() -> list[dict]:
    kategori_adlari = {a: k.get("ad", a) for a, k in (sektorler().get("kategoriler") or {}).items()}
    sonuc = []
    for k in kayit.degiskenleri_oku():
        if k["kaynak"] == "sektor":
            kaynak, siklik = _sektor_kaynagi(k)
            kapsam = "Tum hisseler" if k.get("kategori") == "hepsi" else kategori_adlari.get(
                k.get("kategori"), k.get("kategori"))
        else:
            kaynak, siklik = KAYNAK.get(k["kaynak"], (k["kaynak"], "-"))
            kapsam = "Tum hisseler"
        canli = "takvim (onceden bilinir)" if k["kaynak"] == "takvim" else "evet" if k["kaynak"] in ("fiyat", "piyasa", "haber") or (
            k["kaynak"] == "sektor" and not str((k.get("surucu") or {}).get("seri", "")).startswith(
                ("makro:", "temel:"))) else "hayir (yavas degisen veri)"
        sonuc.append({"id": k["id"], "grup": k["grup"], "kapsam": kapsam, "hesap": k["hesap"],
                      "kaynak": kaynak, "guncelleme": siklik, "seans_ici": canli,
                      "beklenen_yon": k["beklenen_yon"], "olcum": k.get("olcum", "-")})
    return sonuc


def markdown() -> str:
    s = satirlar()
    bas = ("# MESA degisken envanteri\n\n"
           "Otomatik uretilir (`mesa degisken-raporu`). Butun kaynaklar ucretsizdir. BIST fiyatlari "
           "ucretsiz kaynaklarda en az 15 dk gecikmelidir; gercek zamanli BIST verisi lisanslidir.\n\n"
           f"Toplam {len(s)} aday degisken. Bir degiskenin sinyale girmesi icin 7 testi gecmesi "
           "gerekir; burada listelenmesi kullanildigi anlamina gelmez (bkz. Karneler sayfasi).\n\n"
           "| Degisken | Grup | Kapsam | Hesap | Kaynak | Guncelleme | Seans ici | Beklenen yon | "
           "Olcum |\n|---|---|---|---|---|---|---|---|---|\n")
    return bas + "".join(
        f"| `{r['id']}` | {r['grup']} | {r['kapsam']} | {r['hesap']} | {r['kaynak']} | "
        f"{r['guncelleme']} | {r['seans_ici']} | {r['beklenen_yon']} | {r['olcum']} |\n" for r in s)
