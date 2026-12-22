# E cevap anahtarı — OR-Tools × scipy çapraz doğrulaması

Aynı problemler iki ayrı çözücüyle çözüldü: cevap anahtarı scipy (HiGHS, `evals/beklenen.py`), karşılaştırma gerçek Docker sandbox'ında OR-Tools (`evals/planlama_dogrula.py`). LLM yok.

Sandbox sürümleri: ortools 9.15.6755, statsmodels 0.15.0, scipy 1.17.1, pandas 2.3.3, numpy 2.4.6, scikit-learn 1.9.1, duckdb 2.0.1. E3 MIP çözücüsü: SCIP 10.0.0 [LP solver: SoPlex 8.0.0].

| Soru | OR-Tools durum | scipy durum | OR-Tools hedef | scipy hedef | Aynı |
|---|---|---|---:|---:|:---:|
| E1 | OPTIMAL | OPTIMAL | dağılım | dağılım | ✓ |
| E2 | OPTIMAL | OPTIMAL | 181.430,00 | 181.430,00 | ✓ |
| E3 | OPTIMAL | OPTIMAL | 47.623,00 | 47.623,00 | ✓ |
| E4 | OPTIMAL | OPTIMAL | 56.850,00 | 56.850,00 | ✓ |
| E5 | INFEASIBLE | INFEASIBLE | — | — | ✓ |
| E6 | OPTIMAL | OPTIMAL | 188.960,00 | 188.960,00 | ✓ |

E1'de karşılaştırılan hedef değil bölge bölge dağılımın kendisi (puanlanan o). E5 bilerek çözümsüz: iki çözücü de INFEASIBLE demeli.
