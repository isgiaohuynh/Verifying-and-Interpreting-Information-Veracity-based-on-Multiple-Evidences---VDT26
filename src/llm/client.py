import os
import time
import re
from google import genai
from google.genai import types
from dotenv import load_dotenv

from src.llm.json_parser import safe_parse_llm_json

load_dotenv()

_MODEL_NAME = "gemma-4-31b-it" 

def get_client():
    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise ValueError("GOOGLE_API_KEY chưa được set trong .env")
    return genai.Client(api_key=api_key)


def call_gemma_llm(client, prompt, max_retries=8):
    config = types.GenerateContentConfig(
        system_instruction=(
            "You are a STRICT First-Order Logic parser. "
            "You output ONLY valid JSON. You NEVER hallucinate."
        ),
        temperature=0.0,
        max_output_tokens=8192,
    )

    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(
                model=_MODEL_NAME, contents=prompt, config=config
            )
            if not response or response.text is None:
                time.sleep(2)
                continue

            clean_json = re.sub(
                r"^```json\n?|^```\n?|```$", "", response.text.strip(),
                flags=re.MULTILINE,
            )
            return safe_parse_llm_json(clean_json.strip())

        except Exception as e:
            error_msg = str(e).lower()
            if any(x in error_msg for x in ["413", "400", "too large"]):
                return {"error": "413"}
            time.sleep(2 ** attempt)

    return None

