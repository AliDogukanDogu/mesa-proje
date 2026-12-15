"""M2 - SQLite veritabani. SORUMLU: B (Plan gorev B-1, B-2).

Tablolar SRS bolum 5.4'te: hisse, fiyat, makro, degisken, ozellik, karne,
sinyal, backtest_calisma, islem, kalite.

Not (entegrasyon, A): B'nin ilk surumu mesa_rolB_Kerem/db.py'de duruyor. Paketin geri kalaninin
kullanabilmesi icin tablolar burada SRS 5.4'e gore SQLAlchemy Core ile tanimlandi.
"""

import os
from pathlib import Path

from sqlalchemy import (
    Column,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
)
from sqlalchemy.engine import Engine

META = MetaData()

hisse = Table(
    "hisse", META,
    Column("kod", String, primary_key=True),
    Column("ad", String),
    Column("sektor", String),
)

# tarih alanlari ISO metin olarak tutulur: "YYYY-MM-DD"
fiyat = Table(
    "fiyat", META,
    Column("kod", String, primary_key=True),   # hisse kodu ya da piyasa serisi adi (XU100, VIX ...)
    Column("tarih", String, primary_key=True),
    Column("acilis", Float),
    Column("yuksek", Float),
    Column("dusuk", Float),
    Column("kapanis", Float),
    Column("hacim", Float),
)

makro = Table(
    "makro", META,
    Column("seri", String, primary_key=True),
    Column("tarih", String, primary_key=True),
    Column("deger", Float),
    Column("yayin_tarihi", String),
)

degisken = Table(
    "degisken", META,
    Column("id", String, primary_key=True),
    Column("grup", Integer),
    Column("kaynak", String),
    Column("donusum", String),
    Column("beklenen_yon", String),
    Column("dalga", Integer),
    Column("durum", String),
)

ozellik = Table(
    "ozellik", META,
    Column("kod", String, primary_key=True),
    Column("tarih", String, primary_key=True),
    Column("degisken_id", String, primary_key=True),
    Column("z", Float),
    Column("yuzdelik", Float),
)

karne = Table(
    "karne", META,
    Column("degisken_id", String, primary_key=True),
    Column("calisma_tarihi", String, primary_key=True),
    Column("ic", Float),
    Column("q_degeri", Float),
    Column("istikrar", Float),
    Column("isaret_tutarlilik", Float),
    Column("en_iyi_ufuk", Integer),
    Column("tekrar_ile", String),
    Column("marjinal_sharpe_farki", Float),
    Column("karar", String),
    Column("agirlik", Float),
)

sinyal = Table(
    "sinyal", META,
    Column("kod", String, primary_key=True),
    Column("tarih", String, primary_key=True),
    Column("S", Float),
    Column("S_ayarli", Float),
    Column("sonuc", String),
    Column("katki_1", String),
    Column("katki_2", String),
    Column("katki_3", String),
)

backtest_calisma = Table(
    "backtest_calisma", META,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("tarih", String),
    Column("tur", String),            # walk-forward | hold-out
    Column("parametreler", Text),     # JSON
    Column("metrikler", Text),        # JSON
)

islem = Table(
    "islem", META,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("calisma_id", Integer, ForeignKey("backtest_calisma.id")),
    Column("kod", String),
    Column("giris_tarihi", String),
    Column("giris_fiyati", Float),
    Column("cikis_tarihi", String),
    Column("cikis_fiyati", Float),
    Column("getiri", Float),
    Column("cikis_nedeni", String),
)

kalite = Table(
    "kalite", META,
    Column("seri", String, primary_key=True),
    Column("tarih", String, primary_key=True),
    Column("sorun_turu", String, primary_key=True),
)


# Haber basliklari ve analiz sonucu (Dalga 3). id = kaynak+baslik ozeti (tekrar engeli).
haber = Table(
    "haber", META,
    Column("id", String, primary_key=True),
    Column("kod", String, index=True),
    Column("yayin_zamani", String),    # ISO, Istanbul saati
    Column("etki_tarihi", String),     # degiskene yazildigi islem gunu (kapanis sonrasi -> ertesi gun)
    Column("baslik", Text),
    Column("kaynak", String),
    Column("url", Text),
    Column("yon", Float),              # -1..+1
    Column("siddet", Integer),         # 1..5
    Column("olay", String),
    Column("ilgili", Integer),
    Column("saglayici", String),       # gemini | groq | cloudflare | ... | finturkbert | sozluk
    Column("analiz_zamani", String),
)

# GDELT gunluk ortalama ton ve haber hacmi (hisse basina)
haber_ton = Table(
    "haber_ton", META,
    Column("kod", String, primary_key=True),
    Column("tarih", String, primary_key=True),
    Column("ton", Float),
    Column("kaynak", String),
)


# Grup 3 temel analiz: Is Yatirim MaliTablo kalemleri (gelir tablosu kalemleri yil basindan kumulatif)
temel = Table(
    "temel", META,
    Column("kod", String, primary_key=True),
    Column("donem", String, primary_key=True),       # donem sonu, or. 2026-09-30
    Column("kalem", String, primary_key=True),       # net_kar | satis | ozkaynak | ...
    Column("deger", Float),
    Column("yayin_tarihi", String),                  # bu tarihten once kullanilmaz
)


def veritabani_yolu() -> Path:
    return Path(os.getenv("MESA_DB", "data/mesa.db"))


def baglanti() -> Engine:
    """SQLite motoru dondurur; klasor yoksa olusturur. Hazir."""
    yol = veritabani_yolu()
    yol.parent.mkdir(parents=True, exist_ok=True)
    return create_engine(f"sqlite:///{yol}")


def tablolari_olustur() -> None:
    """SRS 5.4'teki 10 tabloyu olusturur (varsa dokunmaz). Calisinca mesa.db olusur."""
    META.create_all(baglanti())
