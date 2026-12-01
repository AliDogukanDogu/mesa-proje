"""M4 Degerlendirme motoru birim testleri (Test 1-7, karne). SORUMLU: A (entegrasyon)."""

import numpy as np
import pandas as pd

from mesa import degerlendirme
from mesa.tipler import Karar


def _seriler(guc=0.3, n_gun=600, tohum=0):
    rng = np.random.default_rng(tohum)
    idx = pd.MultiIndex.from_product(
        [pd.bdate_range("2020-01-02", periods=n_gun), ["A", "B", "C", "D", "E"]],
        names=["tarih", "kod"])
    x = pd.Series(rng.normal(size=len(idx)), index=idx)
    y = guc * x + pd.Series(rng.normal(size=len(idx)), index=idx)
    return x, y


def test1_bilinen_iliski_pozitif_ic():
    x, y = _seriler()
    assert degerlendirme.test1_ic(x, y) > 0.2
    assert degerlendirme.test1_ic(-x, y) < -0.2


def test2_anlamli_degisken_kucuk_q():
    x, y = _seriler()
    gurultu = pd.Series(np.random.default_rng(7).normal(size=len(x)), index=x.index)
    q = degerlendirme.test2_anlamlilik(pd.DataFrame({"sinyal": x, "gurultu": gurultu}), y, n=200)
    assert q["sinyal"] <= 0.02
    assert q["gurultu"] > q["sinyal"]


def test3_istikrarli_iliski():
    x, y = _seriler()
    oran, tutarlilik = degerlendirme.test3_istikrar(x, y)
    assert oran > 0.5
    assert tutarlilik >= 0.65


def test6_tekrar_eden_zayif_degisken_isaretlenir():
    x, _ = _seriler()
    rng = np.random.default_rng(3)
    z = pd.DataFrame({"a": x, "b": x * 1.01 + rng.normal(0, 0.01, len(x)),
                      "c": rng.normal(size=len(x))}, index=x.index)
    sonuc = degerlendirme.test6_tekrar(z, ["a", "b", "c"])
    assert sonuc == {"a": None, "b": "a", "c": None}


def test_bh_q_degerleri_sirali_ve_sinirli():
    q = degerlendirme._bh({"a": 0.001, "b": 0.02, "c": 0.5})
    assert q["a"] <= q["b"] <= q["c"] <= 1.0


def test_karneler_ve_rastgele_kontrol_agirlik_almaz(sentetik_piyasa):
    fiyatlar, piyasa = sentetik_piyasa(1100)
    b = degerlendirme.baglam_olustur(fiyatlar, piyasa, makro={})
    karneler = degerlendirme.karneleri_uret(b)
    assert len(karneler) == 24
    rastgele = next(k for k in karneler if k.degisken_id == "rastgele_kontrol")
    assert rastgele.karar not in (Karar.AKTIF, Karar.KOSULLU)
    assert rastgele.agirlik == 0.0
    assert sum(k.agirlik for k in karneler) <= 1.0 + 1e-6
    assert all(set(k.testler) == {f"Test {i}" for i in range(1, 8)} for k in karneler)
