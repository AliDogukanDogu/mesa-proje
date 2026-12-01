"""M5 Karar matrisi ve agirlik birim testleri. SORUMLU: A."""

from mesa import agirlik, kayit
from mesa.tipler import Karar, Karne


def _karne(**kw):
    temel = dict(ic=-0.05, q_degeri=0.001, istikrar=0.8, isaret_tutarlilik=0.8)
    temel.update(kw)
    return Karne("z_sapma_20", **temel)


def test_karar_matrisi():
    assert agirlik.karar_ver(_karne(), "negatif") == Karar.AKTIF
    assert agirlik.karar_ver(_karne(q_degeri=0.2)) == Karar.RED
    assert agirlik.karar_ver(_karne(q_degeri=0.03)) == Karar.IZLEME
    assert agirlik.karar_ver(_karne(), "pozitif") == Karar.INCELEME
    assert agirlik.karar_ver(_karne(tekrar_ile="z_sapma_5")) == Karar.RED
    assert agirlik.karar_ver(_karne(istikrar=0.2)) == Karar.IZLEME


def test_test7_basarisizsa_red():
    k = _karne(marjinal_sharpe_farki=-0.1, marjinal_guven_araligi=(-0.3, 0.1))
    assert agirlik.karar_ver(k) == Karar.RED
    k = _karne(marjinal_sharpe_farki=0.2, marjinal_guven_araligi=(0.05, 0.4))
    assert agirlik.karar_ver(k) == Karar.AKTIF


def test_yalniz_bir_rejimde_guclu_kosullu():
    k = _karne(ic=0.01, rejim_ic={"vix>30": 0.06, "vix<20": 0.0})
    assert agirlik.karar_ver(k) == Karar.KOSULLU


def test_agirlik_sinirlari_ve_toplam():
    ids = ["z_sapma_5", "rsi_14", "vix_5g",                                   # grup 1
           "politika_faizi_deg", "reel_faiz", "tufe_deg", "usdtry_20g",        # grup 2
           "takvim_bayram", "takvim_tatil", "tuketici_guven",                  # grup 7
           "haber_skoru"]                                                      # grup 4 (haber)
    karneler = [Karne(d, ic=0.05, istikrar=1.0, karar=Karar.AKTIF) for d in ids]
    karneler.append(Karne("bollinger_konum", ic=0.5, istikrar=1.0, karar=Karar.RED))
    w = agirlik.agirliklari_hesapla(karneler)
    assert abs(sum(w.values()) - 1.0) < 1e-6
    assert "bollinger_konum" not in w
    assert max(w.values()) <= 0.15 + 1e-6
    gruplar = {k["id"]: k["grup"] for k in kayit.degiskenleri_oku()}
    for g in set(gruplar[d] for d in w):
        assert sum(v for d, v in w.items() if gruplar[d] == g) <= 0.35 + 1e-6


def test_yumusatma_onceki_agirliga_yaklastirir():
    karneler = [Karne(d, ic=0.05, istikrar=1.0, karar=Karar.AKTIF)
                for d in ["z_sapma_5", "politika_faizi_deg", "takvim_tatil"]]
    yeni = agirlik.agirliklari_hesapla(karneler)
    onceki = {"z_sapma_5": 0.6, "politika_faizi_deg": 0.2, "takvim_tatil": 0.2}
    yumusak = agirlik.agirliklari_hesapla(karneler, onceki)
    assert abs(sum(yumusak.values()) - 1.0) < 1e-6
    assert yumusak["z_sapma_5"] >= yeni["z_sapma_5"] - 1e-9
