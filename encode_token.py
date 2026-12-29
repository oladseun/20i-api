"""
CLI helper to encode a raw 20i General API Key into a Base64 Bearer token.

Equivalent to running `python -m twentyi encode-key`.
"""

from __future__ import annotations

import os
import sys

from dotenv import load_dotenv

from twentyi import encode_general_api_key


def main() -> int:
    load_dotenv()
    raw_key = sys.argv[1] if len(sys.argv) > 1 else os.getenv("TWENTYI_GENERAL_API_KEY", "") or os.getenv("TWENTYI_API_TOKEN", "")
    if not raw_key.strip():
        print(
            "Usage: python encode_token.py <RAW_20I_GENERAL_API_KEY>\n"
            "   or: set TWENTYI_GENERAL_API_KEY in your environment.",
            file=sys.stderr,
        )
        return 1

    encoded = encode_general_api_key(raw_key)
    print(f"TWENTYI_API_TOKEN={encoded}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
