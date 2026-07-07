import sys, json, traceback
import pandas as pd
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from solve import compile_and_solve
from eval_metrics import print_prf_report, DEFAULT_LABELS


def parse_logic_dict(x):
    if not isinstance(x, str):
        return None
    try:
        return json.loads(x)
    except Exception:
        return None


def process_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    records = []
    for _, row in df.iterrows():
        ld = parse_logic_dict(row.get("logic_dict"))
        rid = row.get("id")
        if ld is None:
            records.append({"z3_verdict": None, "pipeline_status": "LOGIC_DICT_PARSE_FAIL",
                             "z3_detail": "logic_dict khong phai JSON hop le", "z3_warnings": ""})
            continue
        try:
            result = compile_and_solve(ld, claim_text=str(row.get("claim", "")))
        except Exception as e:
            result = {"verdict": None, "pipeline_status": "UNCAUGHT_EXCEPTION",
                      "detail": f"{type(e).__name__}: {e}\n{traceback.format_exc()[-500:]}",
                      "warnings": []}
        records.append({
            "z3_verdict": result["verdict"],
            "pipeline_status": result["pipeline_status"],
            "z3_detail": result.get("detail", ""),
            "z3_warnings": " | ".join(result.get("warnings", [])),
        })

   
    res_df = pd.DataFrame(records)
    out = pd.concat([df.reset_index(drop=True), res_df.reset_index(drop=True)], axis=1)
    out["final_verdict"] = out["z3_verdict"]
    out["needs_llm_fallback"] = out["z3_verdict"].isnull()
    return out


def print_report(out: pd.DataFrame):
    n = len(out)
    solved_mask = out["pipeline_status"] == "SOLVED"
    solved = out[solved_mask]
    skipped_not_strict = out[out["pipeline_status"] == "SKIPPED_NOT_STRICT"]

    print(f"\n{'='*60}\nBAO CAO PIPELINE\n{'='*60}")
    print(f"Tong so claim: {n}")
    print(f"\nPhan bo pipeline_status:")
    print(out["pipeline_status"].value_counts().to_string())
    print(f"\nSOLVED qua Z3: {len(solved)}/{n} = {len(solved)/n:.1%}")
    print(f"Chuyen fallback LLM vi is_strict_logic=False: {len(skipped_not_strict)}/{n} = {len(skipped_not_strict)/n:.1%}")
    print(f"Can fallback ve LLM (tong, ke ca loi khac): {n - len(solved)}/{n} = {(n-len(solved))/n:.1%}")

    if "label" in out.columns and len(solved):
        acc = (solved["z3_verdict"] == solved["label"]).mean()
        print(f"\nAccuracy tren tap SOLVED qua Z3: {acc:.2%}")
        print("\nConfusion matrix (gold vs z3_verdict) tren tap solved:")
        print(pd.crosstab(solved["label"], solved["z3_verdict"]).to_string())

        # MOI: Precision / Recall / F1 theo tung nhan + macro-average
        print(f"\nPrecision / Recall / F1-score (tren tap SOLVED qua Z3, n={len(solved)}):")
        labels_present = [l for l in DEFAULT_LABELS if (solved["label"] == l).any() or (solved["z3_verdict"] == l).any()]
        print_prf_report(solved["label"], solved["z3_verdict"], labels=labels_present or DEFAULT_LABELS)

    try:
        ld_series = out["logic_dict"].apply(parse_logic_dict)
        ctype = ld_series.apply(lambda d: d.get("claim_type") if isinstance(d, dict) else None)
        tmp = out.copy(); tmp["claim_type"] = ctype
        print(f"\nCoverage theo claim_type (SOLVED qua Z3):")
        print(tmp.groupby("claim_type")["pipeline_status"].apply(
            lambda s: f"{(s == 'SOLVED').sum()}/{len(s)} solved").to_string())
    except Exception:
        pass


if __name__ == "__main__":
    in_path = sys.argv[1] if len(sys.argv) > 1 else "final_new_logic.csv"
    out_path = sys.argv[2] if len(sys.argv) > 2 else "final_new_logic_results.csv"

    df = pd.read_csv(in_path)
    out = process_dataframe(df)
    print_report(out)
    out.to_csv(out_path, index=False)
    print(f"\nDa luu ket qua: {out_path}")
