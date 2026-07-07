import re
import json

try:
    from json_repair import repair_json
    _HAS_JSON_REPAIR = True
except ImportError:
    _HAS_JSON_REPAIR = False
    def repair_json(text):
        return text

def safe_parse_llm_json(text):
    if not text or not isinstance(text, str):
        return None

    text = text.strip()
    text = re.sub(r"^```(?:json)?\n?", "", text)
    text = re.sub(r"\n?```$", "", text)

    lines = []
    for line in text.split('\n'):
        line = re.sub(r'//.*$', '', line)
        line = re.sub(r'#.*$', '', line)
        lines.append(line)
    text = '\n'.join(lines)

    text = re.sub(r',(\s*[}\]])', r'\1', text)

    if _HAS_JSON_REPAIR:
        try:
            text = repair_json(text)
        except Exception:
            pass

    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        print(f"JSON parse error: {e}")
        print(f"  Input text (first 200 chars): {text[:200]}")
        return None
    except Exception as e:
        print(f"Unexpected error parsing JSON: {e}")
        return None