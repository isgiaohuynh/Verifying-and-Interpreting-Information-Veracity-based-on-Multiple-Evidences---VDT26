from z3 import Solver, Not, sat, unsat, unknown, IntVal
from src.formalize.normalize import Z3EnvBuilder
from src.formalize.rewrite import full_rewrite
from src.formalize.count_recovery import recover_count_spec
from src.formalize.distinctness import build_distinctness_axioms

Z3_TIMEOUT_MS = 5000
_OPS_PY = {
    "==": lambda a, b: a == b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
    "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
}


def handle_count_claim(ld: dict, claim_text: str, warnings: list):
    """Xu ly rieng claim dang dem (is_count_claim=True).
    Tra ve (verdict, status, detail). status: 'SOLVED' hoac ma loi."""
    count_spec = ld.get("count_spec")
    extracted = ld.get("extracted_elements") or []

    # BUG DA SUA: ban goc thieu isinstance(count_spec, dict) -- neu count_spec
    # la list (da gap tren du lieu that, id=73855), "count_spec.get(...)" se
    # crash AttributeError ngay lap tuc thay vi fallback nhe nhang.
    if isinstance(count_spec, dict) and count_spec.get("target") is not None and count_spec.get("operator") in _OPS_PY:
        operator, target = count_spec["operator"], count_spec["target"]
    else:
        operator, target = recover_count_spec(claim_text or "")
        if operator is not None:
            warnings.append(f"count_spec thieu/loi -> phuc hoi tu claim text: operator={operator}, target={target}")

    if not extracted:
        return None, "COUNT_DATA_MISSING", "is_count_claim=True nhung extracted_elements rong -- can chay lai LLM buoc evidence"
    if target is None:
        return None, "COUNT_TARGET_UNRECOVERABLE", f"khong xac dinh duoc so dich (target) tu count_spec lan claim text: '{claim_text[:100]}'"

    n = len(extracted)
    try:
        s = Solver(); s.set("timeout", Z3_TIMEOUT_MS)
        s.add(_OPS_PY[operator](IntVal(n), IntVal(target)))
        r = s.check()
    except Exception as e:
        return None, "Z3_RUNTIME_ERROR", f"{type(e).__name__}: {e}"

    if r == unknown:
        return None, "Z3_TIMEOUT", ""
    warnings.append(f"count verify bang cardinality: len(extracted_elements)={n} {operator} {target}")
    return ("SUPPORTS" if r == sat else "REFUTES"), "SOLVED", ""


def _build_claim_and_evidence_exprs(ld: dict, builder: Z3EnvBuilder, warnings: list):
    """Dung chung cho handle_formula_claim: dung claim_expr va ev_exprs tu
    logic_dict. Tra ve (claim_expr, ev_exprs, None, None) neu OK, hoac
    (None, None, error_status, error_detail) neu loi."""
    claim_f = ld.get("claim_formula")
    if not claim_f or not isinstance(claim_f, str) or not claim_f.strip():
        return None, None, "EMPTY_CLAIM_FORMULA", "claim_formula rong"

    try:
        claim_rewritten = full_rewrite(claim_f, builder, ld.get("extracted_elements"), warnings)
        if claim_rewritten is None:
            return None, None, "COUNT_DOMAIN_MISSING", "Can extracted_elements de rewrite Count(...) (schema cu) nhung khong co"
        claim_expr = eval(claim_rewritten, {"__builtins__": {}}, builder.env)
    except Exception as e:
        return None, None, "PARSE_FAIL_CLAIM", f"{type(e).__name__}: {e} | formula={claim_f[:200]}"

    ev_exprs = []
    for ef in (ld.get("evidence_formulas") or []):
        if not isinstance(ef, str) or not ef.strip():
            continue
        try:
            ef_rewritten = full_rewrite(ef, builder, ld.get("extracted_elements"), warnings)
            if ef_rewritten is None:
                continue
            ev_exprs.append(eval(ef_rewritten, {"__builtins__": {}}, builder.env))
        except Exception as e:
            warnings.append(f"evidence_formula bo qua (loi parse): '{ef[:80]}' -> {type(e).__name__}: {e}")
            continue

    return claim_expr, ev_exprs, None, None


def handle_formula_claim(ld: dict, builder: Z3EnvBuilder, warnings: list):
    """Xu ly rieng claim co claim_formula dang cong thuc tu do (khong phai
    count). Chuan hoa + chay entailment 2 chieu qua Z3 Solver.
    Tra ve (verdict, status, detail)."""
    claim_expr, ev_exprs, err_status, err_detail = _build_claim_and_evidence_exprs(ld, builder, warnings)
    if err_status:
        return None, err_status, err_detail

    # Distinct(): cac hang so cung 1 sort mac dinh KHONG duoc Z3 coi la khac
    # nhau -- neu khong them axiom nay, cac claim phu dinh (Not(x==A)) hay
    # bi tra ve NEI oan du evidence khang dinh x bang 1 gia tri thu 3 hoan
    # toan khac A (case thuc: id=90380). Loai tru cap da == tuong minh
    # trong chinh claim/evidence (case thuc: id=75829).
    distinct_axioms = build_distinctness_axioms(
        builder, formula_texts=[ld.get("claim_formula")] + (ld.get("evidence_formulas") or [])
    )

    try:
        s1 = Solver(); s1.set("timeout", Z3_TIMEOUT_MS)
        s1.add(*ev_exprs); s1.add(*distinct_axioms); s1.add(Not(claim_expr))
        r1 = s1.check()

        s2 = Solver(); s2.set("timeout", Z3_TIMEOUT_MS)
        s2.add(*ev_exprs); s2.add(*distinct_axioms); s2.add(claim_expr)
        r2 = s2.check()
    except Exception as e:
        return None, "Z3_RUNTIME_ERROR", f"{type(e).__name__}: {e}"

    if r1 == unknown or r2 == unknown:
        return None, "Z3_TIMEOUT", "solver tra ve unknown (het timeout)"

    if r1 == unsat and r2 == sat:
        return "SUPPORTS", "SOLVED", ""
    elif r2 == unsat and r1 == sat:
        return "REFUTES", "SOLVED", ""
    elif r1 == unsat and r2 == unsat:
        return None, "EVIDENCE_CONTRADICTION", "evidence_formulas tu mau thuan nhau (UNSAT ca 2 chieu)"
    else:
        return "NOT ENOUGH INFO", "SOLVED", ""


def compile_and_solve(ld: dict, claim_text: str = ""):
    """Dispatch theo is_count_claim. is_strict_logic=False -> bo qua Z3 HOAN
    TOAN (khong con SOLVED_LOW_CONFIDENCE), chuyen thang cho LLM fallback."""
    warnings = []

    if not ld.get("is_strict_logic", True):
        return {
            "verdict": None,
            "pipeline_status": "SKIPPED_NOT_STRICT",
            "detail": "is_strict_logic=False -> bo qua Z3, chuyen thang cho LLM fallback",
            "warnings": warnings,
        }

    builder = Z3EnvBuilder(ld)
    if builder.errors:
        warnings.extend(builder.errors)

    if ld.get("is_count_claim"):
        verdict, status, detail = handle_count_claim(ld, claim_text, warnings)
    else:
        verdict, status, detail = handle_formula_claim(ld, builder, warnings)

    return {"verdict": verdict, "pipeline_status": status, "detail": detail, "warnings": warnings}
