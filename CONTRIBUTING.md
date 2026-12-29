# Contributing to `twentyi-gatekeeper`

Contributions, bug reports, and feature requests from 20i hosting resellers and Python developers are welcome.

## Development Setup

```bash
git clone https://github.com/oladseun/20i-api.git
cd 20i-api
python -m venv .venv
source .venv/bin/activate
pip install -e ".[django,dev]"
```

## Running Tests

The repository maintains two test suites with zero external network calls:

1. **Framework-agnostic SDK & CLI tests** (`twentyi/`):
   ```bash
   python -m unittest discover -s tests -v
   ```
2. **Django Gatekeeper reference app integration tests** (`gatekeeper/`):
   ```bash
   python manage.py test -v 2
   ```

## Design Guidelines

- **Keep `twentyi/` framework-agnostic:** Never import `django` inside `twentyi/`. The core SDK must remain usable inside FastAPI, Flask, serverless workers, or CLI scripts with `requests` as its sole runtime dependency.
- **Security first:** Never log raw API keys, Bearer tokens, or plaintext OTP codes. Use `hmac.compare_digest` for all secret or digest comparisons.
- **Normalized 20i payloads:** When adding new 20i endpoints, normalize inconsistent upstream dictionary/list shapes into frozen dataclasses in `twentyi/models.py`.

## Pull Requests

1. Create a feature branch (`git checkout -b feat/my-feature`).
2. Add unit tests covering happy paths and upstream error responses (`401`, `404`, `429`, `5xx`).
3. Ensure both test suites pass locally before opening a PR.
