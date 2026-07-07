import re
from z3 import Sum, If, IntVal
from src.formalize.normalize import (
    sanitize_id, find_balanced_call, split_top_level, Z3EnvBuilder, fix_paren_balance
)

QUANT_RE = re.compile(r"\b(ForAll|Exists)\(\s*\[?\s*(\w+)\s*\]?\s*,")
OP_RE = re.compile(r"^\s*(==|>=|<=|>|<|!=)\s*(-?\d+(?:\.\d+)?)")


def wrap_bare_bool_ops(s: str) -> str:
    if not isinstance(s, str) or not s.strip():
        return s
    for kw, fn in (("And", "And"), ("Or", "Or")):
        depth = 0
        segments = []
        last = 0
        i = 0
        found_any = False
        n = len(s)
        klen = len(kw)
        while i < n:
            c = s[i]
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
            elif depth == 0 and s[i:i + klen] == kw:
                before_ok = (i == 0) or not (s[i - 1].isalnum() or s[i - 1] == "_")
                after_ok = (i + klen == n) or not (s[i + klen].isalnum() or s[i + klen] == "_")
                if before_ok and after_ok:
                    segments.append(s[last:i].strip())
                    last = i + klen
                    found_any = True
                    i += klen
                    continue
            i += 1
        segments.append(s[last:].strip())
        segments = [seg for seg in segments if seg]
        if found_any and len(segments) > 1:
            s = f"{fn}(" + ", ".join(segments) + ")"
    return s


def sanitize_formula_text(s: str) -> str:
    if not isinstance(s, str):
        return s

    def repl(m):
        inner = m.group(1)
        parts = split_top_level(inner)
        fixed_parts = []
        for p in parts:
            p = p.strip()
            if re.match(r'^[\d\.\-]+$', p):  # so nguyen/thuc
                fixed_parts.append(p)
            elif re.match(r'^(True|False)$', p):
                fixed_parts.append(p)
            elif re.match(r'^[\w\s]+$', p):  # identifier (co the co khoang trang)
                fixed_parts.append(sanitize_id(p))
            else:
                fixed_parts.append(p)  # bieu thuc con (vd nested call, so sanh) -- giu nguyen, se duoc xu ly de quy o buoc khac
        return "(" + ", ".join(fixed_parts) + ")"

    # chi ap dung cho cap ngoac khong chua ngoac con (innermost), lap lai toi khi on dinh
    prev = None
    cur = s
    for _ in range(10):
        prev = cur
        cur = re.sub(r"\(([^()]*)\)", repl, cur)
        if cur == prev:
            break
    return cur


def auto_declare_quantifier_vars(formula: str, builder: Z3EnvBuilder):
    added = []
    for m in QUANT_RE.finditer(formula):
        var = m.group(2)
        var_s = sanitize_id(var)
        if var_s in builder.env:
            continue
        sort = builder.guess_sort_from_usage(var, formula)
        builder.declare_var(var, sort_hint=sort)
        added.append(var_s)
    return added


def find_leftmost_quantifier(text: str, start: int = 0):
    """Tim loi goi ForAll(...)/Exists(...) gan nhat (ben trai nhat) tu vi tri start."""
    best = None
    for fn in ("ForAll", "Exists"):
        found = find_balanced_call(text, fn, start)
        if found and (best is None or found[0] < best[1][0]):
            best = (fn, found)
    return best  


def rewrite_quantifiers(text: str, builder: Z3EnvBuilder, warnings: list) -> str:
    out = text
    search_from = 0
    guard = 0
    while True:
        guard += 1
        if guard > 200:
            warnings.append("rewrite_quantifiers: qua nhieu vong lap, dung som")
            break
        found = find_leftmost_quantifier(out, search_from)
        if not found:
            break
        fn_name, (start, end, inner) = found
        parts = split_top_level(inner)
        if len(parts) < 2:
            warnings.append(f"{fn_name}(...) khong parse duoc args: {inner[:80]}")
            search_from = end
            continue

        body = parts[-1]
        head = parts[:-1]
        body = wrap_bare_bool_ops(body)
        body_rewritten = rewrite_quantifiers(body, builder, warnings)

        vars_, sort_hint_name = [], None
        for p in head:
            p_clean = p.strip().strip("[]").strip()
            if p_clean in builder.sort_objs:
                sort_hint_name = p_clean
            elif p_clean:
                vars_.append(p_clean)

        if not vars_:
            warnings.append(f"{fn_name}(...) khong tim duoc bien bound trong: {inner[:80]}")
            search_from = end
            continue

        sort_hint = builder.sort_objs.get(sort_hint_name) if sort_hint_name else None
        for v in vars_:
            v_hint = sort_hint
            if v_hint is None:
                v_hint = builder.guess_sort_from_usage(v, body_rewritten)
            builder.declare_var(v, sort_hint=v_hint)

        vars_sanitized = ", ".join(sanitize_id(v) for v in vars_)
        new_call = f"{fn_name}([{vars_sanitized}], {body_rewritten})"
        out = out[:start] + new_call + out[end:]
        search_from = start + len(new_call)

    return out


def rewrite_count_calls(formula: str, builder: Z3EnvBuilder, extracted_elements,
                         warnings: list) -> str:
    domain_raw = extracted_elements or []
    domain = [sanitize_id(e) for e in domain_raw]

    idx = 0
    out = formula
    search_from = 0
    while True:
        found = find_balanced_call(out, "Count", search_from)
        if not found:
            break
        start, end, inner = found
        parts = split_top_level(inner)

        var, sort_hint_name, cond = None, None, None
        if len(parts) == 2:
            first = parts[0]
            if ":" in first:
                var, sort_hint_name = [x.strip() for x in first.split(":", 1)]
            else:
                var = first
            cond = parts[1]
        elif len(parts) >= 3:
            var = parts[0]
            maybe_sort = parts[1]
            if maybe_sort in builder.sort_objs:
                sort_hint_name = maybe_sort
                cond = ", ".join(parts[2:])
            else:
                cond = ", ".join(parts[1:])
        else:
            warnings.append(f"Count(...) khong parse duoc args: {inner[:80]}")
            search_from = end
            continue

        if not domain:
            warnings.append("Count(...) can extracted_elements lam domain nhung logic_dict rong -> bo qua claim nay")
            return None

        sort_hint = builder.sort_objs.get(sort_hint_name) if sort_hint_name else None
        if sort_hint is None:
            sort_hint = builder.guess_sort_from_usage(var, cond)

        # de quy: cond co the chua ForAll/Exists/Count long nhau -- xu ly quantifier truoc
        cond_norm = wrap_bare_bool_ops(cond)
        cond_norm = sanitize_formula_text(cond_norm)
        cond_norm = rewrite_quantifiers(cond_norm, builder, warnings)
        nested = find_balanced_call(cond_norm, "Count", 0)
        if nested:
            cond_norm = rewrite_count_calls(cond_norm, builder, extracted_elements, warnings)
            if cond_norm is None:
                return None

        var_s = sanitize_id(var)
        bool_terms = []
        try:
            for elem in domain:
                elem_const_name = elem
                if elem_const_name not in builder.env:
                    builder.declare_var(elem_const_name, sort_hint=sort_hint)
                # thay the token var_s (word boundary) bang ten phan tu domain
                substituted = re.sub(rf"\b{re.escape(var_s)}\b", elem_const_name, cond_norm)
                expr = eval(substituted, {"__builtins__": {}}, builder.env)
                bool_terms.append(If(expr, 1, 0))
        except Exception as e:
            warnings.append(f"Count(...) eval loi khi thay domain: {e}")
            return None

        count_val = Sum(bool_terms) if bool_terms else IntVal(0)
        placeholder = f"__count_{idx}__"
        builder.env[placeholder] = count_val
        idx += 1

        out = out[:start] + placeholder + out[end:]
        search_from = start + len(placeholder)

    return out


def full_rewrite(formula: str, builder: Z3EnvBuilder, extracted_elements, warnings: list):
    if not formula:
        return None
    f = fix_paren_balance(formula)
    if f != formula:
        warnings.append("fix_paren_balance: da tu sua lech 1 dau ngoac trong formula")
    f = wrap_bare_bool_ops(f)
    f = sanitize_formula_text(f)
    f = rewrite_quantifiers(f, builder, warnings)
    f = rewrite_count_calls(f, builder, extracted_elements, warnings)
    return f
