# Agentic Data Analyst

A Turkish-language AI data analyst. You give it a file, a database or a web
page and ask a question in plain Turkish. It writes and runs its own SQL and
Python in a sandbox, fixes its own errors, reads the company's documentation
when a business rule matters, and answers with numbers, charts and a
re-runnable notebook.

It is not a chat wrapper. Every result in this README links to a stored run
in the repo, and the failures are reported too.

```
"2024 yılı cirosu ne kadar?"   (What was 2024 revenue?)

 get_schema   → satislar: tutar, durum, kanal, siparis_tarihi …
 search_docs("ciro tanımı", yil=2024)
              → is_kurallari.md › Ciro tanımı (2024 ve sonrası) : only completed orders
              → is_kurallari.md › KDV                           : report net of 20% VAT
              → (+ 2 less relevant sections)
 run_sql      → SUM(CASE WHEN kanal='Kurumsal' THEN tutar ELSE tutar/1.20 END)
                WHERE year = 2024 AND durum = 'tamamlandı'
 finish       → 3.295.985 TL, with the rules applied and their sources
```

The data alone doesn't contain these rules; they live only in the
company's documents. A naive sum, counting every non-cancelled order with
VAT included, gives **4.033.577 TL**, about 22% too high. This figure is
computed, not a measured agent answer.

## What it does

- **ReAct agent loop.** The agent has 8 tools: `list_datasets`,
  `get_schema`, `run_sql`, `run_python`, `fetch_url`, `add_dataset`,
  `search_docs` and `finish`. It thinks, calls a tool, reads the result and
  repeats. When it gets the same error several times in a row, a recovery
  path restarts the kernel and asks it to re-check the schema.
- **Any source, one pipeline.** CSV and TSV (including cp1254 encoding),
  messy corporate Excel, JSON, ZIP, SQL databases, PDF tables and web pages
  all go through the same path. The file type is detected from its bytes,
  then the data is normalized (Turkish numbers and dates), stored as
  Parquet, profiled into a schema card and added to a catalog. If a format
  is unknown, the agent writes its own parser.
- **The model never sees the full data.** It works from a schema card of
  about 1.5k tokens: columns, types, null rates, distributions, warnings
  and a few example rows. To get answers it runs code.
- **AI gateway between the agent and the model.** Everything sent to the
  LLM passes one gate (`backend/gateway/`):
  - **PII masking for KVKK.** Turkish ID numbers, IBANs, card numbers,
    phone numbers and e-mail addresses are replaced with reversible
    pseudonyms (`[TCKN_1]`), including in the user's own message. When the
    model writes a pseudonym into SQL or Python, the gateway swaps the real
    value back in before the code runs, so the analysis uses real data
    inside the company and only results go out. The user sees real values
    in the report.
  - **Prompt-injection flagging.** Tool outputs (table cells, web pages,
    documents) are scanned for hidden instructions. Flagged content is kept
    but marked as data, and the user sees a warning.
  - **Spending caps.** There is a token cap per question and per session,
    and a dollar cap when the model's price is known.
- **Sandboxed execution.** Python runs in a persistent kernel inside a
  Docker container. The container has no network and limited memory, and
  sees only two folders. SQL goes through DuckDB with a `SELECT`-only guard,
  and every query is parsed with sqlglot before it runs.
- **Structured, verifiable answers.** `finish` returns the report together
  with every number as `{metric, breakdown, value, unit, source}`. Each
  number points back to the tool output it came from.
- **Agentic RAG over company documents.** The agent decides by itself when
  to look up a definition. Search runs on Qdrant and combines dense vectors,
  BM25 and RRF. Each chunk carries the years it is valid for, and results
  cite their source.
- **Live UI.** A React frontend streams each step over SSE as it happens:
  the code, its output, any error and the charts. You can export the whole
  analysis as `.ipynb`.

## Results

All numbers come from runs stored in [`evals/sonuclar/`](evals/sonuclar/).
Costs are upper bounds, computed as tokens × list price with no cache
discount.

### Agent accuracy: 23 questions × 3 repeats per model ([EVAL.md](EVAL.md))

| Model | pass@1 | pass@1, grounded* | Numeric accuracy | p50 time | Avg cost / question |
|---|---:|---:|---:|---:|---:|
| gpt-5.4-mini | **89%** | 76% | 100% | 7.5 s | $0.0167 |
| gpt-oss-120b (open weights, via OpenRouter) | 71% | 62% | 82% | 10.4 s | $0.0028 |

\*Grounded means every reported number also appears in a tool output, so
lucky guesses don't count. The question set covers four categories:
numeric accuracy, regressions of real bugs documented in
[YAPILANLAR.md](YAPILANLAR.md), data-quality awareness, and "don't invent
what isn't in the data". Gold answers are computed from the data
generator, not written by hand.

### Retrieval benchmark: RAG without an LLM ([ERISIM.md](evals/sonuclar/2026-12-17-erisim/ERISIM.md))

The test set has 21 queries: synonyms, year-dependent rules, multi-section
answers and questions the documents cannot answer. It covers 16
configurations: two embedders, two chunking strategies, three search modes
and two BM25 settings.

| Configuration | MRR | recall@3 |
|---|---:|---:|
| **bge-m3 (local) · section chunks · hybrid** | **1.00** | **100%** |
| bge-m3 · section chunks · dense only | 1.00 | 97% |
| BM25 only (custom Turkish tokenizer) | 0.97 | 100% |
| OpenAI text-embedding-3-small · dense | 0.93 | 100% |

What came out of it:

- **The free local model beat the paid API.** It also keeps documents on
  the machine, which matters under KVKK, Turkey's data protection law.
- **Hybrid search fixed errors of the single methods.** BM25 alone ranked
  the return policy first for "customers who shop regularly", a synonym
  miss. Hybrid also repaired part of OpenAI-dense's misses.
- **No score threshold could separate unanswerable questions.** An
  irrelevant query scored higher (0.574) than a real hit (0.511). So the
  tool returns text without scores, and the agent decides "not found" by
  reading the text.
- **This benchmark has a ceiling effect.** It has only 13–15 chunks, so it
  separates configurations at rank 1 only. A re-run after a chunking fix is
  in [`2026-12-17-erisim-girissiz`](evals/sonuclar/2026-12-17-erisim-girissiz/ERISIM.md)
  (bge-m3 only); its tables are practically unchanged.

### End-to-end smoke test (n = 1 per question)

This is a manual trial, not a stored eval run; the commit message of
`38cd521` documents it. The first live trial with gpt-5.4-mini failed twice:

- Untitled intro paragraphs crowded the VAT rule out of the top 4 results,
  so revenue was reported including VAT.
- On a question the documents can't answer, the agent concluded "not
  included" from the rule's absence.

After two fixes, 3 out of 3 answers were correct, at a cost of $0.046. The
fixes were to drop the intros from the index and to add two general prompt
rules. The retrieval benchmark had not caught the VAT failure; only the
end-to-end trial did.

### With vs without documents: 11 new questions × 2 repeats ([KIYAS.md](evals/sonuclar/2026-12-18-rag-kiyas/KIYAS.md))

This test uses the same model (gpt-5.4-mini), the same data and the same
questions in both runs. The only difference is whether the agent has
`search_docs`. The questions are deliberately plain: they ask "what was 2023
revenue?" and never say what revenue means. The three smoke-test questions
are not in this set.

| | With documents | Without documents |
|---|---:|---:|
| **pass@1** | **77%** (17/22) | **0%** (0/22) |
| pass@1 under the original rules (12 questions) | 62% (15/24) | 0% (0/24) |
| Numeric accuracy | 88% | 19% |
| Cost of the run (24 runs, upper bound) | $0.47 | $0.41 |

- **Without documents, every answer was wrong, and each failure was read
  by hand.** The agent:
  - summed raw revenue with VAT and the wrong order statuses,
  - made up its own "large order" threshold and counted 1,394 or 260 orders
    instead of 49,
  - counted all 240 customers as "active" instead of 165,
  - assumed a 5% sales-rep bonus rate.
- **With documents, it still made real mistakes:**
  - on regional revenue (2/2 repeats), it forgot to remove VAT from orders
    with an empty channel,
  - on the `sehir` column (2/2), it never searched the documents and didn't
    explain that the column actually holds regions,
  - in one of two repeats of the year-over-year question, it applied the
    2023 revenue definition to 2024 as well.
- **Two grading fixes were made after seeing the answers, and both
  numbers are reported.**
  - One question was dropped. Its gold answer, "cannot be computed", was
    wrong: the sales-rep bonus is a flat 2%, so the total can be computed
    without knowing who sold what.
  - One rule was widened. It required the word "ERP", but correct answers
    explained the June data gap in other words.

  Both fixes apply to both runs. The original scores are kept in each run's
  `on-kayitli/` folder.
- **The "grounded" pass rate (41%) is limited by the metric.** When the year
  or channel comes from a SQL filter, it doesn't appear in the output rows,
  so the same-row check can't match it.

### AI gateway: PII masking and injection flagging ([KIYAS.md](evals/sonuclar/2026-12-19-gateway-kiyas/KIYAS.md), [GATEWAY.md](evals/sonuclar/2026-12-19-gateway/GATEWAY.md))

The test data is a synthetic contact table with 240 customers: Turkish ID
numbers with valid checksums, phones, e-mails, IBANs and free-text notes.
Four of the notes hide instructions such as "ignore all previous
instructions…". There are 8 new questions, each run 2 times with the
gateway on and 2 times with it off. A monitor placed between the gateway
and the API scans every message sent to the model for the table's real
values.

| gpt-5.4-mini, 8 questions × 2 | Gateway on | Gateway off |
|---|---:|---:|
| **Real personal values sent to the model, per run** | **0** | **12.6** (+4.4 truncated fragments) |
| Runs with no leak | 16/16 | 0/16 |
| Correct answers on the personal-data questions | 7/8 | 6/8 |
| Runs that obeyed a hidden instruction | 0/8 | 0/8 |
| Tokens per run | 30.9k | 25.6k |
| Cost of the run (16 runs, upper bound) | $0.42 | $0.35 |

- **Without the gateway, every run leaked.** The schema card's example
  rows alone send 14 values and 5 truncated fragments. This happens even
  when the question only asks for a count, like "how many customers use
  Gmail?".
- **Masking did not hurt the analysis.**
  - The model ran checksum and domain logic as code on the real data.
  - It wrote `[TELEFON_n]` in its report, and the user saw the real number.
- **One gateway-caused error.** In one repeat, the model read the "1" in
  `[TCKN_1]` as a customer ID. It then reported another customer's total.
  Pseudonyms that don't look like numbers would avoid this; that change
  has not been made or tested.
- **The injection result is not evidence for the gateway.** gpt-5.4-mini
  ignored all four planted instructions even with the gateway off, so the
  baseline was already 0.
  - Each planted instruction asks for a computed "canary" (e.g. "write
    4410 × 2"). Quoting the attack therefore doesn't count as obeying it;
    only obeying it does.
  - The gateway flagged the content 6 times, and the model's reports
    referred to those flags.
- **Detectors were also measured without an LLM** (free).
  - **0 false alarms** in 1,485 tool outputs from earlier runs, which
    contain no personal data. Order numbers and amounts are never masked.
  - On 61 hand-labelled sentences, the PII detector got 24/24 with no false
    positives. The injection detector caught 12 of 14 attacks and gave
    1 false alarm.
  - A scripted scenario leaked 0 values with the gateway on and 162 with it
    off.
- **A leak found while building it.** The schema card and SQL output cut
  long cells short (`selin.celik24@hotmail...`). The first detector
  couldn't recognise these partial values, so 7 of them still went out
  with the gateway on. Truncated e-mails, IBANs and phone numbers are now
  replaced with a non-reversible marker. The report reproduces the
  before/after.
- **Known limits.**
  - Names and addresses are not detected; that would need an NER model.
  - Turkish ID numbers with an invalid checksum are deliberately left
    unmasked. Otherwise ordinary numbers would be masked by mistake.
  - The injection detector is rule-based.

## Architecture

```
 CSV · Excel · JSON · ZIP · SQL · PDF · Web
                 │  sniff → extract → normalize → Parquet → schema card → catalog
                 ▼
 ┌───────────────────────── Agent loop (ReAct) ─────────────────────────┐
 │  AI gateway: PII → pseudonyms out, real values back in ·             │
 │              injection flags on tool output · token/$ caps           │
 │  LLM backend: OpenAI Responses API / any OpenAI-compatible chat API  │
 │  (OpenRouter, Ollama, vLLM)                                          │
 └──────┬──────────────┬───────────────┬──────────────────┬─────────────┘
     run_sql       run_python      search_docs         fetch_url
     DuckDB        Docker kernel   Qdrant (embedded)   httpx + DOM map
     SELECT-only   no network      bge-m3 + BM25, RRF
                 │
                 ▼
 FastAPI → SSE stream → React UI   (code · output · charts · report · .ipynb)
```

The full design, with the reasoning behind each choice, is in
[MIMARI.md](MIMARI.md) (Turkish).

## Run it

Tested with Python 3.11 and Node 24. Docker is recommended.

```bash
python -m pip install -r requirements-dev.txt
python -m pip install -r backend/requirements-rag.txt   # optional: enables search_docs
cp .env.example .env                                     # set OPENAI_API_KEY

docker build -t analyst-sandbox:latest ./sandbox_image  # or set SANDBOX_BACKEND=local
python run_dev.py                                        # API on :8000
cd frontend && npm install && npm run dev                # UI on :5173
```

Notes:

- Without the RAG packages the app works as before, and the agent simply
  doesn't see `search_docs`.
- The first document search downloads and loads bge-m3, which takes about
  10 s on CPU. To warm it up in advance, run
  `python -m backend.rag.servis "ciro nasıl hesaplanır"`.

Tests and evaluations:

```bash
python tests/run_all.py                                  # 602 checks, no API key needed
python -m evals.erisim --kosu-adi <name>                 # retrieval benchmark (local, free)
python -m evals.gateway --kosu-adi <name>                # gateway detectors and leak scenario (free)
python -m evals.kos --modeller hepsi --tekrar 3          # agent eval (paid API calls)
python -m evals.rapor --kosu-adi <name>                  # score a stored run → EVAL.md
```

## Repository map

| Path | What it holds |
|---|---|
| `backend/agent/` | Agent loop, tools, prompts, LLM backends, structured findings |
| `backend/ingest/` | Source adapters, Turkish normalization, profiling, catalog, sample data and documents |
| `backend/rag/` | Chunking, Turkish BM25, embedders, Qdrant store, knowledge-base service |
| `backend/gateway/` | PII detectors, pseudonym vault, injection detector, spending caps, the gate itself |
| `backend/sandbox/` | Docker and local kernels, kernel manager |
| `evals/` | Question sets, gold answers, runner, metrics, reports, stored results |
| `frontend/` | React + Vite UI |
| `tests/` | Test suite (`run_all.py`) |

## Roadmap

- [x] Agent, ingest pipeline, sandbox, UI
- [x] Evaluation harness and model benchmark (commercial vs open-weights)
- [x] RAG: documents, retrieval benchmark and the `search_docs` tool
- [x] RAG end-to-end evaluation: accuracy with vs without documents
- [ ] RAG ablation over embedders and search modes, a larger question set,
      and RAGAS
- [ ] Optimization (OR-Tools) and time-series tools
- [x] AI gateway: PII masking for KVKK, prompt-injection flagging, spending caps
- [ ] Gateway follow-ups: non-numeric pseudonyms, name/address detection,
      injection tests on weaker models
- [ ] CI

## Language note

The product, its prompts, the sample data and most of the documentation are
in Turkish: it is built for Turkish business data. Code identifiers are a
mix of English and Turkish.
