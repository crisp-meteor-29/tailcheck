"""Minimal HTTP helper (standard library only) with retry + backoff."""

import json
import time
import urllib.error
import urllib.request

DEFAULT_HEADERS = {
    "User-Agent": "tailcheck/0.1 (Long Tail hackathon; +https://github.com/)",
    "Accept": "application/json",
}


class HttpError(Exception):
    """An HTTP request failed after retries."""

    def __init__(self, message, status=None, body=None):
        super().__init__(message)
        self.status = status
        self.body = body


def get_json(url, headers=None, timeout=25, retries=3):
    """GET a URL and parse the JSON body, retrying on 429 / transient errors."""
    merged = dict(DEFAULT_HEADERS)
    if headers:
        merged.update(headers)
    last_error = None
    for attempt in range(retries):
        req = urllib.request.Request(url, headers=merged, method="GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")[:500]
            last_error = HttpError(
                "HTTP %s for %s: %s" % (exc.code, url, body),
                status=exc.code,
                body=body,
            )
            if exc.code == 429:
                time.sleep(2 * (attempt + 1))
                continue
            raise last_error
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = HttpError("Request failed for %s: %s" % (url, exc))
            time.sleep(1 * (attempt + 1))
    raise last_error


def post_json(url, payload, headers=None, timeout=25, retries=2):
    """POST a JSON body and parse the JSON response."""
    merged = dict(DEFAULT_HEADERS)
    if headers:
        merged.update(headers)
    data = json.dumps(payload).encode("utf-8")
    merged["Content-Type"] = "application/json"
    last_error = None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, headers=merged, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")[:500]
            last_error = HttpError(
                "HTTP %s for %s: %s" % (exc.code, url, body),
                status=exc.code,
                body=body,
            )
            if exc.code == 429:
                time.sleep(2 * (attempt + 1))
                continue
            raise last_error
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = HttpError("Request failed for %s: %s" % (url, exc))
            time.sleep(1 * (attempt + 1))
    raise last_error
