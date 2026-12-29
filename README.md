# `twentyi-gatekeeper` — Python SDK, CLI & Intercom Identity Bridge for 20i

[![CI](https://github.com/oladseun/20i-api/actions/workflows/ci.yml/badge.svg)](https://github.com/oladseun/20i-api/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)

**`twentyi-gatekeeper`** fills a persistent gap in the **20i Reseller Hosting** Python ecosystem: a lightweight, framework-agnostic **`twentyi` Python client & CLI** paired with a turnkey **passwordless OTP + Intercom Identity Verification (HMAC-SHA256) Support Gatekeeper**.

Hosting resellers on 20i frequently run external helpdesks (Intercom, custom support portals, FastAPI/Django microservices) where clients shouldn't have to maintain a separate support account—yet unverified support widgets allow anyone to spoof a customer's email address. This project solves both problems:

1. **`twentyi` Python SDK & CLI (zero Django dependency):** Normalizes 20i's Base64 Bearer authentication quirk and inconsistent `/reseller/{id}/susers` payload variants (`contact` vs. `users` maps), provides salted HMAC email OTP challenges with TTL & brute-force lockout, and generates/verifies Intercom HMAC-SHA256 `user_hash` signatures.
2. **Turnkey Django Support Gatekeeper (`gatekeeper/`):** A ready-to-deploy web portal where 20i Stack Users verify ownership of their hosting email via a 6-digit CSPRNG code and enter an authenticated Intercom Secure Mode dashboard with ticket history and ticket creation.

---

## Architecture

```
Client Email ──► TwentyIClient.find_stack_user_by_email() ──► 20i Reseller API (/reseller/{id}/susers)
                       │
                       ▼ (verified StackUser)
               OTPChallenge.issue()  ──► Salted HMAC-SHA256 digest stored in session (no plaintext OTP)
                       │                 + 6-digit CSPRNG code emailed with TTL & 5-attempt lockout
                       ▼
         compute_intercom_user_hash() ──► Intercom Messenger Secure Mode (HMAC-SHA256) + IntercomBridge REST API
```

---

## 1. Using `twentyi` as a Standalone Python Library

Install the core SDK (**zero external runtime dependencies** — uses Python's stdlib `urllib.request` by default and accepts any `requests.Session`-compatible transport) in any FastAPI, Flask, Django, or serverless Python project:

```bash
pip install git+https://github.com/oladseun/20i-api.git
```

### Look Up 20i Stack Users & Packages

```python
from twentyi import TwentyIClient

# Automatically Base64-encodes raw 20i General API Keys when auto_encode_raw_key=True
client = TwentyIClient("your_raw_or_base64_20i_general_api_key", auto_encode_raw_key=True)

user = client.find_stack_user_by_email("customer@yourdomain.com")
if user:
    print(user.id, user.full_name, user.company_name)

for pkg in client.list_packages():
    print(pkg.id, pkg.name, pkg.package_type_name)
```

### Salted CSPRNG OTP Challenges & Intercom HMAC Verification

```python
from twentyi import OTPChallenge, compute_intercom_user_hash

# Issue a 6-digit OTP challenge (10-minute TTL, 5 max attempts, salted HMAC digest)
plaintext_code, challenge = OTPChallenge.issue(digits=6, ttl_seconds=600, max_attempts=5)
session_payload = challenge.to_dict()  # Safe to store in cookie/Redis/DB session (no plaintext OTP!)

# Later, verify user submission in constant time:
result = OTPChallenge.from_dict(session_payload).verify(user_submitted_code)
if result.ok:
    intercom_hash = compute_intercom_user_hash(INTERCOM_SECRET_KEY, user.id)
```

---

## 2. Command-Line Interface (`twentyi`)

20i requires your General API Key to be Base64-encoded as a Bearer token—a common source of `HTTP 401` errors. The bundled CLI handles key encoding, live Stack User lookups, package inspection, and Intercom HMAC testing:

```bash
# Encode a raw 20i General API Key into a Base64 Bearer token
python -m twentyi encode-key "your_raw_20i_general_api_key"

# Compute an Intercom Identity Verification HMAC-SHA256 hash for a Stack User ID
python -m twentyi intercom-hmac --user-id 88412 --secret "$INTERCOM_SECRET_KEY"

# Verify whether a customer email exists under your 20i Reseller account
TWENTYI_API_TOKEN="..." python -m twentyi lookup-user --email "customer@yourdomain.com"

# List hosting packages under your primary 20i Reseller account
TWENTYI_API_TOKEN="..." python -m twentyi list-packages
```

---

## 3. Running the Reference Django Support Gatekeeper

### Local Quickstart

```bash
git clone https://github.com/oladseun/20i-api.git
cd 20i-api
pip install -e ".[django,dev]"
cp .env.example .env
python manage.py migrate
python manage.py runserver
```

### Security Controls Built In

- **Zero credential/OTP leakage:** Raw API keys, Bearer tokens, and OTP codes are never printed to stdout or application logs.
- **Salted HMAC session storage:** Plaintext OTP codes are never persisted in Django sessions—only a per-challenge random salt and `HMAC-SHA256` digest.
- **Constant-time verification & lockout:** Uses `hmac.compare_digest` with configurable `OTP_TTL_SECONDS` (default `600s`) and `OTP_MAX_ATTEMPTS` (default `5`) to prevent brute-force enumeration of short codes.
- **Intercom Identity Verification:** Signs the 20i Stack User ID with `INTERCOM_SECRET_KEY` (`HMAC-SHA256`) so third parties cannot impersonate customers in Intercom Messenger.

---

## Running Tests

```bash
# Run standalone twentyi SDK & CLI unit tests (no Django required)
python -m unittest discover -s tests -v

# Run Django Gatekeeper end-to-end integration tests
python manage.py test -v 2
```

---

## Contributing & License

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

Released under the [MIT License](LICENSE).
