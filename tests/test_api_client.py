# -*- coding: utf-8 -*-
"""Offline tests for the retry / polling logic (no QGIS, no network).
Run: python tests/test_api_client.py"""

import json
import os
import sys
import importlib.util

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "api_client", os.path.join(HERE, "..", "fleet_route_optimizer", "api_client.py"))
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)


class Fake:
    """Scripted transport: list of (status, headers, body_dict)."""
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, headers, json.loads(body) if body else None))
        status, hdr, data = self.script.pop(0)
        return status, hdr, json.dumps(data).encode() if data is not None else b""


def client(fake, **kw):
    return api.RouteClient(fake, sleep=lambda s: None, **kw)


def test_direct_200():
    f = Fake([(200, {}, {"status": "solved", "routes": []})])
    r = client(f).solve({"stops": []})
    assert r["status"] == "solved"
    m, url, hdr, body = f.calls[0]
    assert m == "POST" and url.endswith("/api/v1/routes")
    assert "X-API-Key" not in hdr, "no key must mean no header (unknown key -> 401)"
    assert body["wait_seconds"] == api.POST_WAIT_SECONDS


def test_api_key_header():
    f = Fake([(200, {}, {"status": "solved"})])
    client(f, api_key="  k123 ").solve({})
    assert f.calls[0][2]["X-API-Key"] == "k123"
    f = Fake([(200, {}, {"status": "solved"})])
    client(f, api_key="   ").solve({})
    assert "X-API-Key" not in f.calls[0][2]


def test_202_then_poll():
    f = Fake([(202, {}, {"status": "running", "job_id": "J1"}),
              (202, {}, {"status": "running", "job_id": "J1"}),
              (200, {}, {"status": "solved", "routes": [1]})])
    r = client(f).solve({})
    assert r["routes"] == [1]
    assert f.calls[1][0] == "GET" and "/api/v1/routes/J1?wait_seconds=" in f.calls[1][1]


def test_busy_retry_after():
    slept = []
    f = Fake([(429, {"retry-after": "3"}, {"error": "busy"}),
              (503, {}, {"error": "busy"}),
              (200, {}, {"status": "solved"})])
    api.RouteClient(f, sleep=slept.append).solve({})
    assert len(f.calls) == 3 and slept, slept


def test_expired_resubmits_once():
    f = Fake([(202, {}, {"job_id": "J1", "status": "running"}),
              (410, {}, {"error": "expired"}),
              (200, {}, {"status": "solved", "again": True})])
    assert client(f).solve({})["again"]
    assert [c[0] for c in f.calls] == ["POST", "GET", "POST"]


def test_expired_twice_fails():
    f = Fake([(202, {}, {"job_id": "J1"}), (410, {}, {}),
              (202, {}, {"job_id": "J2"}), (410, {}, {})])
    try:
        client(f).solve({})
    except api.ApiError as e:
        assert e.status == 410
    else:
        raise AssertionError("expected ApiError")


def test_400_message_passthrough():
    f = Fake([(400, {}, {"error": "bad_input", "message": "201 stops is over the limit"})])
    try:
        client(f).solve({})
    except api.ApiError as e:
        assert "201 stops" in str(e) and e.code == "bad_input"
    else:
        raise AssertionError


def test_401_key():
    f = Fake([(401, {}, {"error": "invalid_api_key"})])
    try:
        client(f, api_key="bad").solve({})
    except api.ApiError as e:
        assert "Settings" in str(e) and e.status == 401
    else:
        raise AssertionError


def test_cancel_during_poll():
    state = {"n": 0}

    def canceled():
        state["n"] += 1
        return state["n"] > 2
    f = Fake([(202, {}, {"job_id": "J"})] + [(202, {}, {"job_id": "J"})] * 10)
    try:
        api.RouteClient(f, sleep=lambda s: None, is_canceled=canceled).solve({})
    except api.Canceled:
        pass
    else:
        raise AssertionError


def test_non_json_500():
    def t(m, u, h, b):
        return 500, {}, b"<html>Bad gateway</html>"
    try:
        client(t).solve({})
    except api.ApiError as e:
        assert "500" in str(e)
    else:
        raise AssertionError


if __name__ == "__main__":
    n = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            n += 1
            print("ok", name)
    print("%d passed" % n)
