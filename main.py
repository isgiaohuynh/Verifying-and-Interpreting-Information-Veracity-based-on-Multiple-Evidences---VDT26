import os
from dotenv import load_dotenv
from google import genai
from google.genai import types
import pandas as pd
import time
import json
import re

from src.pipeline.run_pipeline import process_dataframe
from src.pipeline.fallback_llm import run_llm_fallback, print_fallback_report
from config import path_fol_data
from src.llm.client import call_gemma_llm, get_client


load_dotenv()


def main():
    try:
        client = get_client()
    except ValueError as e:
        print(f"Khong the khoi tao LLM client: {e}")
        return

    df = pd.read_csv(path_fol_data, engine='python', on_bad_lines='skip')
    print(f"Loaded {len(df)} rows from {path_fol_data}")
    out = process_dataframe(df)

    call_llm_fn = lambda prompt: call_gemma_llm(client, prompt)
    final = run_llm_fallback(call_llm_fn, out, save_path="final_output_.csv")
    print_fallback_report(final)

if __name__ == "__main__":
    main()