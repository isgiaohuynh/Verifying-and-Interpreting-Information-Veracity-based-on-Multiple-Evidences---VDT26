import re

try:
    from word2number import w2n
    _HAS_W2N = True
except ImportError:
    _HAS_W2N = False

# Tu khoa toan tu, uu tien khop cum dai truoc (vd "at least" truoc "least")
_OP_KEYWORDS = [
    (r"\bat least\b|\bno fewer than\b|\bminimum of\b", ">="),
    (r"\bat most\b|\bno more than\b|\bno greater than\b", "<="),
    (r"\bmore than\b|\bgreater than\b|\bover\b|\bexceeds?\b", ">"),
    (r"\bfewer than\b|\bless than\b|\bunder\b", "<"),
    (r"\bexactly\b|\bprecisely\b", "=="),
]

_NUMBER_WORD_RE = re.compile(
    r"\b(zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|"
    r"thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand)"
    r"(?:[\s-](?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|"
    r"thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand))*\b",
    re.IGNORECASE,
)
_DIGIT_RE = re.compile(r"\b\d+\b")


def _is_year_like(digit_str: str) -> bool:
    return len(digit_str) == 4 and 1000 <= int(digit_str) <= 2100


def recover_operator(claim_text: str) -> str:
    low = claim_text.lower()
    for pattern, op in _OP_KEYWORDS:
        if re.search(pattern, low):
            return op
    return "=="


def recover_target(claim_text: str):
    digit_matches = _DIGIT_RE.findall(claim_text)
    candidates = [int(d) for d in digit_matches if not _is_year_like(d)]
    if candidates:
        return candidates[0]

    if _HAS_W2N:
        m = _NUMBER_WORD_RE.search(claim_text)
        if m:
            try:
                return w2n.word_to_num(m.group(0))
            except ValueError:
                pass

    return None


def recover_count_spec(claim_text: str):
    target = recover_target(claim_text)
    if target is None:
        return None, None
    operator = recover_operator(claim_text)
    return operator, target
