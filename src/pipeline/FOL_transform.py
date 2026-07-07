import json
import time
import os 
from google import genai
from google.genai import types
from dotenv import load_dotenv
import pandas as pd
import re
 
from src.preprocessing.json_normalize import _sanitize_recursive, _normalize_predicate_list, _check_arity_consistency, _check_numeric_sort_consistency
from src.llm.prompt_design import build_formalize_claim_prompt, build_formalize_evidence_prompt
from config import path_processed_data, path_fol_data

load_dotenv()

api_key = os.getenv('GOOGLE_API_KEY')
if not api_key:
    raise ValueError("GOOGLE_API_KEY chưa được set trong .env")

client = genai.Client(api_key=api_key)


def merge_formalization(claim_logic, evidence_logic):
    claim_logic = _sanitize_recursive(claim_logic)
    evidence_logic = _sanitize_recursive(evidence_logic)

    c_sorts = claim_logic.get("sorts", [])
    if isinstance(c_sorts, dict): c_sorts = list(c_sorts.keys())
    elif not isinstance(c_sorts, list): c_sorts = []

    e_sorts = evidence_logic.get("new_sorts", [])
    if isinstance(e_sorts, dict): e_sorts = list(e_sorts.keys())
    elif not isinstance(e_sorts, list): e_sorts = []

    merged_sorts = list(dict.fromkeys(c_sorts + e_sorts))
    for prim in ("Int", "Real", "Integer"):
        if prim not in merged_sorts: merged_sorts.append(prim)

    c_consts = claim_logic.get("constants", [])
    e_consts = evidence_logic.get("new_constants", [])
    if not isinstance(c_consts, list): c_consts = []
    if not isinstance(e_consts, list): e_consts = []

    merged_constants = c_consts.copy()
    existing_const_names = {c["name"] for c in c_consts if isinstance(c, dict) and "name" in c}
    for ec in e_consts:
        if isinstance(ec, dict) and ec.get("name") not in existing_const_names:
            merged_constants.append(ec)

    c_preds = _normalize_predicate_list(claim_logic.get("predicates", []))
    e_preds = _normalize_predicate_list(evidence_logic.get("new_predicates", []))

    merged_predicates = c_preds.copy()
    existing_pred_names = {p["name"] for p in c_preds}
    for ep in e_preds:
        if ep["name"] not in existing_pred_names:
            merged_predicates.append(ep)

    is_strict = claim_logic.get("is_strict_logic", True) and evidence_logic.get("is_strict_logic", True)
    is_count_claim = claim_logic.get("is_count_claim", False)
    count_spec = claim_logic.get("count_spec")  # <-- FIELD BI MAT O BAN GOC

    notes = []
    if claim_logic.get("ambiguity_note"): notes.append(f"Claim: {claim_logic['ambiguity_note']}")
    if evidence_logic.get("ambiguity_note"): notes.append(f"Evidence: {evidence_logic['ambiguity_note']}")

    if is_count_claim and not count_spec:
        notes.append("WARNING: is_count_claim=True nhung count_spec rong -- LLM khong tuan thu format")
        is_strict = False

    all_formula_parts = [claim_logic.get("claim_formula", ""), claim_logic.get("secondary_formula", "")]
    all_formula_parts += [f if isinstance(f, str) else "" for f in evidence_logic.get("evidence_formulas", [])]
    if isinstance(count_spec, dict) and isinstance(count_spec.get("filter_template"), str):
        all_formula_parts.append(count_spec["filter_template"]) 
    formulas_str = " ".join(filter(None, all_formula_parts))

    warnings = []
    _check_arity_consistency(merged_predicates, formulas_str, warnings)
    _check_numeric_sort_consistency(merged_predicates, formulas_str, warnings)

    if warnings:
        notes.append("Validation: " + " | ".join(warnings))
        is_strict = False  

    return {
        "is_strict_logic": is_strict,
        "is_count_claim": is_count_claim,
        "count_spec": count_spec,
        "ambiguity_note": " | ".join(notes),
        "sorts": merged_sorts,
        "constants": merged_constants,
        "predicates": merged_predicates,
        "extracted_elements": evidence_logic.get("extracted_elements", []),
        "evidence_formulas": evidence_logic.get("evidence_formulas", []),
        "claim_formula": claim_logic.get("claim_formula"),
        "claim_type": claim_logic.get("claim_type", "ATTRIBUTE"),
        "secondary_formula": claim_logic.get("secondary_formula", "")
    }


def call_gemma_llm(client, prompt):
    config = types.GenerateContentConfig(
        system_instruction="You are a STRICT First-Order Logic parser. You output ONLY valid JSON. You NEVER hallucinate.",
        temperature=0.0,
        max_output_tokens=8192)

    for attempt in range(8):
        try:
            response = client.models.generate_content(model='gemma-4-31b-it', contents=prompt, config=config)
            if not response or response.text is None:
                time.sleep(2)
                continue

            clean_json = re.sub(r"^```json\n?|^```\n?|```$", "", response.text.strip(), flags=re.MULTILINE)
            return safe_parse_llm_json(clean_json.strip())

        except Exception as e:
            error_msg = str(e).lower()
            if any(x in error_msg for x in ["413", "400", "too large"]): return {"error": "413"}
            time.sleep(2 ** attempt)
    return None

def run_formalize_flow(call_llm, claim, evidence):
    print("    -> Step 1: Formalizing Claim...")
    claim_logic = call_llm(build_formalize_claim_prompt(claim))
    if not claim_logic or isinstance(claim_logic, str): return None

    print("    -> Step 2: Extracting Evidence...")
    evidence_logic = call_llm(build_formalize_evidence_prompt(claim, claim_logic, evidence))
    if not evidence_logic or isinstance(evidence_logic, str): return None

    return merge_formalization(claim_logic, evidence_logic)

def run_large_dataset(client, df_test, save_path = None):
    os.makedirs("checkpoints", exist_ok=True)
    if os.path.exists(save_path):
        df_test = pd.read_csv(save_path)
    else:
        if 'logic_dict' not in df_test.columns: df_test['logic_dict'] = None
        if 'status' not in df_test.columns: df_test['status'] = "PENDING"

    success_count = 0
    call_llm_fn = lambda prompt: call_gemma_llm(client, prompt)

    for index, row in df_test.iterrows():
        # Bỏ qua các dòng đã SUCCESS hoặc là Lỗi Data Quá Lớn
        if row.get('status') in ["SUCCESS", "ERROR_413"]:
            continue

        print(f"\n[Row {index}] Claim ID: {row['id']}")

        evidence_text = str(row['final_evidence'])
        if len(evidence_text) > 8000:
            evidence_text = evidence_text[:8000] + " ... [TRUNCATED]"

        result_dict = run_formalize_flow(call_llm_fn, row['claim'], evidence_text)

        if result_dict:
            if result_dict.get("error") == "413":
                df_test.at[index, 'status'] = "ERROR_413"
            else:
                df_test.at[index, 'logic_dict'] = json.dumps(result_dict, ensure_ascii=False)
                df_test.at[index, 'status'] = "SUCCESS"
                success_count += 1
        else:
            df_test.at[index, 'status'] = "ERROR_JSON"

        df_test.to_csv(save_path, index=False)
        time.sleep(10) # Tránh Rate Limit

    print(f"\nCOMPLETE. Processed: {success_count} claims")
    return df_test

def main():
    df = pd.read_csv(path_processed_data)
    df_extracted = run_large_dataset(client, df, save_path= path_fol_data)

if __name__ == "__main__":
    main()