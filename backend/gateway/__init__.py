"""AI Gateway — agent ile dış LLM arasındaki tek kapı.

    pii.py        kişisel veri dedektörleri (sağlama kontrollü)
    kasa.py       oturum başına takma ad sözlüğü: gerçek değer ↔ [TCKN_1]
    enjeksiyon.py araç çıktılarındaki gizli talimat dedektörü
    butce.py      tur/oturum token ve USD tavanı
    kapi.py       LLMBackend'i saran katman: giden maskelenir, gelen açılır

Ana fikir: hesap şirket içindeki sandbox'ta GERÇEK veriyle yapılır; dış
modele yalnız sonuçlar gider ve o sonuçlardaki kişisel veri maskelenir.
"""
