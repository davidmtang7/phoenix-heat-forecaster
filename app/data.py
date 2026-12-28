"""Load the dashboard's files from S3, or from data/app when running on your own computer."""
import io
import json
from pathlib import Path

import boto3
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]


def secret(name: str) -> str | None:
    try:
        return st.secrets[name]
    except (KeyError, FileNotFoundError):
        return None


@st.cache_data(ttl="15m", show_spinner="Loading data...")
def load(name: str) -> pd.DataFrame:
    if not secret("AWS_ACCESS_KEY_ID"):
        return pd.read_parquet(ROOT / "data" / "app" / f"{name}.parquet")
    s3 = boto3.client(
        "s3", region_name="us-east-2",
        aws_access_key_id=secret("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=secret("AWS_SECRET_ACCESS_KEY"),
    )
    body = s3.get_object(Bucket=secret("S3_BUCKET"), Key=f"app/{name}.parquet")["Body"].read()
    return pd.read_parquet(io.BytesIO(body))


def load_metrics() -> dict:
    return json.loads((ROOT / "docs" / "metrics.json").read_text())["test"]
