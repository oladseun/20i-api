"""Zero-dependency HTTP transport helper using Python stdlib ``urllib.request``."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class HTTPResponse:
    """Minimal response wrapper matching ``requests.Response`` attributes used by the SDK."""

    status_code: int
    text: str

    def json(self) -> Any:
        return json.loads(self.text)


class TransportNetworkError(Exception):
    """Raised on socket/DNS/TLS/timeout errors during stdlib HTTP execution."""


class StdlibHTTPTransport:
    """Default zero-dependency HTTP transport compatible with ``session.request/get/post``."""

    def request(
        self,
        *,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        json_body: Any = None,
        timeout: float = 10.0,
        **kwargs: Any,
    ) -> HTTPResponse:
        if "json" in kwargs and json_body is None:
            json_body = kwargs.pop("json")

        full_url = url
        if params:
            query = urllib.parse.urlencode({k: str(v) for k, v in params.items()})
            separator = "&" if "?" in full_url else "?"
            full_url = f"{full_url}{separator}{query}"

        body_bytes: bytes | None = None
        req_headers = dict(headers or {})
        if json_body is not None:
            body_bytes = json.dumps(json_body).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")

        req = urllib.request.Request(
            full_url,
            data=body_bytes,
            headers=req_headers,
            method=method.upper(),
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return HTTPResponse(status_code=int(resp.status), text=raw)
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
            return HTTPResponse(status_code=int(exc.code), text=raw)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise TransportNetworkError(str(exc)) from exc

    def get(self, url: str, **kwargs: Any) -> HTTPResponse:
        return self.request(method="GET", url=url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> HTTPResponse:
        return self.request(method="POST", url=url, **kwargs)
