import pandas as pd
import json
import re
import time
import os
from dotenv import load_dotenv
from google.genai import types
from google import genai

from config import path_processed_data
from prompt_design import build_prompt_baseline2, build_prompt_baseline1
pd.set_option('display.max_colwidth', None)
pd.set_option('display.max_columns', None)

load_dotenv()

api_key = os.getenv('GOOGLE_API_KEY')
if not api_key:
    raise ValueError("GOOGLE_API_KEY chưa được set trong .env")

client = genai.Client(api_key=api_key)


def verify_claim(client, prompt ,claim, evidence):
    prompt = prompt(claim, evidence)

    response = client.models.generate_content(
        model='gemma-4-31b-it',
        contents=prompt,
    )

    raw_response = response.text

    match = re.search(r"Label:\s*(SUPPORTS|REFUTES|NOT ENOUGH INFO)", raw_response, re.IGNORECASE)
    label = match.group(1).upper() if match else "UNKNOWN"

    return label, raw_response

def get_prediction_safe(row, index, total, prompt):
    try:
        label, reasoning = verify_claim(client, prompt, row['claim'], row['final_evidence'])
        print(f"[{index}/{total}] Xong ID: {row['id']}")
    except Exception as e:
        print(f"[{index}/{total}] Lỗi Row {row['id']}: {e}")
        label, reasoning = "ERROR", str(e)

    time.sleep(2)
    return label, reasoning


def main():
    df = pd.read_csv(path_processed_data)
    df['pred_label'] = ""
    df['reasoning'] = ""
    total = len(df)
    for idx, row in df.iterrows():
        label, reasoning = get_prediction_safe(row, idx, total, build_prompt_baseline1)
        #label, reasoning = get_prediction_safe(row, idx, total, build_prompt_baseline2)
        df.loc[idx, 'pred_label'] = label
        df.loc[idx, 'reasoning'] = reasoning

        if idx % 20 == 0: 
            df.to_csv('checkpoint_results_baseline1.csv', index=False)

    df.to_csv('checkpoint_results_baseline1.csv', index=False)


if __name__ == "__main__":
    main()