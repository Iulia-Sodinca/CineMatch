"""Shared catalog loading and lexical preprocessing."""
from pathlib import Path
import re
import pandas as pd
from nltk.stem import SnowballStemmer
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

ROOT = Path(__file__).resolve().parent
STEMMER = SnowballStemmer('english')
STOP = set(ENGLISH_STOP_WORDS) - {'not', 'no', 'never', 'without'}

def tokenize(text):
    return re.findall(r"\b[\w]+\b", text.lower())

def preprocess(text):
    return [STEMMER.stem(t) for t in tokenize(text) if t not in STOP]

def load_catalog():
    path = ROOT / 'data' / 'catalog.csv'
    df = pd.read_csv(path)
    df = df.fillna(''); df['year'] = pd.to_numeric(df.year, errors='coerce').fillna(0).astype(int)
    df['text'] = df.title + '. ' + df.genres + '. ' + df.description
    return df.reset_index(drop=True)


METADATA_PATH = ROOT / 'data' / 'metadata_v3.jsonl'

def read_metadata(path=METADATA_PATH):
    import json
    out = {}
    with open(path, encoding='utf-8') as file:
        for line in file:
            try:
                row=json.loads(line); out[int(row['id'])]=row
            except (ValueError, KeyError, TypeError): continue
    return out
