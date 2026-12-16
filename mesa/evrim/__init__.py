"""Kendini gelistiren MESA (evrim). SORUMLU: A.

Haftalik dongu: sampiyon genomdan 10 aday uretilir (mutasyon, yapay zeka formul onerisi, evren
genisletme, caprazlama), hepsi hold-out oncesi gecmiste degerlendirilir, bilesik olcutte
sampiyonu gecen ve karli olan en iyi aday hemen sampiyon olur. Yeni sampiyon eskisiyle 1 hafta
ileri tarihli (gorulmemis gunlerde) golge yarisa girer; kaybederse otomatik geri donulur.
Kaybeden adaylar silinmez, golge modda izlenmeye devam eder.

Degismeyen son hakem: ileri tarihli yaristaki gercek sonuc (golge.py, HAKEM_* sabitleri). Evrim
dongusu kendi olcut agirliklarini degistirebilir ama hakemi degistiremez; hold-out donemi hicbir
aramada kullanilmaz.
"""
