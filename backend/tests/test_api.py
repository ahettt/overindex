"""HTTP API: cached replays, live runs, rate limits and error handling."""
import asyncio
import json
from collections import defaultdict, deque

import httpx
import pytest

import main
from fakes import FakeLLM, tool_call, turn
from qloo import MockQlooClient
from synthesize import assemble, build_facts


def run(coro):
    return asyncio.run(coro)


class NoDelay(dict):
    """Replay pacing off: every event type gets a zero delay."""
    def get(self, _key, _default=None):
        return 0


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    monkeypatch.setattr(main, "RUNS", {})
    monkeypatch.setattr(main, "_ip_window", defaultdict(deque))
    monkeypatch.setattr(main, "_all_ip_window", defaultdict(deque))
    monkeypatch.setattr(main, "_daily", {"date": "", "count": 0})
    monkeypatch.setattr(main, "_live_runs", 0)
    monkeypatch.setattr(main, "_REPLAY_DELAYS", NoDelay())
    monkeypatch.setattr(main.settings, "run_grace_s", 30)
    monkeypatch.setattr(main, "EXAMPLES_CACHE", {})


def client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://t")


async def read_stream(c, run_id):
    events = []
    async with c.stream("GET", f"/api/analyze/{run_id}/stream") as r:
        async for line in r.aiter_lines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))
    return events


def cached_example(brand):
    scan = {"tool": "affinity_scan", "args": {"domain": "artist"},
            "result": {"domain": "artist", "entities": [
                {"id": "a1", "name": "Some Band", "affinity": 0.95, "popularity": 0.3}]}}
    result = assemble(brand, build_facts([scan], brand), {"persona_name": "P"})
    return {"brand": brand,
            "events": [{"type": "run_start", "brand": brand}, {"type": "done", "result_id": result.id}],
            "result": result.model_dump()}


def scripted_llm():
    return FakeLLM([
        turn(tool_call("resolve_entity", {"name": "Acme"})),
        turn(tool_call("affinity_scan", {"entity_id": "E", "domain": "artist"})),
        turn(),
        turn(content='{"persona_name": "Live Persona"}'),
    ])


def test_an_example_brand_replays_without_the_live_pipeline(monkeypatch):
    monkeypatch.setattr(main, "EXAMPLES_CACHE", {"patagonia": cached_example("Patagonia")})

    def boom():
        raise AssertionError("the live pipeline must not run for a cached example")
    monkeypatch.setattr(main, "make_llm", boom)

    async def go():
        async with client() as c:
            r = await c.post("/api/analyze", json={"brand": "  PATAGONIA "})
            run_id = r.json()["run_id"]
            events = await read_stream(c, run_id)
            res = await c.get(f"/api/result/{run_id}")
            return events, res
    events, res = run(go())
    assert events[0]["type"] == "run_start"
    assert events[-1] == {"type": "end", "status": "done", "result_id": res.json()["id"]}
    assert res.json()["persona"]["name"] == "P"


def test_a_typed_brand_runs_the_live_pipeline(monkeypatch):
    monkeypatch.setattr(main, "get_qloo_client", MockQlooClient)
    monkeypatch.setattr(main, "make_llm", scripted_llm)

    async def go():
        async with client() as c:
            run_id = (await c.post("/api/analyze", json={"brand": "Acme"})).json()["run_id"]
            events = await read_stream(c, run_id)
            return events, await c.get(f"/api/result/{run_id}")
    events, res = run(go())
    types = [e["type"] for e in events]
    assert "step_start" in types and "synthesizing" in types and types[-1] == "end"
    assert res.status_code == 200 and res.json()["persona"]["name"] == "Live Persona"
    assert main._live_runs == 0, "the live-run slot is released"


def test_live_runs_are_rate_limited_per_ip(monkeypatch):
    monkeypatch.setattr(main.settings, "per_ip_per_min", 1)
    monkeypatch.setattr(main, "get_qloo_client", MockQlooClient)
    monkeypatch.setattr(main, "make_llm", scripted_llm)

    async def go():
        async with client() as c:
            first = await c.post("/api/analyze", json={"brand": "Acme"})
            second = await c.post("/api/analyze", json={"brand": "Acme"})
            await read_stream(c, first.json()["run_id"])
            return first, second
    first, second = run(go())
    assert first.status_code == 200
    assert second.status_code == 429
    assert "this minute" in second.json()["detail"]


def test_the_daily_cap_and_concurrency_cap_reject_live_runs(monkeypatch):
    monkeypatch.setattr(main.settings, "daily_fresh_run_cap", 0)
    assert main._reserve_live_run("1.1.1.1") == "daily"
    monkeypatch.setattr(main.settings, "daily_fresh_run_cap", 10)
    monkeypatch.setattr(main.settings, "max_live_runs", 0)
    assert main._reserve_live_run("1.1.1.1") == "busy"


def test_a_failed_run_reports_a_generic_error(monkeypatch):
    class Broken(FakeLLM):
        async def generate(self, *a, **k):
            raise RuntimeError("secret key gsk_123 rejected")
    monkeypatch.setattr(main, "get_qloo_client", MockQlooClient)
    monkeypatch.setattr(main, "make_llm", lambda: Broken([]))

    async def go():
        async with client() as c:
            run_id = (await c.post("/api/analyze", json={"brand": "Acme"})).json()["run_id"]
            events = await read_stream(c, run_id)
            return events, await c.get(f"/api/result/{run_id}")
    events, res = run(go())
    err = next(e for e in events if e["type"] == "error")
    assert "unexpected error" in err["message"] and "gsk_" not in err["message"]
    assert events[-1]["status"] == "error"
    assert res.status_code == 500


def test_input_validation_and_unknown_runs():
    async def go():
        async with client() as c:
            short = await c.post("/api/analyze", json={"brand": "x"})
            missing = await c.get("/api/result/nope")
            stream = await c.get("/api/analyze/nope/stream")
            return short, missing, stream
    short, missing, stream = run(go())
    assert short.status_code == 422
    assert missing.status_code == 404 and stream.status_code == 404


def test_client_ip_trusts_the_proxy_header_not_the_spoofable_one():
    class Req:
        def __init__(self, headers):
            self.headers = headers
            self.client = None
    assert main._client_ip(Req({"x-real-ip": "9.9.9.9", "x-forwarded-for": "1.1.1.1"})) == "9.9.9.9"
    assert main._client_ip(Req({"x-forwarded-for": "6.6.6.6, 2.2.2.2"})) == "2.2.2.2"
    assert main._client_ip(Req({})) == "unknown"
