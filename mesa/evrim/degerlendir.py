"""Bir genomu hold-out ONCESI gecmiste degerlendirir: 7 test + walk-forward + rastgele kiyas."""

from __future__ import annotations

import math
from datetime import date

import numpy as np

from mesa.ayarlar import ayarlar, ust_katman_ile


def _sharpe(r: np.ndarray) -> float:
    r = r[np.isfinite(r)]
    if len(r) < 20 or r.std(ddof=1) <= 1e-12:
        return 0.0
    return float(r.mean() / r.std(ddof=1) * math.sqrt(252))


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
        metrikler = {
            "sharpe": m.sharpe, "kar_faktoru": m.kar_faktoru, "isabet": m.isabet_orani,
            "max_dusus": m.max_dusus, "islem_sayisi": m.islem_sayisi,
            "toplam_getiri": round(float(egri.iloc[-1] / egri.iloc[0] - 1.0), 6) if len(egri) else 0.0,
            "rastgele_yuzdelik": round(float(np.mean(np.array(rs) <= m.sharpe)), 4) if rs else 0.0,
            "istikrar": round(min(_sharpe(r[:yari]), _sharpe(r[yari:])), 4) if yari else 0.0,
            "aktif_degisken": sum(1 for k in karneler if k.agirlik > 0),
            "hisse_sayisi": len(b.fiyatlar),
            "degisken_sayisi": len(karneler),
        }
        return {
            "id": genom["id"],
            "metrikler": metrikler,
            "agirliklar": {k.degisken_id: k.agirlik for k in karneler if k.agirlik > 0},
            "isaretler": {k.degisken_id: (1 if k.ic > 0 else -1) for k in karneler if k.agirlik > 0},
            "karne_ozet": [{"id": k.degisken_id, "karar": k.karar.value, "ic": round(k.ic, 4),
                            "q": round(k.q_degeri, 4)} for k in karneler],
        }
