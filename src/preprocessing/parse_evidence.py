import sqlite3
import json
import re
from typing import Any
import ast
from config import path_database, path_data, path_processed_data


def safe_parse_evidence(evidence_raw) -> list[dict]:
    if isinstance(evidence_raw, list):
        return evidence_raw
    if not isinstance(evidence_raw, str):
        raise TypeError(f"evidence phải là list hoặc str, nhận: {type(evidence_raw)}")

    # ── 1. json.loads thẳng (double-quote JSON) ──────────────────────────────
    try:
        result = json.loads(evidence_raw)
        if isinstance(result, list):
            return result
    except (json.JSONDecodeError, ValueError):
        pass

    # ── 2. ast.literal_eval thẳng (Python repr ASCII-safe) ───────────────────
    try:
        result = ast.literal_eval(evidence_raw)
        if isinstance(result, list):
            return result
    except (ValueError, SyntaxError):
        pass

    # ── 3. Normalize single→double quotes then json.loads ─────────────────────
    try:
        s = evidence_raw

        # Python literals -> JSON literals
        s = re.sub(r'\bTrue\b',  'true',  s)
        s = re.sub(r'\bFalse\b', 'false', s)
        s = re.sub(r'\bNone\b',  'null',  s)

       
        s = re.sub(r"(?<=[,:[\s(])'", '"', s)   # opening quote
        s = re.sub(r"'(?=[,:[}}\s)])",  '"', s)   # closing quote
        # Edge cases: ' at the start or in the end of the string
        if s.startswith("'"):
            s = '"' + s[1:]
        if s.endswith("'"):
            s = s[:-1] + '"'

        result = json.loads(s)
        if isinstance(result, list):
            return result
    except (json.JSONDecodeError, ValueError):
        pass

    try:
        def sq_to_dq(m):
            inner = m.group(1).replace('"', '\"')
            return f'"{inner}"'

        s = re.sub(r"'([^']*)'", sq_to_dq, evidence_raw)
        s = re.sub(r'\bTrue\b',  'true',  s)
        s = re.sub(r'\bFalse\b', 'false', s)
        s = re.sub(r'\bNone\b',  'null',  s)
        result = json.loads(s)
        if isinstance(result, list):
            return result
    except (json.JSONDecodeError, ValueError):
        pass

    raise ValueError(
        "Không thể parse evidence string.\n"
        "Gợi ý: Đảm bảo trường 'evidence' trong dataset chưa bị corrupt.\n"
        f"50 ký tự đầu: {evidence_raw[:50]!r}"
    )


# ══════════════════════════════════════════════════════════════
# ID PARSER
# ══════════════════════════════════════════════════════════════

def _parse_id(element_id: str) -> tuple[str, str, list[int]]:
    type_patterns = [
        "header_cell", "sentence", "cell", "item", "section", "title", "list", "table", "table_caption"
    ]
    for t in type_patterns:
        pattern = rf"^(.+)_({re.escape(t)})((?:_\d+)*)$"
        m = re.match(pattern, element_id)
        if m:
            title   = m.group(1)
            etype   = m.group(2)
            idx_str = m.group(3)
            indices = [int(x) for x in idx_str.split("_") if x]
            return title, etype, indices
    raise ValueError(f"Không parse được element_id: {element_id!r}")


# ══════════════════════════════════════════════════════════════
# DB ACCESS
# ══════════════════════════════════════════════════════════════

def _get_article(cursor: sqlite3.Cursor, title: str) -> dict | None:
    cursor.execute("SELECT data FROM wiki WHERE id = ?", (title,))
    row = cursor.fetchone()
    if row is None:
        return None
    return json.loads(row[0])


# ══════════════════════════════════════════════════════════════
# ELEMENT EXTRACTORS
# ══════════════════════════════════════════════════════════════

def _extract_sentence(article: dict, indices: list[int]) -> str:
    key = f"sentence_{indices[0]}"
    return str(article.get(key, f"[{key} not found]"))


def _extract_title(article: dict, _indices: list[int]) -> str:
    return str(article.get("title", "[title not found]"))


def _extract_section(article: dict, indices: list[int]) -> str:
    key = f"section_{indices[0]}"
    sec = article.get(key)
    if sec is None:
        return f"[{key} not found]"
    return str(sec.get("value", sec))


def _extract_cell(article: dict, indices: list[int], is_header: bool = False) -> str:
    """indices = [table_idx, row_idx, col_idx]"""
    table_idx, row_idx, col_idx = indices
    prefix    = "header_cell" if is_header else "cell"
    table_key = f"table_{table_idx}"
    table_obj = article.get(table_key)
    if table_obj is None:
        return f"[{table_key} not found]"

    target_suffix = f"{prefix}_{table_idx}_{row_idx}_{col_idx}"
    for row in table_obj.get("table", []):
        for cell in row:
            if cell.get("id", "").endswith(target_suffix):
                return str(cell.get("value", ""))
    return f"[{prefix}_{table_idx}_{row_idx}_{col_idx} not found]"

def _extract_table_caption(article: dict, indices: list[int]) -> str:
    """indices = [table_idx]"""
    table_idx = indices[0]
    table_key = f"table_{table_idx}"
    table_obj = article.get(table_key)
    if table_obj is None:
        return f"[{table_key} not found]"
    return str(table_obj.get("caption", f"[table_caption_{table_idx} not found]"))


def _extract_item(article: dict, indices: list[int]) -> str:
    """indices = [list_idx, item_idx]"""
    list_idx, item_idx = indices[0], indices[1]
    list_key = f"list_{list_idx}"
    list_obj = article.get(list_key)
    if list_obj is None:
        return f"[{list_key} not found]"

    target_suffix = f"item_{list_idx}_{item_idx}"
    for it in list_obj.get("list", []):
        if it.get("id", "").endswith(target_suffix):
            return str(it.get("value", ""))
    return f"[item_{list_idx}_{item_idx} not found]"


def _extract_element(cursor: sqlite3.Cursor, element_id: str) -> str:
    title, etype, indices = _parse_id(element_id)
    article = _get_article(cursor, title)
    if article is None:
        return f"[article '{title}' not found]"

    dispatch = {
        "title":       _extract_title,
        "sentence":    _extract_sentence,
        "section":     _extract_section,
        "cell":        lambda a, i: _extract_cell(a, i, is_header=False),
        "header_cell": lambda a, i: _extract_cell(a, i, is_header=True),
        "item":        _extract_item,
        "table_caption": _extract_table_caption,
    }
    fn = dispatch.get(etype)
    if fn == None:
        return f"[unsupported type '{etype}']"
    return fn(article, indices)



class FeverousRetriever:
   
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._conn: sqlite3.Connection | None = None

    def __enter__(self):
        self.connect(); return self

    def __exit__(self, *_):
        self.close()

    def connect(self):
        self._conn = sqlite3.connect(self.db_path)

    def close(self):
        if self._conn:
            self._conn.close()
            self._conn = None

    def _cursor(self) -> sqlite3.Cursor:
        if self._conn is None:
            self.connect()
        return self._conn.cursor()

    # ── core ──────────────────────────────────────────────────

    def retrieve_element(self, element_id: str) -> str:
        """Trả về text của 1 element_id."""
        return _extract_element(self._cursor(), element_id)

    def retrieve_evidence(
        self,
        evidence: dict,
        include_context: bool = True,
        sep: str = " | ",
    ) -> str:

        cursor = self._cursor()
        parts: list[str] = []

        for elem_id in evidence.get("content", []):
            if include_context:
                ctx_ids = evidence.get("context", {}).get(elem_id, [])
                ctx_vals = [
                    v for cid in ctx_ids
                    if not (v := _extract_element(cursor, cid)).startswith("[")
                ]
                if ctx_vals:
                    parts.append(f"[CTX: {' > '.join(ctx_vals)}]")

            parts.append(_extract_element(cursor, elem_id))

        return sep.join(parts)

    def retrieve_all_evidences(
        self,
        evidence_list,                  # list[dict] hoặc str
        include_context: bool = True,
        evidence_sep: str = "\n---\n",
        element_sep: str = " | ",
    ) -> str:
        parsed = safe_parse_evidence(evidence_list)
        blocks = []
        for i, ev in enumerate(parsed):
            text = self.retrieve_evidence(ev, include_context, element_sep)
            blocks.append(f"[Evidence {i+1}]\n{text}")
        return evidence_sep.join(blocks)

    def retrieve_from_json_row(
        self,
        row: dict,
        include_context: bool = True,
    ) -> dict[str, Any]:
        """
        Nhận 1 row từ JSON/DataFrame, trả về dict kết quả với evidence đã trích xuất.
        """
        return {
            "id":                 row.get("id"),
            "claim":              row.get("claim"),
            "label":              row.get("label"),
            "challenge":          row.get("challenge"),
            "retrieved_evidence": self.retrieve_all_evidences(
                row.get("evidence", []), include_context
            ),
        }


def retrieve_evidence_from_db(
    db_path: str,
    evidence_list,
    include_context: bool = True,
) -> str:
    with FeverousRetriever(db_path) as r:
        return r.retrieve_all_evidences(evidence_list, include_context)

def main(df, db_path, include_context = True):
    print('Parsing evidence.....')
    df['evidence_norm'] = df['evidence'].apply(safe_parse_evidence)
    print('Start retrieving evidence from database...')
    df['final_evidence'] =  df['evidence_norm'].apply(lambda x: retrieve_evidence_from_db(db_path=db_path, x=x, include_context = include_context))
    df.to_csv(path_processed_data, index=False)



if __name__=="__main__":
    main()