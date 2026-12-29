"""Command-line utilities for 20i API key encoding, Stack User lookup, and Intercom HMAC generation."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Sequence

from .client import TwentyIClient
from .exceptions import TwentyIError
from .security import compute_intercom_user_hash, encode_general_api_key


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="twentyi",
        description="20i Reseller Hosting API & Intercom HMAC developer CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    encode_cmd = sub.add_parser(
        "encode-key",
        help="Encode a raw 20i General API Key into a Base64 Bearer token.",
    )
    encode_cmd.add_argument(
        "api_key",
        nargs="?",
        help="Raw 20i General API Key (or omit and pass --env VAR_NAME).",
    )
    encode_cmd.add_argument(
        "--env",
        default="TWENTYI_GENERAL_API_KEY",
        help="Environment variable holding the raw API key when positional arg is omitted.",
    )

    hmac_cmd = sub.add_parser(
        "intercom-hmac",
        help="Compute an Intercom Identity Verification HMAC-SHA256 user_hash.",
    )
    hmac_cmd.add_argument("--user-id", required=True, help="20i Stack User ID or identifier.")
    hmac_cmd.add_argument(
        "--secret",
        default="",
        help="Intercom Secret Key (defaults to INTERCOM_SECRET_KEY environment variable).",
    )

    lookup_cmd = sub.add_parser(
        "lookup-user",
        help="Look up a 20i Stack User by email address and output normalized JSON.",
    )
    lookup_cmd.add_argument("--email", required=True, help="Client email address to verify.")
    lookup_cmd.add_argument(
        "--token",
        default="",
        help="Base64 20i API token (defaults to TWENTYI_API_TOKEN environment variable).",
    )

    pkg_cmd = sub.add_parser(
        "list-packages",
        help="List hosting packages under the primary 20i reseller account.",
    )
    pkg_cmd.add_argument(
        "--token",
        default="",
        help="Base64 20i API token (defaults to TWENTYI_API_TOKEN environment variable).",
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "encode-key":
        raw_key = args.api_key or os.getenv(args.env, "")
        if not raw_key:
            print(
                f"Error: provide an API key argument or set ${args.env}.",
                file=sys.stderr,
            )
            return 1
        print(encode_general_api_key(raw_key))
        return 0

    if args.command == "intercom-hmac":
        secret = args.secret or os.getenv("INTERCOM_SECRET_KEY", "")
        if not secret:
            print(
                "Error: provide --secret or set $INTERCOM_SECRET_KEY.",
                file=sys.stderr,
            )
            return 1
        print(compute_intercom_user_hash(secret, args.user_id))
        return 0

    if args.command == "lookup-user":
        token = args.token or os.getenv("TWENTYI_API_TOKEN", "")
        try:
            client = TwentyIClient(token, auto_encode_raw_key=True)
            user = client.find_stack_user_by_email(args.email)
        except TwentyIError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        if not user:
            print(json.dumps({"found": False, "email": args.email}))
            return 2

        print(
            json.dumps(
                {
                    "found": True,
                    "id": user.id,
                    "email": user.email,
                    "full_name": user.full_name,
                    "company_name": user.company_name,
                    "ref": user.ref,
                },
                indent=2,
            )
        )
        return 0

    if args.command == "list-packages":
        token = args.token or os.getenv("TWENTYI_API_TOKEN", "")
        try:
            client = TwentyIClient(token, auto_encode_raw_key=True)
            packages = client.list_packages()
        except TwentyIError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        print(
            json.dumps(
                [
                    {
                        "id": pkg.id,
                        "name": pkg.name,
                        "type": pkg.package_type_name,
                        "enabled": pkg.enabled,
                        "stack_users": list(pkg.stack_users),
                    }
                    for pkg in packages
                ],
                indent=2,
            )
        )
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
