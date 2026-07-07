import re
from z3 import Distinct

_EQ_PAIR_RE = re.compile(r"\b(\w+)\s*==\s*(\w+)\b")


def _find_asserted_equal_pairs(formula_texts):
    """Quet cac chuoi cong thuc, tim moi cap dinh danh xuat hien dang
    'A == B' (ca 2 phia deu la ten, khong phai so) -- tra ve set cac
    frozenset({A, B}) da duoc khang dinh bang nhau tuong minh."""
    pairs = set()
    for text in formula_texts:
        if not isinstance(text, str):
            continue
        for m in _EQ_PAIR_RE.finditer(text):
            a, b = m.group(1), m.group(2)
            if a.replace(".", "").replace("-", "").isdigit() or b.replace(".", "").replace("-", "").isdigit():
                continue  # so sanh voi so, khong phai 2 hang so dinh danh
            pairs.add(frozenset((a, b)))
    return pairs


def build_distinctness_axioms(builder, formula_texts=None):
    """Tra ve list cac Z3 BoolRef Distinct(a, b) -- moi cap 1 axiom rieng
    (thay vi 1 axiom gom nhom) de co the LOAI TRU dung cap da duoc khang
    dinh bang nhau tuong minh trong claim/evidence, tranh mau thuan gia
    (case id=75829)."""
    formula_texts = formula_texts or []
    equal_pairs = _find_asserted_equal_pairs(formula_texts)

    by_sort = {}
    numeric_sorts = {
        str(builder.sort_objs.get("Int")),
        str(builder.sort_objs.get("Real")),
        str(builder.sort_objs.get("Bool")),
    }

    for name, obj in builder.env.items():
        try:
            if not hasattr(obj, "decl"):
                continue
            decl = obj.decl()
            if decl.arity() != 0:
                continue
            s = obj.sort()
            if str(s) in numeric_sorts:
                continue
            by_sort.setdefault(str(s), []).append((name, obj))
        except Exception:
            continue

    axioms = []
    for consts in by_sort.values():
        for i in range(len(consts)):
            for j in range(i + 1, len(consts)):
                name_i, obj_i = consts[i]
                name_j, obj_j = consts[j]
                if frozenset((name_i, name_j)) in equal_pairs:
                    continue
                axioms.append(Distinct(obj_i, obj_j))
    return axioms
