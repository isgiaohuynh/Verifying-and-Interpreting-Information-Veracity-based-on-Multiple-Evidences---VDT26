# VDT26 - Formal Reasoning for Fact Verification

A verdict-classification pipeline for numerical-reasoning claims from **FEVEROUS**, combining an **LLM** (as a natural-language-to-logic translator) with the **Z3 Theorem Prover** (as a deterministic logical arbiter), bridged by a Python-based logic normalization layer.

Instead of letting an LLM predict the final label directly, claims and evidence are first formalized into **First-Order Logic (FOL)**, automatically repaired/normalized to satisfy Z3's strict syntax and typing rules, and then verified by Z3 to produce a verdict: `SUPPORTS`, `REFUTES`, or `NOT ENOUGH INFO`.

## Pipeline overview

```
Raw Claim & Evidence IDs
        │
        ▼
Evidence Retrieval & Preprocessing   (Python + SQLite)
        │
        ▼
Formalization                       (LLM → logic_dict in FOL)
        │
        ▼
Logic Normalization                 (Python, syntax/type repair)
        │
        ▼
Verification                        (Z3 Solver → bidirectional entailment)
        │
        ▼
      Verdict
```

## Requirements
- Python 3.10+
- Windows / Linux / macOS

## Installation

```bash
pip install -r requirements.txt
```

## Environment configuration
Create a `.env` file in the project root:

```env
GOOGLE_API_KEY=your_google_api_key_here
```

This key is used for the LLM calls in the Formalization step and in the fallback path (direct LLM prediction for non-strict-logic or unparseable claims).
"gemma-4-31b-it" was used in this project.

## Project structure

```text
.
├── src/
│   ├── formalize/
│   │   ├── count_recovery.py    # recover count operator
│   │   ├── distinctness.py      # generate distinctness axioms
│   │   ├── normalize.py         # build Z3 env & normalize
│   │   └── rewrite.py           # rewrite formulas to Z3 syntax
│   ├── llm/
│   │   ├── client.py            # wrapper for GenAI client
│   │   ├── json_parser.py       # parse/repair LLM JSON
│   │   └── prompt_design.py     # build prompts
│   ├── pipeline/
│   │   ├── fallback_llm.py      # LLM fallback for unsolved claims
│   │   ├── FOL_transform.py     # merge into single logic_dict
│   │   └── run_pipeline.py      # run Z3 verification
│   ├── preprocessing/
│   │   ├── json_normalize.py    # clean evidence text/JSON
│   │   └── parse_evidence.py    # resolve evidence IDs via SQLite
│   ├── eval_metrics.py          # compute evaluation metrics
│   ├── solve.py                 # dispatch solving with Z3
│   └── __init__.py
├── .env
├── baseline.py                  # run LLM baseline experiments
├── config.py                    # dataset & path config
├── main.py                      # entry point for pipeline
├── README.md
└── requirements.txt
```

## Running

### 1. Data Preprocessing
Run `parse_evidence.py` to normalize the evidence into an LLM-understandable format. The output will be saved to `./vdt_data/sparse_evidence.csv`.
```bash
python src/preprocessing/parse_evidence.py
```

### 2. Baseline Method
To run the baseline method, change the prompt for `baseline1` or `baseline2` for your inference in `baseline.py`:
```python
label, reasoning = get_prediction_safe(row, idx, total, build_prompt_baseline1) # change to build_prompt_baseline2 for llm + reasoning inference
```
Then, execute the baseline script:
```bash
python baseline.py
```

### 3. Proposed Method
To run the main Z3 + LLM fallback pipeline, follow these steps:

First, run the FOL transform to extract the `logic_dict`. The resulting dataframe is saved to `./vdt_data/fol_data.csv`.
```bash
python src/pipeline/FOL_transform.py
```

Next, run `main.py` to perform normalization, feed the logic into the Z3 solver, and execute the LLM fallback path for any claims Z3 cannot solve. This generates the final results.
```bash
python main.py
```

## Evaluation Results

### Classification Performance (Summary)

| Metric | LLM1 (baseline) | LLM2 (baseline CoT) | Proposed (Formal Reasoning) |
| :--- | :---: | :---: | :---: |
| **Accuracy** | **72.89%** | 71.11% | 69.78% |
| **Macro Avg Precision** | **0.73** | 0.72 | 0.71 |
| **Macro Avg Recall** | **0.73** | 0.71 | 0.70 |
| **Macro Avg F1** | **0.73** | 0.72 | 0.70 |

### Z3 Parsing Success Rate: Before and After Normalization

| Stage | N (Total Claims) | Success Rate |
| :--- | :---: | :---: |
| Before normalization (direct LLM output to Z3) | 224 | 66.5% |
| After normalization (full pipeline) | 225 | **80.4%** |

## Notes
- Without `GOOGLE_API_KEY`, the Formalization step and the LLM fallback path cannot run.
- Some stages require FEVEROUS data to be present under `vdt_data/`.
- The data used is a subset of **FEVEROUS** (225 claims of numerical reasoning).
- Free-tier API usage is subject to token limits and rate limiting (~10s between calls), which affects formalization throughput.

## Troubleshooting
- Import errors: reinstall dependencies with `pip install -r requirements.txt`.
- API key errors: verify `GOOGLE_API_KEY` is set correctly in `.env`.

## References
- Repository: https://github.com/isgiaohuynh/Verifying-and-Interpreting-Information-Veracity-based-on-Multiple-Evidences---VDT26.git
- FEVEROUS dataset: https://arxiv.org/abs/2106.05707
- Z3 Theorem Prover: De Moura & Bjørner, "Z3: an efficient SMT solver", TACAS 2008.