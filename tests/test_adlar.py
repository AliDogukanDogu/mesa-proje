"""Her degiskenin arayuzde okunur bir adi olmali."""
import yaml

from mesa.adlar import OKUNUR_AD, okunur_ad


def test_her_degiskenin_okunur_adi_var():
    with open("config/degiskenler.yaml", encoding="utf-8") as f:
        kimlikler = [d["id"] for d in yaml.safe_load(f)["degiskenler"]]
    eksik = [k for k in kimlikler if k not in OKUNUR_AD]
    assert not eksik, f"okunur adi olmayan degiskenler: {eksik}"


def test_bilinmeyen_kimlik_aynen_doner():
    assert okunur_ad("yeni_degisken") == "yeni_degisken"
