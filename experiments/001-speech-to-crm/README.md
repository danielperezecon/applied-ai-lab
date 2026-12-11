# 001 · From speech to a CRM write

A call can be transcribed, converted to valid JSON and still update a record with an incorrect or missing commercial fact. The experiment asks where those failures appear and what a small write gate can prevent.

## What was measured

Twelve synthetic English clips cover straightforward facts, spoken corrections, and tentative or missing values. Both speech models received the same WAVs in VERBATIM mode. Gemini 3.5 Flash-Lite extracted five fields from the two transcripts per clip and the original script. The bounded follow-up added native JSON Schema to one fresh request per saved text input. Model, prompt, temperature, thinking setting, output budget, and shuffled request order were held fixed. The 36 calls returned HTTP 200 on the authorized free tier with no retries.

| Extraction input | Original bare JSON | Original exact record | Original after fence removal¹ | Native bare JSON | Native exact record |
| --- | ---: | ---: | ---: | ---: | ---: |
| Gemini Transcribe 1 | 3/12 | 0/12 | 1/12 | 12/12 | 1/12 |
| Gemini 3.5 Transcribe | 3/12 | 0/12 | 1/12 | 12/12 | 1/12 |
| Clean reference script | 4/12 | 4/12 | 12/12 | 12/12 | 12/12 |

¹ Post-hoc diagnostic on the original replies. Exactly one outer code fence could be removed. Field values and the original strict score were preserved.

All 26 original rejected replies were fenced JSON. Native structured output solved that formatting failure in this run. Both speech arms still had eleven company errors each with native output. The same case was completely correct in both arms. The newer speech model preserved 44 seats in clip 08. The older model transcribed “four-door seats,” and the extractor emitted null. See the [complete model scores](results/model_comparison_by_case.csv).

## SQLite write gate

The gateway receives a stable event ID, the reply text, and optionally trusted booking context. It validates keys, types, integer bounds, date shape and an action/date consistency rule. It looks up account names exactly after case/space normalization. In its booking mode it resolves through the independent synthetic registry and sends missing, ambiguous, unknown or conflicting context to review. A recognized name for a different account is a conflict. An unrecognized name can be linked using the trusted booking ID.

In a SQLite transaction, a first delivery can create one event-linked intake update. Replaying the same event with the same input produces an audited duplicate. Reusing an event ID with different input goes to review. The stored intake row copies commercial fields as extracted, including explicit nulls. The offline evaluator alone reads fixture truth. The intake table models a CRM write even though it runs entirely in SQLite.

| Native speech replies | Correct writes | Incorrect or incomplete writes | Blocked for review | Commercial fields correct among writes |
| --- | ---: | ---: | ---: | ---: |
| Exact company name only | 2/24 | 0 | 22/24 (91.7%) | 8/8 |
| Trusted booking account | 23/24 | 1/24 | 0/24 (0%) | 95/96 |

The one incomplete write targeted the right account and retained the missing seat count as null. In the separate stress suite, a plausible but wrong 45-seat value passed validation and was written. Review rate describes this policy on these fixtures. It does not estimate human workload on real calls. [Full sandbox results](results/sandbox_summary.csv) · [Predeclared stress cases](data/stress_plan.json)

## Reproduce offline

Use Python 3.10+ and its standard library. Run from this directory. The output path must be new.

```sh
sha256sum -c SHA256SUMS.txt
python score.py --self-test
python -m unittest -v
python reproduce.py --out replay
python demo.py --clip 08 --cohort native
```

The scorer replays both 12-case speech arms and the 12 clean references. The sandbox replays the saved speech outputs and clean references across both resolution policies and checks 11 predeclared stress deliveries. It writes local SQLite files and CSVs. Expected results are in [results](results/). The original raw transcripts and extraction text are in [runs.csv](replies/runs.csv). Native rows store case ID, arm, HTTP status, returned model version, finish reason, request time in seconds, and raw reply text, in that order. [Native settings](replies/native_settings.json) · [Native replies](replies/native_replies.json)

## Scope and attribution

One synthetic eSpeak voice, 12 paired examples, one extractor, one run per setting. The comparison isolates the configured change in this pilot but does not estimate output variability. The booking links are explicitly supplied synthetic data. They improve account linkage in the sandbox and carry no evidence about the seat count, budget, date or action. The benchmark uses case- and punctuation-based surface WER, which also counts differences such as spelled-out numbers and digits. Real-call performance, upstream booking accuracy, deployment safety, and business ROI remain unmeasured.

Daniel Perez Corral commissioned the work and configured authorized model access. ChatGPT authored the synthetic clips and test fixtures, operated the model runs, built the sandbox, verified the scores and prepared the publication materials.

[Data provenance](DATA_PROVENANCE.md) · [Gemini structured outputs](https://aistudio.google.com/docs/structured-output) · [Gemini 3.5 Flash-Lite model documentation](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)
