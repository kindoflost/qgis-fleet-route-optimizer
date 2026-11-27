# -*- coding: utf-8 -*-
"""Client for the Fleet Route Optimizer REST API (routing.kindoflost.com).

Pure Python on purpose: no QGIS or Qt imports, so the retry / polling logic
can be tested outside QGIS.  The HTTP call itself is injected as `transport`:

    transport(method, url, headers, body_bytes_or_None) -> (status, headers, body_bytes)

`status` is the HTTP status code (int), `headers` a dict with lower-case keys.
The transport raises ApiError on a network failure (no HTTP status at all).

API contract (https://routing.kindoflost.com/mcp-server, "REST API"):
  POST /api/v1/routes            200 = solved, 202 = {"job_id": ...} still solving
  GET  /api/v1/routes/<job_id>?wait_seconds=N   poll; 410 = expired -> resubmit
  429 / 503 carry Retry-After.   401 invalid_api_key.   400 bad_input.
"""

import json
import time

DEFAULT_BASE_URL = "https://routing.kindoflost.com"
MAX_STOPS = 200          # when every stop and the depot have lat/lon (we always send lat/lon)
MAX_VEHICLES = 25
POLL_WAIT_SECONDS = 30   # stays under QGIS's default 60 s network timeout
POST_WAIT_SECONDS = 20
MAX_BUSY_RETRIES = 6
MAX_RETRY_AFTER = 120


class ApiError(Exception):
    def __init__(self, message, status=None, code=None):
        super().__init__(message)
        self.status = status
        self.code = code


class Canceled(Exception):
    pass


class _Expired(Exception):
    pass


class RouteClient:
    def __init__(self, transport, base_url=DEFAULT_BASE_URL, api_key=None,
                 user_agent="QGIS-FleetRouteOptimizer", is_canceled=None,
                 log=None, sleep=time.sleep):
        self.transport = transport
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.api_key = (api_key or "").strip() or None
        self.user_agent = user_agent
        self.is_canceled = is_canceled or (lambda: False)
        self.log = log or (lambda msg: None)
        self.sleep = sleep

    # ---------------------------------------------------------------- public
    def solve(self, payload):
        """Submit a problem and return the finished result dict."""
        payload = dict(payload)
        payload.setdefault("wait_seconds", POST_WAIT_SECONDS)
        for attempt in range(2):          # one resubmit if the job expires
            status, data = self._send("POST", "/api/v1/routes", payload)
            if status == 200 and data.get("status") != "running":
                return data
            job_id = data.get("job_id")
            if not job_id:
                raise ApiError("Server said the job is running but gave no job_id.", status)
            self.log("Solving on the server (job %s)..." % job_id)
            try:
                return self._poll(job_id)
            except _Expired:
                if attempt == 0:
                    self.log("Job expired on the server (restart?); submitting again.")
                    continue
                raise ApiError("The job expired twice on the server. Try again in a few minutes.", 410, "expired")
        raise ApiError("Unreachable")  # pragma: no cover

    def check(self, payload):
        """Validate without solving (POST /api/v1/routes/check)."""
        return self._send("POST", "/api/v1/routes/check", payload)[1]

    # --------------------------------------------------------------- private
    def _poll(self, job_id):
        path = "/api/v1/routes/%s?wait_seconds=%d" % (job_id, POLL_WAIT_SECONDS)
        while True:
            self._check_cancel()
            status, data = self._send("GET", path, None, expired_ok=True)
            if status == 410:
                raise _Expired()
            if status == 200 and data.get("status") != "running":
                return data
            # 202 or status running: keep waiting

    def _headers(self, with_body):
        h = {"Accept": "application/json", "User-Agent": self.user_agent}
        if with_body:
            h["Content-Type"] = "application/json"
        if self.api_key:
            h["X-API-Key"] = self.api_key
        return h

    def _send(self, method, path, payload, expired_ok=False):
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        url = self.base_url + path
        for _ in range(MAX_BUSY_RETRIES + 1):
            self._check_cancel()
            status, headers, raw = self.transport(method, url, self._headers(body is not None), body)
            data = _parse_json(raw)
            if status in (429, 503):
                wait = _retry_after(headers)
                self.log("Server busy (HTTP %d); retrying in %d s." % (status, wait))
                self._sleep_cancelable(wait)
                continue
            if status in (200, 202):
                if not isinstance(data, dict):
                    raise ApiError("Server reply was not JSON (HTTP %d)." % status, status)
                return status, data
            if status == 410 and expired_ok:
                return status, data if isinstance(data, dict) else {}
            raise _error_from(status, data, raw)
        raise ApiError("Server stayed busy after %d retries. Try again in a few minutes."
                       % MAX_BUSY_RETRIES, 503, "busy")

    def _check_cancel(self):
        if self.is_canceled():
            raise Canceled()

    def _sleep_cancelable(self, seconds):
        end = time.monotonic() + seconds
        while True:
            self._check_cancel()
            left = end - time.monotonic()
            if left <= 0:
                return
            self.sleep(min(1.0, left))


def _parse_json(raw):
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw)
    except (ValueError, UnicodeDecodeError):
        return None


def _retry_after(headers):
    try:
        v = int(float((headers or {}).get("retry-after", 30)))
    except (TypeError, ValueError):
        v = 30
    return max(1, min(v, MAX_RETRY_AFTER))


def _error_from(status, data, raw):
    code = data.get("error") if isinstance(data, dict) else None
    msg = data.get("message") if isinstance(data, dict) else None
    if status == 401:
        return ApiError("The API key was not accepted (invalid_api_key). Clear it in "
                        "Plugins > Fleet Route Optimizer > Settings to run without a key.",
                        status, code or "invalid_api_key")
    if not msg:
        text = raw.decode("utf-8", "replace")[:300] if isinstance(raw, (bytes, bytearray)) else str(raw)[:300]
        msg = "HTTP %s from the routing server: %s" % (status, text)
    return ApiError(msg, status, code)
