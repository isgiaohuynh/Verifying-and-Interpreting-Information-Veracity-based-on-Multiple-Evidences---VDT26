import re
from z3 import (
    And, Or, Not, Implies, If, Sum, Distinct, ForAll, Exists,
    IntSort, RealSort, BoolSort, DeclareSort, Const, Function,
)

SORT_ALIASES = {"Integer": "Int"}
BUILTIN_SORTS = {"Bool"}  


def sanitize_id(name: str) -> str:
    if name is None:
        return "_None"
    name = str(name).strip()
    name = re.sub(r"[^\w]", "_", name)
    if re.match(r"^\d", name):
        name = "_" + name
    if name == "":
        name = "_empty"
    return name


def fix_paren_balance(s: str) -> str:
    """Luoi an toan: neu formula lech dung 1 dau ngoac (thua hoac thieu) --
    loi rat pho bien khi LLM dem nham do sau long nhau trong cong thuc dai
    nhieu And()/Or() long nhau -- tu dong sua thay vi de crash SyntaxError.
    Da xac nhan bang case thuc te (id=60878): claim_formula co 23 dau '('
    nhung 24 dau ')' -- thua dung 1 dau dong o cuoi chuoi.
    CHI sua khi lech dung 1 (rui ro thap). Neu lech > 1, KHONG doan mo --
    tra ve nguyen ban de bao loi ro rang hon la sua sai thanh 1 cong thuc
    khac y."""
    if not isinstance(s, str):
        return s
    open_n, close_n = s.count("("), s.count(")")
    diff = open_n - close_n
    if diff == 0:
        return s
    if diff == -1:
        idx = s.rfind(")")
        if idx != -1:
            return s[:idx] + s[idx + 1:]
    elif diff == 1:
        return s + ")"
    return s


def find_balanced_call(text: str, fn_name: str, start: int = 0):
    m = re.compile(r"\b" + re.escape(fn_name) + r"\s*\(").search(text, start)
    if not m:
        return None
    open_paren = m.end() - 1
    depth = 0
    for i in range(open_paren, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return m.start(), i + 1, text[open_paren + 1:i]
    return None


def split_top_level(s: str):
    parts, depth, cur = [], 0, ""
    for ch in s:
        if ch == "(":
            depth += 1; cur += ch
        elif ch == ")":
            depth -= 1; cur += ch
        elif ch == "," and depth == 0:
            parts.append(cur.strip()); cur = ""
        else:
            cur += ch
    if cur.strip():
        parts.append(cur.strip())
    return parts


class NormalizationError(Exception):
    pass


class Z3EnvBuilder:

    def __init__(self, ld: dict):
        self.ld = ld
        self.sort_objs = {"Int": IntSort(), "Real": RealSort(), "Bool": BoolSort()}
        self.env = {"And": And, "Or": Or, "Not": Not, "Implies": Implies,
                    "If": If, "Sum": Sum, "Distinct": Distinct,
                    "ForAll": ForAll, "Exists": Exists}
        self.pred_arg_sorts = {}
        self.errors = []
        self._build()

    def _resolve_sort_name(self, name):
        return SORT_ALIASES.get(name, name)

    def _build(self):
        ld = self.ld
        for s in ld.get("sorts", []) or []:
            s = self._resolve_sort_name(s)
            if s not in self.sort_objs:
                try:
                    self.sort_objs[s] = DeclareSort(s)
                except Exception as e:
                    self.errors.append(f"cannot declare sort {s}: {e}")

        for c in ld.get("constants", []) or []:
            if not isinstance(c, dict) or "name" not in c:
                continue
            raw_name = c["name"]
            name = sanitize_id(raw_name)
            sort_name = self._resolve_sort_name(c.get("sort", "Int"))
            z3sort = self.sort_objs.get(sort_name)
            if z3sort is None:
                z3sort = DeclareSort(sort_name)
                self.sort_objs[sort_name] = z3sort
                self.errors.append(f"WARN: auto-declared missing sort '{sort_name}' for const {raw_name}")
            if name not in self.env:
                self.env[name] = Const(name, z3sort)

        # Fix F (MOI): mot so predicate duoc khai bao "returns": "Int" nhung
        # thuc te bi so sanh voi so THAP PHAN trong cong thuc (vd phan tram
        # phieu bau 40.1%) -- Z3 khong the cho 1 bieu thuc Int bang 1 so thap
        # phan, nen evidence tu no da UNSAT gia tao (da xac nhan tren case
        # thuc: id=32650, predicate "votes" khai Int nhung gia tri la 40.1,
        # 51.6...). Quet truoc formula text, neu thay predicate bi so sanh
        # voi so thap phan thi tu dong nang Int -> Real cho predicate do.
        _all_formula_text = " ".join(
            [ld.get("claim_formula") or ""] + [f for f in (ld.get("evidence_formulas") or []) if isinstance(f, str)]
        )
        _decimal_compared_preds = set()
        for p in ld.get("predicates", []) or []:
            if isinstance(p, dict) and p.get("name"):
                pat = re.compile(re.escape(p["name"]) + r"\([^()]*\)\s*(?:==|<=|>=|<|>)\s*-?\d+\.\d+")
                if pat.search(_all_formula_text):
                    _decimal_compared_preds.add(p["name"])

        for p in ld.get("predicates", []) or []:
            if not isinstance(p, dict):
                continue
            name = p.get("name")
            if not name:
                continue
            args = p.get("args", []) or []
            ret = self._resolve_sort_name(p.get("returns", "Bool"))
            if ret == "Int" and name in _decimal_compared_preds:
                ret = "Real"
                self.errors.append(f"WARN: predicate '{name}' khai Int nhung bi so sanh voi so thap phan -> tu nang len Real")
            try:
                arg_sorts = []
                for a in args:
                    a = self._resolve_sort_name(a)
                    if a not in self.sort_objs:
                        self.sort_objs[a] = DeclareSort(a)
                        self.errors.append(f"WARN: auto-declared missing sort '{a}' for predicate {name} arg")
                    arg_sorts.append(self.sort_objs[a])
                ret_sort = self.sort_objs.get(ret, BoolSort())
                self.env[name] = Function(name, *arg_sorts, ret_sort) if arg_sorts else Const(name, ret_sort)
                self.pred_arg_sorts[name] = arg_sorts
            except Exception as e:
                self.errors.append(f"predicate {name} build failed: {e}")

    def declare_var(self, var_name: str, sort_hint=None):
        """Khai bao 1 bound variable (dung cho ForAll/Exists/Count) neu chua co."""
        var_name_s = sanitize_id(var_name)
        if var_name_s in self.env:
            return var_name_s
        sort = sort_hint if sort_hint is not None else self.sort_objs.get("Int")
        self.env[var_name_s] = Const(var_name_s, sort)
        return var_name_s

    def guess_sort_from_usage(self, var: str, context_str: str):
        """Doan sort cua 1 bound var bang cach tim vi tri no xuat hien lam arg
        cua 1 predicate da biet arg-sort."""
        for pm in re.finditer(r"(\w+)\(([^()]*)\)", context_str):
            pname, args_str = pm.group(1), pm.group(2)
            if pname not in self.pred_arg_sorts:
                continue
            arg_names = [a.strip() for a in split_top_level(args_str)]
            if var in arg_names:
                idx = arg_names.index(var)
                sorts = self.pred_arg_sorts[pname]
                if idx < len(sorts):
                    return sorts[idx]
        return None
