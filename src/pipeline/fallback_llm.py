import os
import time
import pandas as pd
from src.eval_metrics import print_prf_report, DEFAULT_LABELS
from src.llm.prompt_design import build_fallback_verdict_prompt


def _extract_verdict(llm_result):

    if llm_result is None:
        return None, "LLM tra ve None (het retry hoac loi API)"
    if isinstance(llm_result, str):
        return None, f"LLM tra ve string thay vi JSON: {llm_result[:150]}"
    if not isinstance(llm_result, dict):
        return None, f"LLM tra ve kieu khong xac dinh: {type(llm_result)}"

    v = llm_result.get("verdict")
    if isinstance(v, str):
        v_norm = v.strip().upper()
        if v_norm in ("NEI", "NOT_ENOUGH_INFO", "INSUFFICIENT", "NOT ENOUGH INFORMATION"):
            v_norm = "NOT ENOUGH INFO"
        if v_norm in DEFAULT_LABELS:
            return v_norm, llm_result.get("reasoning", "")
    return None, f"verdict khong hop le trong response: {llm_result}"


def run_llm_fallback(call_llm_fn, df, claim_col="claim", evidence_col="final_evidence",
                      needs_fallback_col="needs_llm_fallback", verdict_col="final_verdict",
                      save_path=None, sleep_seconds=10, max_retries=3):
    if "verdict_source" not in df.columns:
        df["verdict_source"] = df[verdict_col].apply(lambda v: "Z3" if _notnull(v) else None)
    if "fallback_note" not in df.columns:
        df["fallback_note"] = ""

    if save_path and os.path.exists(save_path):
        df = _load_resume(df = df, save_path = save_path)

    todo_idx = df[
        (df[needs_fallback_col] == True)
        & ~((df["verdict_source"] == "LLM_FALLBACK") & df[verdict_col].apply(_notnull))
    ].index
    print(f"[fallback_llm] Can xu ly: {len(todo_idx)} claim")

    for i, idx in enumerate(todo_idx):
        row = df.loc[idx]
        claim = str(row.get(claim_col, ""))
        evidence = str(row.get(evidence_col, ""))

        result = None
        for attempt in range(max_retries):
            prompt = build_fallback_verdict_prompt(claim, evidence)
            result = call_llm_fn(prompt)
            if result is not None:
                break
            time.sleep(2 ** attempt)

        verdict, detail = _extract_verdict(result)
        df.at[idx, verdict_col] = verdict
        df.at[idx, "verdict_source"] = "LLM_FALLBACK"
        df.at[idx, "fallback_note"] = "" if verdict else detail

        if (i + 1) % 5 == 0 or i == len(todo_idx) - 1:
            print(f"  [{i+1}/{len(todo_idx)}] id={row.get('id')} -> {verdict or 'FAIL: ' + detail[:60]}")

        if save_path:
            df.to_csv(save_path, index=False)
        if sleep_seconds:
            time.sleep(sleep_seconds)

    return df


def _notnull(v):
    return v is not None and not (isinstance(v, float) and v != v)  # NaN-safe


def _load_resume(df, save_path, verdict_name = "verdict_source"):
    prev = pd.read_csv(save_path)
    if "id" not in df.columns or "id" not in prev.columns or "verdict_source" not in prev.columns:
        return df
    succeeded = prev[(prev[verdict_name] == "LLM_FALLBACK") & prev[verdict_name].apply(_notnull)]
    succeeded = succeeded.set_index("id")
    for idx, row in df.iterrows():
        rid = row.get("id")
        if rid in succeeded.index:
            df.at[idx, verdict_name] = succeeded.at[rid, verdict_name]
            df.at[idx, "verdict_source"] = "LLM_FALLBACK"
            df.at[idx, "fallback_note"] = succeeded.at[rid, "fallback_note"] if "fallback_note" in succeeded.columns else ""
    return df


def print_fallback_report(df, verdict_col="final_verdict", label_col="label"):
    n = len(df)
    from_z3 = (df["verdict_source"] == "Z3").sum()
    from_llm = (df["verdict_source"] == "LLM_FALLBACK").sum()
    still_missing = df[verdict_col].isnull().sum()

    print(f"\n{'='*60}\nBAO CAO SAU FALLBACK\n{'='*60}")
    print(f"Tong: {n} | Tu Z3: {from_z3} | Tu LLM fallback: {from_llm} | Van thieu: {still_missing}")

    if label_col in df.columns:
        overall_acc = (df[verdict_col] == df[label_col]).mean()
        print(f"\nAccuracy TOAN BO pipeline (Z3 + LLM fallback): {overall_acc:.2%}")

        z3_rows = df[df["verdict_source"] == "Z3"]
        if len(z3_rows):
            print(f"  - rieng Z3: {(z3_rows[verdict_col]==z3_rows[label_col]).mean():.2%} ({len(z3_rows)} claim)")
        llm_rows = df[df["verdict_source"] == "LLM_FALLBACK"]
        if len(llm_rows):
            print(f"  - rieng LLM fallback: {(llm_rows[verdict_col]==llm_rows[label_col]).mean():.2%} ({len(llm_rows)} claim)")

      
        valid = df[df[verdict_col].notnull()]
        labels_present = [l for l in DEFAULT_LABELS if (valid[label_col] == l).any() or (valid[verdict_col] == l).any()]

        print(f"\nPrecision / Recall / F1-score -- TOAN PIPELINE (n={len(valid)}):")
        print_prf_report(valid[label_col], valid[verdict_col], labels=labels_present or DEFAULT_LABELS)

        if len(z3_rows):
            print(f"\nPrecision / Recall / F1-score -- rieng Z3 (n={len(z3_rows)}):")
            print_prf_report(z3_rows[label_col], z3_rows[verdict_col], labels=labels_present or DEFAULT_LABELS)

        if len(llm_rows):
            print(f"\nPrecision / Recall / F1-score -- rieng LLM fallback (n={len(llm_rows)}):")
            print_prf_report(llm_rows[label_col], llm_rows[verdict_col], labels=labels_present or DEFAULT_LABELS)
