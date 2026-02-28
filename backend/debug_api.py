#!/usr/bin/env python3
"""
Standalone script to test raw Ensembl and OpenAI API calls (bypasses UI).
Run from backend: python debug_api.py
"""
import os
import sys

import httpx


def test_ensembl() -> None:
    """GET Ensembl REST (ping endpoint returns JSON); print status and first 200 chars."""
    url = "https://rest.ensembl.org/info/ping?content-type=application/json"
    print("=== Ensembl REST test ===")
    print(f"GET {url}")
    try:
        with httpx.Client(timeout=15.0) as client:
            r = client.get(url)
        print(f"HTTP status: {r.status_code}")
        text = r.text
        try:
            # Show first 200 chars of response (may be JSON or HTML)
            preview = text[:200] if len(text) >= 200 else text
            print(f"Response (first 200 chars): {preview!r}")
        except Exception as e:
            print(f"Response preview error: {e}")
    except Exception as e:
        print(f"Ensembl request failed: {e}")
        sys.exit(1)


def test_openai() -> None:
    """Send a simple prompt to OpenAI and print the response."""
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        print("=== OpenAI test ===")
        print("OPENAI_API_KEY not set; skipping OpenAI test.")
        return
    print("\n=== OpenAI test ===")
    print("Sending: 'Say \"OpenAI Connection Successful\"'")
    try:
        from openai import OpenAI

        client = OpenAI(api_key=api_key)
        resp = client.chat.completions.create(
            model="gpt-3.5-turbo",
            messages=[{"role": "user", "content": "Say 'OpenAI Connection Successful'"}],
            max_tokens=50,
        )
        content = ""
        if resp.choices:
            content = (resp.choices[0].message.content or "").strip()
        print(f"Response: {content}")
    except Exception as e:
        print(f"OpenAI request failed: {e}")
        sys.exit(1)


if __name__ == "__main__":
    test_ensembl()
    test_openai()
    print("\nDone.")
