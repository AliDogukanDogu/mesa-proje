"""Komut satiri. SORUMLU: B (Plan gorev B-7).

Komutlar hazir; her biri servis/veri fonksiyonlarini cagirir.
Cagirdigi fonksiyon henuz yazilmadiysa anlasilir bir mesaj verir.
"""

from datetime import date

import typer

from mesa import YASAL_UYARI

app = typer.Typer(help="MESA komutlari. " + YASAL_UYARI)


def _calistir(is_adi: str, fonk, *args) -> None:
    try:
        fonk(*args)
        typer.echo(f"✓ {is_adi} tamamlandi")
    except NotImplementedError as e:
        typer.echo(f"… {is_adi}: henuz yazilmadi ({e})")
        raise typer.Exit(code=1)


@app.command("veri-indir")
def veri_indir(baslangic: str = "2014-01-02") -> None:
    """Gecmis veriyi indirir ve kalite raporu yazar."""
    from mesa import db, veri

    _calistir("tablolar", db.tablolari_olustur)
    _calistir("veri indirme", veri.hepsini_guncelle, date.fromisoformat(baslangic))


@app.command()
def degerlendir() -> None:
    """Ozellikler, 7 test, karneler ve agirliklar."""
    from mesa import servis

    _calistir("degerlendirme", servis.degerlendirmeyi_calistir)


@app.command()
def backtest(holdout: bool = False) -> None:
    """Walk-forward raporu (veya --holdout ile tek seferlik hold-out)."""
    from mesa import servis

    _calistir("backtest", servis.backtesti_calistir, holdout)


@app.command()
def gunluk() -> None:
    """Yeni gunu indirir, sinyalleri uretir, sinyal gunlugune yazar."""
    from mesa import servis

    _calistir("gunluk calisma", servis.gunluk_calistir)


@app.command()
def kurulum(sadece_eksik: bool = typer.Option(True, help="Yalniz tanimli olmayan anahtarlari sor")) -> None:
    """Gerekli API anahtarlarini tek tek sorar ve .env dosyasina yazar (deger ekrana yazilmaz)."""
    from mesa import anahtarlar

    typer.echo("MESA kurulum sihirbazi. Butun servisler UCRETSIZDIR ve kredi karti istemez.\n"
               "Bos birakip Enter'a basarsaniz o anahtar atlanir. Hicbiri zorunlu degil: anahtarsiz\n"
               "da Google News, RSS, GDELT, yerel FinTurkBERT modeli ve sozluk calisir.\n"
               "Oneri: en az EVDS + Gemini + Groq + NewsData.\n")
    yeni: dict[str, str] = {}
    for a in anahtarlar.ANAHTARLAR:
        tanimli = anahtarlar.al(a.ad) is not None
        if tanimli and sadece_eksik:
            typer.echo(f"✓ {a.baslik:14s} tanimli ({a.ad})")
            continue
        typer.echo(f"\n● {a.baslik} — {a.amac}\n  Ucret: {a.ucret}\n  Nereden: {a.nereden}")
        deger = typer.prompt(f"  {a.ad}", default="", hide_input=True, show_default=False)
        if deger.strip():
            yeni[a.ad] = deger.strip()
    if yeni:
        yol = anahtarlar.env_yaz(yeni)
        typer.echo(f"\n{len(yeni)} anahtar {yol} dosyasina yazildi (.gitignore'da; depoya gitmez).")
    typer.echo("\nGitHub Actions icin ayni adlarla depo ayarlarina ekleyin:\n"
               "  Settings > Secrets and variables > Actions > New repository secret\n"
               "  ya da: gh secret set EVDS_API_KEY  (her anahtar icin)\n"
               "Dogrulamak icin: mesa anahtar-test")


@app.command("anahtar-test")
def anahtar_test() -> None:
    """Her ucretsiz servisi kucuk bir istekle dener (anahtar degeri yazilmaz)."""
    from mesa import anahtarlar, haber, llm, makro

    def yaz(ok: bool | None, ad: str, mesaj: str) -> None:
        isaret = "–" if ok is None else ("✓" if ok else "✗")
        typer.echo(f"{isaret}  {ad:22s} {mesaj}")

    typer.echo("Makro")
    if anahtarlar.al("EVDS_API_KEY"):
        yaz(*_ac(makro.evds_test(), "TCMB EVDS"))
    else:
        yaz(None, "TCMB EVDS", "anahtar tanimli degil")
    typer.echo("Haber analizi (siradaki sirayla)")
    for ad in llm.ayar()["llm_sirasi"]:
        c = llm.ayar()["saglayicilar"].get(ad, {})
        gerekli = [c[k] for k in ("anahtar", "ek_anahtar") if k in c]
        eksik = [g for g in gerekli if not anahtarlar.al(g)]
        if eksik and not c.get("anahtarsiz"):
            yaz(None, ad, f"{', '.join(eksik)} tanimli degil")
            continue
        yaz(*_ac(llm.saglayici_test(ad), ad))
    typer.echo("Haber kaynaklari (anahtarli, ucretsiz plan)")
    for kaynak in haber.API_KAYNAKLARI:
        anahtar_adi = llm.ayar()["kaynaklar"][kaynak]["anahtar"]
        if not anahtarlar.al(anahtar_adi):
            yaz(None, kaynak, f"{anahtar_adi} tanimli degil")
        else:
            yaz(*_ac(haber.kaynak_test(kaynak), kaynak))


def _ac(sonuc: tuple[bool, str], ad: str) -> tuple[bool, str, str]:
    return sonuc[0], ad, sonuc[1]


@app.command("haber-guncelle")
def haber_guncelle() -> None:
    """Ucretsiz kaynaklardan (Google News, RSS, GDELT, NewsData, GNews ...) haber ceker, analiz eder."""
    from mesa import haber

    ozet = haber.haberleri_guncelle()
    typer.echo(f"✓ haber: {ozet['toplanan']} baslik {ozet.get('kaynak_basina', {})}, "
               f"{ozet['yeni_analiz']} yeni analiz, saglayicilar {ozet['saglayici_paket']}, "
               f"GDELT {ozet['gdelt_ton_gun']} gun")
    for ad, neden in ozet["atlanan_saglayici"].items():
        typer.echo(f"  atlandi: {ad} ({neden})")
    if ozet["kaynak_hatalari"]:
        typer.echo(f"  kaynak hatalari: {len(ozet['kaynak_hatalari'])}")


@app.command("haber-gecmis")
def haber_gecmis(baslangic: str = "2017-06-01") -> None:
    """GDELT haber tonunu geriye dogru doldurur (tek seferlik, uzun surer: ~1 saat)."""
    from mesa import haber

    sonuc = haber.gdelt_gecmis_doldur(date.fromisoformat(baslangic))
    typer.echo("✓ GDELT gecmis: " + ", ".join(f"{k} {v} gun" for k, v in sonuc.items()))


@app.command("degisken-raporu")
def degisken_raporu(cikti: str = "DEGISKENLER.md") -> None:
    """Butun degiskenlerin kaynak/siklik/canlilik envanterini Markdown olarak yazar."""
    from pathlib import Path

    from mesa import degisken_raporu as dr

    Path(cikti).write_text(dr.markdown(), encoding="utf-8")
    typer.echo(f"✓ {cikti} yazildi ({len(dr.satirlar())} degisken)")


@app.command()
def canli(haber: bool = True) -> None:
    """Seans ici on sinyal: 15 dk gecikmeli fiyatlarla (kesinlesmemis; kapanista degisebilir)."""
    from mesa import canli as canli_mod

    ozet = canli_mod.canli_calistir(haber_yenile=haber)
    typer.echo(f"✓ canli: {ozet['zaman']} · {ozet['guncel_hisse']} hisse guncel · "
               f"seans {'acik' if ozet['seans_acik'] else 'kapali'} · {ozet['kaynak']}")
    if ozet["eksik_hisse"]:
        typer.echo(f"  gun ici fiyati gelmeyen: {', '.join(ozet['eksik_hisse'])}")


@app.command("bist100")
def bist100_komutu(dilim: str = typer.Option("", help="sabah | ogle | aksam (bos: saate gore)"),
                   agir: bool = typer.Option(False, help="Bilanco, ortaklik ve KAP'i da simdi indir")) -> None:
    """BIST 100 sayfasini gunceller (gunde uc kez; pilot hattan bagimsiz)."""
    from mesa import bist100

    m = bist100.calistir(dilim or None, True if agir else None)
    typer.echo(f"✓ BIST 100 ({m['dilim']}): {m['puanlanan']}/{m['hisse']} hisse puanlandi, son gun {m['son_gun']}")
    for u in m["uyarilar"]:
        typer.echo(f"  uyari: {u}")


@app.command("temel-guncelle")
def temel_guncelle() -> None:
    """Is Yatirim MaliTablo'dan bilanco/gelir tablosu kalemlerini indirir (eksik donemler)."""
    from mesa import temel

    sonuc = temel.temel_guncelle()
    toplam = sum(sonuc["donem"].values())
    typer.echo(f"✓ temel: {toplam} hisse-donem yazildi")
    for kod, hata in sonuc["hatalar"].items():
        typer.echo(f"  {kod}: {hata}")


@app.command("makro-guncelle")
def makro_guncelle() -> None:
    """TCMB EVDS'den politika faizi, TUFE ve tuketici guvenini indirir."""
    from mesa import makro

    try:
        sonuc = makro.makro_guncelle()
    except makro.EvdsHatasi as e:
        typer.echo(f"… makro: {e}")
        raise typer.Exit(code=1)
    typer.echo("✓ makro: " + ", ".join(f"{k} {v} satir" for k, v in sonuc.items()))


@app.command("haber-analiz")
def haber_analiz(baslik: str, kod: str = "THYAO") -> None:
    """Tek bir basligi zincirle siniflandirir (hangi saglayicinin cevap verdigini gosterir)."""
    from mesa import llm

    z = llm.Zincir()
    s = z.siniflandir([{"kod": kod, "ad": kod, "baslik": baslik}])[0]
    typer.echo(f"yon={s.yon:+.2f} siddet={s.siddet} olay={s.olay} ilgili={s.ilgili} "
               f"-> cevaplayan: {s.saglayici}")
    for ad, neden in z.gunluk.hata.items():
        typer.echo(f"  atlandi: {ad} ({neden})")


# ---------------------------------------------------------------- evrim (kendini gelistirme)

@app.command("evrim-hazirla")
def evrim_hazirla(indir: bool = True) -> None:
    """Haftalik adaylari uretir (mutasyon, yapay zeka formulu, evren, caprazlama, temizlik)."""
    from mesa.evrim import dongu

    adaylar = dongu.adaylari_uret(indir=indir)
    for a in adaylar:
        typer.echo(f"  {a['id']} [{a['kaynak']}] {a.get('aciklama', '')[:110]}")
    typer.echo(f"✓ {len(adaylar)} aday hazir")


@app.command("evrim-matris")
def evrim_matris() -> None:
    """GitHub Actions matrisi icin degerlendirilecek id listesi (JSON)."""
    import json

    from mesa.evrim import dongu

    typer.echo(json.dumps(dongu.matris()))


@app.command("evrim-degerlendir")
def evrim_degerlendir(id: str, rastgele: int = 200) -> None:
    """Tek bir genomu hold-out oncesi gecmiste degerlendirir."""
    from mesa.evrim import dongu

    s = dongu.degerlendir_ve_yaz(id, rastgele_n=rastgele)
    m = s["metrikler"]
    typer.echo(f"✓ {id}: Sharpe {m['sharpe']} KF {m['kar_faktoru']} isabet {m['isabet']} "
               f"islem {m['islem_sayisi']} yuzdelik {m['rastgele_yuzdelik']} aktif {m['aktif_degisken']}")


@app.command("evrim-sec")
def evrim_sec() -> None:
    """Sonuclari karsilastirir; daha iyi ve karli aday varsa hemen sampiyon yapar."""
    from mesa.evrim import dongu

    ozet = dongu.sec_ve_uygula()
    typer.echo(f"✓ secilen: {ozet.get('secilen') or 'yok (sampiyon korundu)'}")
    for t in ozet.get("adaylar", []):
        typer.echo(f"  {t['id']} {t['karar']:9s} bilesik={t.get('bilesik')} {t.get('neden', '')}")


@app.command("evrim-gunluk")
def evrim_gunluk() -> None:
    """Golge sinyalleri, ileri tarihli yaris kontrolu (gerekirse geri alma) ve Evrim sayfasi."""
    from mesa.evrim import dongu, golge

    yeni = golge.golge_sinyalleri()
    yaris = golge.yaris_kontrol()
    dongu.yayinla()
    typer.echo(f"✓ evrim: {len(yeni)} golge sinyal satiri; yaris: "
               f"{(yaris or {}).get('durum', 'yok')}")


@app.command("evrim-kod-onerisi")
def evrim_kod_onerisi() -> None:
    """Yapay zekadan Python degisken onerisi alir (yalniz dosya yazar; PR is akisinda acilir)."""
    import json

    from mesa.evrim import kod_onerisi

    typer.echo(json.dumps(kod_onerisi.oneri_uret() or {"durum": "oneri yok"}, ensure_ascii=False))


if __name__ == "__main__":
    app()


@app.command("yedek-kaynak-test")
def yedek_kaynak_test(kod: str = "THYAO", gun: int = 14) -> None:
    """B plani fiyat kaynagini (Is Yatirim) dener; Yahoo'ya dokunmaz."""
    from datetime import timedelta

    from mesa import veri
    from mesa.ayarlar import bugun

    df = veri.yedek_fiyat_indir(kod, bugun() - timedelta(days=gun))
    print(f"yedek kaynak {kod}: {len(df)} gun")
    if not df.empty:
        print(df.tail(3).to_string())
    if df.empty:
        raise typer.Exit(1)
