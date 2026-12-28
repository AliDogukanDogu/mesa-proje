"""MESA arayuzu: giris noktasi ve gezinme. SORUMLU: D (arayuz), A (yapi).

Calistir: streamlit run app.py
Sayfalar pages/ altindadir; burada yalniz menu basliklari ve sirasi tanimlanir.
"""

import streamlit as st

st.set_page_config(page_title="MESA", page_icon="📈", layout="wide")

sayfalar = {
    "MESA": [
        st.Page("pages/0_Pano.py", title="Pano", icon="📊", default=True),
        st.Page("pages/1_Hisse_detayi.py", url_path="hisse", title="Hisse detayı", icon="🔎"),
        st.Page("pages/7_Faktorler.py", url_path="faktorler", title="Faktörler", icon="🧮"),
        st.Page("pages/3_Backtest.py", url_path="backtest", title="Backtest", icon="📈"),
        st.Page("pages/5_Veri_kaynaklari.py", url_path="veri", title="Veri ve haberler", icon="📰"),
        st.Page("pages/4_Hakkinda.py", url_path="hakkinda", title="Hakkında", icon="ℹ️"),
    ],
    "BIST 100": [
        st.Page("pages/8_BIST100.py", url_path="bist100", title="BIST 100", icon="🏛️"),
    ],
    "Eski günlük model (arşiv)": [
        st.Page("pages/2_Karneler.py", url_path="degisken-testleri", title="Değişken testleri", icon="🗂️"),
        st.Page("pages/6_Evrim.py", url_path="evrim", title="Evrim denemesi", icon="🧬"),
    ],
}

st.navigation(sayfalar).run()
