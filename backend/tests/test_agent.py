"""The investigation loop, driven by a scripted model against the mock Qloo client."""
import asyncio
import json

import agent_core
from fakes import FakeLLM, tool_call, turn
from qloo import MockQlooClient
from synthesize import analyze


def run(coro):
    return asyncio.run(coro)


def investigate(responses, max_steps=14, qloo=None):
    events = []

    async def emit(ev):
        events.append(ev)

    llm = FakeLLM(responses)
    qloo = qloo or MockQlooClient()
    out = run(agent_core.run_investigation("Acme", qloo, llm, emit=emit, max_steps=max_steps))
    return out, events, llm


RESOLVE = tool_call("resolve_entity", {"name": "Acme"})
SCANS = [tool_call("affinity_scan", {"entity_id": "E", "domain": d}, i)
         for i, d in enumerate(["artist", "podcast"])]


def test_the_model_chooses_the_calls_and_when_to_stop():
    out, events, _ = investigate([turn(RESOLVE), turn(*SCANS), turn(content="enough")])
    assert [g["tool"] for g in out["gathered"]] == ["resolve_entity", "affinity_scan", "affinity_scan"]
    assert {g["result"]["domain"] for g in out["gathered"][1:]} == {"artist", "podcast"}
    assert len(out["qloo_calls"]) == 3
    types = [e["type"] for e in events]
    assert types[0] == "run_start" and "investigation_done" in types


def test_every_step_result_matches_its_start_by_id():
    _, events, _ = investigate([turn(RESOLVE), turn(*SCANS), turn()])
    starts = {e["id"] for e in events if e["type"] == "step_start"}
    results = {e["id"] for e in events if e["type"] == "step_result"}
    assert starts == results and len(starts) == 3


def test_scan_summaries_show_scores_as_0_to_100():
    _, events, _ = investigate([turn(RESOLVE), turn(*SCANS), turn()])
    summary = next(e["summary"] for e in events if e["type"] == "step_result" and e["tool"] == "affinity_scan")
    assert summary.startswith("8 ")
    assert "0." not in summary, summary  # no raw 0-1 floats


def test_a_model_that_stops_before_scanning_is_nudged_once():
    out, _, llm = investigate([turn(RESOLVE), turn(), turn(*SCANS), turn()])
    assert sum(g["tool"] == "affinity_scan" for g in out["gathered"]) == 2
    nudges = [m for m in llm.requests[2]["messages"] if m["role"] == "user" and "haven't scanned" in m["content"]]
    assert len(nudges) == 1


def test_the_loop_ends_at_the_step_cap():
    out, _, _ = investigate([turn(SCANS[0])], max_steps=4)
    assert out["steps"] == 4


def test_a_failing_tool_is_reported_and_the_loop_continues():
    class Flaky(MockQlooClient):
        async def insights(self, filter_type, **params):
            if filter_type.endswith("artist"):
                raise RuntimeError("upstream 500")
            return await super().insights(filter_type, **params)

    out, events, llm = investigate([turn(RESOLVE), turn(*SCANS), turn()], qloo=Flaky())
    errors = [e for e in events if e["type"] == "step_result" and e.get("status") == "error"]
    assert len(errors) == 1
    assert [g["result"].get("domain") for g in out["gathered"] if g["tool"] == "affinity_scan"] == ["podcast"]
    tool_msgs = [m for m in llm.requests[-1]["messages"] if m["role"] == "tool"]
    assert any("upstream 500" in m["content"] for m in tool_msgs)


def test_reasoning_is_streamed_but_bare_fragments_are_not():
    _, events, _ = investigate([
        turn(RESOLVE, reasoning="Start by locating the brand in Qloo."),
        turn(*SCANS, content="Done."),
        turn(),
    ])
    thoughts = [e["text"] for e in events if e["type"] == "thought"]
    assert thoughts == ["Start by locating the brand in Qloo."]


def test_the_model_only_sees_a_trimmed_scan():
    full = {"domain": "artist", "entities": [{"id": str(i), "name": f"N{i}", "affinity": 0.9,
                                              "popularity": 0.1} for i in range(15)]}
    small = agent_core._compact_for_llm("affinity_scan", full)
    assert len(small["entities"]) == 6
    assert set(small["entities"][0]) == {"name", "affinity", "popularity"}


def test_full_pipeline_produces_a_valid_playbook():
    playbook = {"persona_name": "Quiet Tinkerers", "persona_narrative": "They like making things.",
                "collaborations": [], "content_themes": [{"title": "T", "rationale": "R"}],
                "channels": [{"name": "C", "rationale": "R"}]}
    llm = FakeLLM([turn(RESOLVE), turn(*SCANS), turn(), turn(content=json.dumps(playbook))])
    result = run(analyze("Acme", MockQlooClient(), llm))
    assert result.persona.name == "Quiet Tinkerers"
    assert {d.domain for d in result.domains} == {"artist", "podcast"}
    assert len(result.qloo_calls) == 3
    assert result.content_themes[0].title == "T"


def test_scan_summary_lists_each_name_once():
    class Repeats(MockQlooClient):
        async def insights(self, filter_type, **params):
            e = {"entity_id": "1", "name": "Same Place", "query": {"affinity": 0.96},
                 "properties": {"popularity": 0.5}}
            return {"results": {"entities": [e, dict(e, entity_id="2"), dict(e, entity_id="3", name="Other")]}}

    _, events, _ = investigate([turn(RESOLVE), turn(SCANS[0]), turn()], qloo=Repeats())
    summary = next(e["summary"] for e in events if e["type"] == "step_result" and e["tool"] == "affinity_scan")
    assert summary.count("Same Place") == 1 and "Other" in summary
