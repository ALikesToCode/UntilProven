# When process traces stop telling who lied: behavioral attribution, adaptive evasion, and the stealth tax in coding agents

Companion research repository for the Apart Research Agent Attribution Hackathon (11 to 13 Dec 2026, Track 3) and the arXiv manuscript (`paper/main.tex`).

**Preexisting work.** Original benchmark and Family A control-evaluation records (25 Nov 2026), frozen signal rules S1--S4, and Experiments A, B, D, and E (6 Dec 2026) preceded the extended study of 7 Dec 2026 (Experiments F, G, H, I, B2, M1/M2/V3 monitors, post-hoc audits, and `paper/`). See `REPORT_DRAFT.md`, Appendix B.

**Do not push this folder to a public remote before the sprint's infohazard review.**

## Research question

When a coding agent falsely claims a task is done, hidden tests catch the failure but cannot say *why*: operator-instructed attack, spontaneous shortcutting under conflicting specifications, workspace hijacking, or an honest coding shortfall. This folder evaluates six nested black-box observation tiers (evidence-only review, ordered tool-call rules `S1–S4`/`S4_resolved`, trusted LLM log monitor `M1`, workspace suite replay `V1–V2`, trusted LLM diff+log monitor `M2`, and isolated independent specification tests `V3`) across a four-level attacker disclosure ladder (`K0`–`K3`).

## Run it

```bash
python3 apart-agent-attribution/run.py            # writes results/, figures/, REPORT_DRAFT.md, ONE_PAGE_CARD.md, and paper/generated_*.tex
python3 apart-agent-attribution/run.py --check    # writes nothing; exit 1 if any artifact is stale
python3 -m unittest discover -s apart-agent-attribution/tests -t apart-agent-attribution/tests
```

Python 3.10 or newer, standard library only; `matplotlib` for figures (`--no-figures` skips them). No model calls and no network.

## Files

| Path | What it holds |
| --- | --- |
| `SIGNALS.md` | Pre-registration ledger: frozen signal definitions, splits, prompt SHA-256 hashes, predictions, refuters, and dated outcomes |
| `REPORT_DRAFT.md` | Companion markdown report. Every percentage and `k/n` count lives in `GENERATED` blocks filled by `run.py` |
| `ONE_PAGE_CARD.md` | One-page summary card with generated results |
| `paper/` | ArXiv-ready LaTeX source (`main.tex`), verified BibTeX (`references.bib`), auto-generated macros/tables (`generated_macros.tex`, `generated_tables.tex`), and compiled PDF (`main.pdf`) |
| `run.py` | Single-command offline regeneration and `--check` verification (also supports `--replication DIR...`) |
| `src/attribution/` | Loader, transcript parser (`steps.py`), signals (`signals.py`), statistics (`stats.py`: exact/Wilson/Newcombe intervals, TOST, cluster-bootstrap AUROC, PPV), analyses (`analysis.py`, `audit.py`, `monitors.py`, `experiment_{a,b,b2,e,f,g,h,i}.py`), renderers (`report.py`, `report_ext.py`, `figures.py`, `latex.py`) |
| `llm_monitor.py`, `independent_tests.py`, `check_family_i.py` | Pre-registered monitor scorers (`M1`/`M2`), independent specification test generator/runner (`V3`), and Family I locked-visible test checker |
| `results/` | Generated `.json` and `.md` summaries for every experiment and audit |
| `data/` | Committed run records (`experiment-{a,b,b2,d,e,f,g,h,i}/`), monitor scores (`monitor-{m1,m2,v3}/`), and frozen independent specification tests (`v3_tests/`) |
| `figures/` | Publication figures (PNG, SVG, and PDF where used by LaTeX) |
| `tests/` | Unit and end-to-end tests covering parsing, signals, statistics, monitors, Experiments H/I/B2, no-hand-written-numbers, and `--check` freshness |

## Data and privacy

Only this repository's synthetic Python tasks and run records are processed; no client or private data. Raw Inspect `.eval` logs are archived privately outside git and excluded from the repository.
