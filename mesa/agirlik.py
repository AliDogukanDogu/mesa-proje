"""M5 - Karar matrisi (A) ve agirliklar (C)."""

from mesa import kayit
from mesa.ayarlar import ayarlar
from mesa.tipler import Karar, Karne

AKTIF_KARARLAR = (Karar.AKTIF, Karar.KOSULLU)


def _isaret(x: float) -> int:
    return 1 if x > 0 else (-1 if x < 0 else 0)


def test7_yapildi_mi(karne: Karne) -> bool:
    """Test 7 calistirilmamis karnede marjinal alanlar varsayilan (0) kalir."""
    return not (karne.marjinal_sharpe_farki == 0.0
                and tuple(karne.marjinal_guven_araligi) == (0.0, 0.0))


def guclu_rejimler(karne: Karne) -> list[str]:
    """IC'nin esigi astigi ve genel IC ile ayni isarette oldugu rejimler."""
    esik = float(ayarlar()["degerlendirme"]["ic_esik"])
    return [r for r, v in karne.rejim_ic.items()
            if v == v and abs(v) >= esik and _isaret(v) == _isaret(karne.ic)]


def karar_ver(karne: Karne, beklenen_yon: str | None = None) -> Karar:
    """Karar matrisi.

    AKTIF: 7 test gecti | KOSULLU: yalniz belirli rejim(ler)de | IZLEME: anlamli ama istikrarsiz
    veya 0,01 <= q < 0,05 | RED: q >= 0,05, tekrar eden ya da marjinal katki <= 0 |
    INCELEME: beklenen yonle ters (insan karari gerekir).
    Test 7 henuz calismadiysa (on karar) yalniz Test 1-6'ya gore karar verilir.
    """
    c = ayarlar()["degerlendirme"]
    if karne.tekrar_ile:
        return Karar.RED
    if karne.q_degeri >= float(c["q_izleme"]):
        return Karar.RED
    if beklenen_yon in ("negatif", "pozitif") and karne.ic != 0:
        beklenen = -1 if beklenen_yon == "negatif" else 1
        if _isaret(karne.ic) != beklenen:
            return Karar.INCELEME
    if test7_yapildi_mi(karne) and (karne.marjinal_sharpe_farki <= 0
                                    or karne.marjinal_guven_araligi[0] <= 0):
        return Karar.RED
    if karne.q_degeri >= float(c["q_esik"]):
        return Karar.IZLEME
    guclu = abs(karne.ic) >= float(c["ic_esik"])
    istikrarli = (karne.istikrar >= float(c["istikrar_oran"])
                  and karne.isaret_tutarlilik >= float(c["isaret_tutarlilik"]))
    if guclu and istikrarli:
        return Karar.AKTIF
    if guclu_rejimler(karne):
        return Karar.KOSULLU
    return Karar.IZLEME


def _sinirli_dagit(ham: dict[str, float], ust: dict[str, float]) -> dict[str, float]:
    """Toplami 1 olan, her ogesi ust sinirini asmayan oransal dagitim (su doldurma)."""
    sabit: dict[str, float] = {}
    serbest = dict(ham)
    while serbest:
        kalan = 1.0 - sum(sabit.values())
        toplam = sum(serbest.values())
        if toplam <= 0 or kalan <= 0:
            for k in serbest:
                sabit[k] = 0.0
            break
        aday = {k: v / toplam * kalan for k, v in serbest.items()}
        asan = {k for k, v in aday.items() if v > ust[k] + 1e-12}
        if not asan:
            sabit.update(aday)
            break
        for k in asan:
            sabit[k] = ust[k]
            serbest.pop(k)
    return sabit


def agirliklari_hesapla(karneler: list[Karne], onceki: dict[str, float] | None = None) -> dict[str, float]:
    """AKTIF/KOSULLU degiskenlere |IC| x istikrar ile agirlik.

    Sinirlar: tek degisken <= %15, tek grup <= %35 (haber grubu <= %30).
    Yumusatma: 0,7 x yeni + 0,3 x onceki (yalniz hala aktif olanlar icin). Toplam = 1.
    Aktif degisken sayisi sinirlari imkansiz kiliyorsa (ornegin 3 degisken x %15 < %100)
    sinir 1/n'ye gevsetilir.

    Not (entegrasyon, A): C'nin bu fonksiyonu PR'larda gelmedigi icin karar matrisiyle birlikte
    yazildi; C kendi surumunu getirirse degistirilebilir.
    """
    c = ayarlar()["agirlik"]
    kayitlar = {k["id"]: k for k in kayit.degiskenleri_oku()}
    ham = {k.degisken_id: max(0.0, abs(k.ic) * k.istikrar) for k in karneler
           if k.karar in AKTIF_KARARLAR}
    ham = {k: v for k, v in ham.items() if v > 0}
    if not ham:
        return {}

    def grup(ad: str) -> int:
        return int(kayitlar.get(ad, {}).get("grup", -1))

    haber_gruplari = {grup(ad) for ad in kayitlar if "haber" in ad}

    def hesapla(girdi: dict[str, float]) -> dict[str, float]:
        tek = max(float(c["tek_degisken_max"]), 1.0 / len(girdi))
        gruplar = sorted({grup(a) for a in girdi})
        grup_ust = {g: (float(c["haber_max"]) if g in haber_gruplari else float(c["tek_grup_max"]))
                    for g in gruplar}
        uye_say = {g: sum(1 for a in girdi if grup(a) == g) for g in gruplar}
        if sum(min(u, uye_say[g] * tek) for g, u in grup_ust.items()) < 1.0:
            # Sinirlar birlikte %100'e ulasamiyorsa grup siniri gevsetilir.
            grup_ust = {g: max(u, uye_say[g] * tek) for g, u in grup_ust.items()}
        ust = {a: tek for a in girdi}
        w = _sinirli_dagit(girdi, ust)
        for _ in range(50):
            ihlal = False
            for g in gruplar:
                uyeler = [a for a in w if grup(a) == g]
                gt = sum(w[a] for a in uyeler)
                if gt > grup_ust[g] + 1e-9:
                    olcek = grup_ust[g] / gt
                    for a in uyeler:
                        ust[a] = w[a] * olcek
                    ihlal = True
            if not ihlal:
                break
            w = _sinirli_dagit(girdi, ust)
        toplam = sum(w.values())
        return {a: v / toplam for a, v in w.items()} if toplam > 0 else w

    yeni = hesapla(ham)
    if onceki:
        oran = float(c["yumusatma_yeni"])
        karisik = {a: oran * yeni[a] + (1 - oran) * float(onceki.get(a, yeni[a])) for a in yeni}
        yeni = hesapla(karisik)
    return {a: round(v, 6) for a, v in yeni.items()}
