import json
import re
import time
import pandas as pd
import os
from google.genai import types

try:
    from json_repair import repair_json
except ImportError:
    def repair_json(text): return text

APOSTROPHE_RE = re.compile(r"(?<=[A-Za-z0-9])'(?=[A-Za-z0-9])")
NUMERIC_SORTS = {"Int", "Integer", "Real"}

def _sanitize_apostrophes(text):
    if not isinstance(text, str): return text
    return APOSTROPHE_RE.sub("", text)

def _sanitize_recursive(obj):
    if isinstance(obj, str): return _sanitize_apostrophes(obj)
    if isinstance(obj, list): return [_sanitize_recursive(x) for x in obj]
    if isinstance(obj, dict): return {k: _sanitize_recursive(v) for k, v in obj.items()}
    return obj

def _normalize_predicate_list(preds):
    out = []
    for p in preds:
        if isinstance(p, dict) and "name" in p:
            args = p.get("args", [])
            if not isinstance(args, list): args = []
            out.append({"name": p["name"], "args": args, "returns": p.get("returns", "Bool")})
        elif isinstance(p, str):
            m = re.match(r'(\w+)\(([^)]*)\)', p.strip())
            if m:
                name = m.group(1)
                args = [a.strip() for a in m.group(2).split(',') if a.strip()]
                out.append({"name": name, "args": args, "returns": "Bool"})
    return out

def _check_arity_consistency(predicates, formulas_str, warnings):
    for p in predicates:
        name, declared_arity = p["name"], len(p["args"])
        for m in re.finditer(fr'\b{re.escape(name)}\s*\(([^()]*)\)', formulas_str):
            called_arity = len([a for a in m.group(1).split(',') if a.strip()])
            if called_arity != declared_arity:
                warnings.append(f"[ARITY MISMATCH] '{name}' khai báo {declared_arity} param nhưng gọi {called_arity}")

def _check_numeric_sort_consistency(predicates, formulas_str, warnings):
    num_re = re.compile(r'^-?\d+(\.\d+)?$')
    for p in predicates:
        name = p["name"]
        for m in re.finditer(fr'\b{re.escape(name)}\s*\(([^()]*)\)', formulas_str):
            parts = [a.strip() for a in m.group(1).split(',')]
            for i, val in enumerate(parts):
                if num_re.match(val) and i < len(p["args"]) and p["args"][i] not in NUMERIC_SORTS:
                    warnings.append(f"[SORT MISMATCH] '{name}' vị trí {i} nhận số '{val}' nhưng sort là '{p['args'][i]}'")

