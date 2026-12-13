import hmac
import json
import os
from functools import lru_cache

import boto3
from fastapi import Header, HTTPException, status


@lru_cache(maxsize=1)
def get_expected_api_key() -> str | None:
    direct_key = os.getenv("API_KEY")
    if direct_key:
        return direct_key

    secret_name = os.getenv("API_KEY_SECRET_NAME")
    if not secret_name:
        return None

    region = os.getenv("AWS_REGION", "ap-southeast-2")
    client = boto3.client("secretsmanager", region_name=region)
    response = client.get_secret_value(SecretId=secret_name)
    payload = json.loads(response["SecretString"])
    return payload["api_key"]


def verify_api_key(x_api_key: str | None = Header(default=None)) -> None:
    expected = get_expected_api_key()
    if expected is None:
        return

    if not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-API-Key header",
        )