"""Bir genomu hold-out ONCESI gecmiste degerlendirir: 7 test + walk-forward + rastgele kiyas."""

from __future__ import annotations

import math
from datetime import date

import numpy as np

from mesa.ayarlar import ayarlar, derin_birlestir, ust_katman_ile


def _sharpe(r: np.ndarray) -> float:
    r = r[np.isfinite(r)]
    if len(r) < 20 or r.std(ddof=1) <= 1e-12:
        return 0.0
    return float(r.mean() / r.std(ddof=1) * math.sqrt(252))


def _saglamlik(genom: dict, wf: dict, b) -> dict:
    """Secim yanliligina karsi: ayni sinyaller daha yuksek islem maliyetiyle (duyarlilik ust
    siniri) yeniden simule edilir ve donemin iki yarisinda ayri ayri getiri olculur."""
    from mesa import backtest

    egri = wf["egri"]
    sonuc = {"yari1_getiri": 0.0, "yari2_getiri": 0.0, "yuksek_maliyet_getiri": 0.0,
             "yuksek_maliyet_kf": 0.0}
    if len(egri) < 4:
        return sonuc
    orta = len(egri) // 2
    sonuc["yari1_getiri"] = round(float(egri.iloc[orta] / egri.iloc[0] - 1.0), 6)
    sonuc["yari2_getiri"] = round(float(egri.iloc[-1] / egri.iloc[orta] - 1.0), 6)
    ust = max(ayarlar()["backtest"].get("maliyet_duyarlilik") or [ayarlar()["backtest"]["maliyet"]])
    zor = derin_birlestir(genom, {"ayarlar": {"backtest": {"maliyet": float(ust)}}})
    with ust_katman_ile(zor):
        islemler = backtest.islemleri_simule_et(wf["sinyaller"], b.fiyatlar)
        e2 = backtest.ozsermaye_egrisi(islemler, gunler=egri.index)
        m2 = backtest.metrikleri_hesapla(e2, islemler)
    if len(e2):
        sonuc["yuksek_maliyet_getiri"] = round(float(e2.iloc[-1] / e2.iloc[0] - 1.0), 6)
    sonuc["yuksek_maliyet_kf"] = round(float(m2.kar_faktoru or 0.0), 4)
    return sonuc


def genom_degerlendir(genom: dict, rastgele_n: int = 200) -> dict:
    from mesa import backtest, degerlendirme

    with ust_katman_ile(genom):
        kesim = date.fromisoformat(ayarlar()["veri"]["holdout_baslangic"])
        b = degerlendirme.baglam_olustur(kesim=kesim)
        karneler = degerlendirme.karneleri_uret(b)
        wf = backtest.walk_forward(b)
        egri = wf["egri"]
        m = wf["metrik"]
        rastgele = backtest.rastgele_sonuclar(wf["sinyaller"], b.fiyatlar, n=rastgele_n,
                                              gunler=egri.index) if len(wf["sinyaller"]) else []
        r = egri.pct_change().dropna().to_numpy(float)
        yari = len(r) // 2
        rs = [s for s, _ in rastgele]
        sag = _saglamlik(genom, wf, b)
        metrikler = {
            "sharpe": m.sharpe, "kar_faktoru": m.kar_faktoru, "isabet": m.isabet_orani,
            "max_dusus": m.max_dusus, "islem_sayisi": m.islem_sayisi,
            "toplam_getiri": round(float(egri.iloc[-1] / egri.iloc[0] - 1.0), 6) if len(egri) else 0.0,
            "rastgele_yuzdelik": round(float(np.mean(np.array(rs) <= m.sharpe)), 4) if rs else 0.0,
            "istikrar": round(min(_sharpe(r[:yari]), _sharpe(r[yari:])), 4) if yari else 0.0,
            **sag,
            "aktif_degisken": sum(1 for k in karneler if k.agirlik > 0),
            "hisse_sayisi": len(b.fiyatlar),
            "degisken_sayisi": len(karneler),
        }
        w, isaret, kaynak = backtest.canli_agirliklar(b, karneler, kesim)
        metrikler["agirlik_kaynagi"] = kaynak
        metrikler["aktif_degisken"] = len(w)
        return {
            "id": genom["id"],
            "metrikler": metrikler,
            "agirliklar": w,
            "isaretler": isaret,
            "karne_ozet": [{"id": k.degisken_id, "karar": k.karar.value, "ic": round(k.ic, 4),
                            "q": round(k.q_degeri, 4)} for k in karneler],
        }
