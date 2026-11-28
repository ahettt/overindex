"""The grounded layer: ranking, dedup, blind-spot and collaboration rules.

All of this is computed in code from Qloo numbers, so it can be pinned down
exactly. The model only picks names from pools these functions build.
"""
from models import EntityAffinity
from synthesize import (
    BLIND_POP_CEIL, OPP_MAX_PER_DOMAIN, POP_FLOOR,
    _build_resolution, _parse_json, _series_stem, assemble, blind_spot_line,
    build_facts, collab_pitch, short_title,
)


def scan(domain, rows):
    return {"tool": "affinity_scan", "args": {"domain": domain, "entity_id": "B"},
            "result": {"domain": domain, "entities": [
                {"id": f"{domain}:{n}", "name": n, "affinity": a, "popularity": p} for n, a, p in rows]}}


def names(ents):
    return [e.name for e in ents]


def test_the_analyzed_brand_never_appears_in_its_own_results():
    g = [scan("brand", [("Patagonia", 0.99, 0.5), ("Arc'teryx", 0.95, 0.4)])]
    f = build_facts(g, "patagonia")
    assert "Patagonia" not in names(f["opportunities"])
    assert "Patagonia" not in names(f["domains"][0].entities)
    assert "Patagonia" not in names(f["collab_candidates"])


def test_opportunities_rank_by_affinity_times_unpopularity():
    g = [scan("artist", [("Famous", 0.99, 0.9), ("Niche", 0.90, 0.2), ("Middle", 0.95, 0.5)])]
    f = build_facts(g, "X")
    assert names(f["opportunities"]) == ["Niche", "Middle", "Famous"]


def test_popularity_floor_drops_unknown_noise():
    g = [scan("artist", [("Nobody", 0.99, 0.01), ("Somebody", 0.9, 0.3), ("NoPop", 0.95, None)])]
    f = build_facts(g, "X")
    assert names(f["opportunities"]) == ["Somebody"]


def test_places_are_not_opportunities_and_each_domain_is_capped():
    g = [scan("place", [("A Cafe", 0.99, 0.2)]),
         scan("book", [(f"Book {c}", 0.95, 0.2) for c in "ABCDEF"]),
         scan("movie", [("Film", 0.9, 0.3)])]
    f = build_facts(g, "X")
    doms = [e.domain for e in f["opportunities"]]
    assert "place" not in doms
    assert doms.count("book") == OPP_MAX_PER_DOMAIN
    assert "movie" in doms


def test_franchise_volumes_collapse_to_one_entry():
    assert _series_stem("Invader Zim Vol. 3") == _series_stem("Invader Zim Vol. 1")
    assert _series_stem("Rick\xa0and\xa0Morty: Season 2") == "rick and morty"
    assert _series_stem("K2: Siren of the Himalayas") == "k2"
    g = [scan("book", [("Saga Vol. 1", 0.95, 0.3), ("Saga Vol. 2", 0.94, 0.3), ("Other", 0.9, 0.3)])]
    f = build_facts(g, "X")
    assert names(f["opportunities"]) == ["Saga Vol. 1", "Other"]


def _blind_world():
    # tv_show dominates the defining tastes; the podcast is the cross-lane candidate.
    return [
        scan("tv_show", [("Show A", 0.98, 0.20), ("Show B", 0.97, 0.20), ("Show C", 0.96, 0.25),
                         ("Show D", 0.95, 0.30)]),
        scan("brand", [("Brand A", 0.97, 0.25), ("Brand B", 0.93, 0.30)]),
        scan("podcast", [("Pod", 0.92, 0.40), ("Too Famous Pod", 0.99, 0.90),
                         ("A Podcast With A Name That Is Far Too Long For The Headline Slot", 0.9, 0.4)]),
    ]


def test_blind_spot_is_outside_the_dominant_lane_and_the_defining_tastes():
    f = build_facts(_blind_world(), "X")
    defining = {e.id for e in f["opportunities"][:5]}
    hero = f["blind_candidates"][0]
    assert hero.name == "Pod"
    assert hero.id not in defining
    assert hero.domain != "tv_show"
    for e in f["blind_candidates"]:
        assert POP_FLOOR <= e.popularity <= BLIND_POP_CEIL
        assert short_title(e.name)
        assert e.domain != "brand"
    assert "A Podcast With A Name That Is Far Too Long For The Headline Slot" not in names(f["blind_candidates"])


def test_blind_spot_falls_back_rather_than_disappearing():
    # Only one media lane exists, so the strict cross-lane rule finds nothing.
    g = [scan("movie", [(f"Film {i}", 0.99 - i / 100, 0.2 + i / 50) for i in range(8)])]
    f = build_facts(g, "X")
    assert f["blind_candidates"], "a complete result still gets a blind spot"
    assert f["blind_candidates"][0].domain == "movie"


def test_collaborations_only_from_partnerable_ownable_entities():
    g = [scan("book", [("A Book", 0.99, 0.2)]),
         scan("place", [("A Place", 0.99, 0.2)]),
         scan("brand", [("Giant", 0.99, 0.95), ("Indie", 0.9, 0.3)])]
    f = build_facts(g, "X")
    assert names(f["collab_candidates"]) == ["Indie"]


def test_assemble_takes_the_blind_spot_only_from_the_vetted_pool():
    f = build_facts(_blind_world(), "X")
    r = assemble("X", f, {"blind_spot_name": "Too Famous Pod"})
    assert r.blind_spot.entity.name == "Pod"


def test_assemble_drops_invented_or_duplicate_collaborations():
    f = build_facts(_blind_world(), "X")
    hero = f["blind_candidates"][0].name
    r = assemble("X", f, {"collaborations": ["Made Up Co", hero, "Brand A", "Brand A"]})
    got = names([c.entity for c in r.collaborations])
    assert "Made Up Co" not in got and hero not in got
    assert got.count("Brand A") == 1
    assert 1 <= len(got) <= 3


def test_collaboration_pitches_are_built_from_numbers_not_model_text():
    f = build_facts(_blind_world(), "X")
    r = assemble("X", f, {"collaborations": [{"entity_name": "Brand A", "pitch": "invented claim"}]})
    for c in r.collaborations:
        assert "invented" not in c.pitch
        assert f"Affinity {round(c.entity.affinity * 100)}" in c.pitch
    pitches = [c.pitch for c in r.collaborations]
    assert len(set(pitches)) == len(pitches)


def test_blind_spot_line_matches_the_popularity_it_reports():
    def e(pop):
        return EntityAffinity(id="i", name="Pod", domain="podcast", affinity=0.92, popularity=pop)
    assert "still open for a brand to own" in blind_spot_line("X", e(0.2))
    assert "own" not in blind_spot_line("X", e(0.5))
    assert "mainstream" in blind_spot_line("X", e(0.7))
    assert "affinity 92" in blind_spot_line("X", e(0.2))


def test_long_titles_use_the_part_before_the_subtitle():
    assert short_title("Exercised: Why Something We Never Evolved to Do Is Healthy and Rewarding") == "Exercised"
    assert short_title("Dune") == "Dune"
    assert short_title("A" * 60) == ""
    e = EntityAffinity(id="i", name="Exercised: Why Something We Never Evolved to Do Is Healthy",
                       domain="book", affinity=0.9, popularity=0.6)
    assert "over-indexes on Exercised, a book" in blind_spot_line("X", e)


def test_collab_pitch_handles_unknown_popularity():
    e = EntityAffinity(id="i", name="N", domain="artist", affinity=0.9, popularity=None)
    assert collab_pitch(e).endswith("popularity unknown.")


def test_parse_json_accepts_fenced_or_chatty_output():
    assert _parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert _parse_json('Here you go: {"a": 2} hope it helps') == {"a": 2}
    assert _parse_json("no json here") == {}
    assert _parse_json('{"a": ') == {}


def test_resolution_direct_vs_proxy():
    def resolved(*ents):
        return {"tool": "resolve_entity", "args": {}, "result": {"entities": list(ents)}}

    direct = _build_resolution("Blue Bottle", [resolved({"id": "1", "name": "Blue Bottle Coffee"})])
    assert direct.method == "direct"

    g = [resolved({"id": "p1", "name": "Stumptown"}, {"id": "p2", "name": "Intelligentsia"}),
         {"tool": "affinity_scan", "args": {"entity_id": "p1"}, "result": {}}]
    proxy = _build_resolution("Tiny Roasters", g)
    assert proxy.method == "proxy"
    assert "Stumptown" in proxy.note and "Intelligentsia" not in proxy.note

    assert _build_resolution("X", []) is None


def test_collaborations_are_not_all_the_same_kind_when_others_exist():
    g = [scan("tv_show", [("Show A", 0.98, 0.20), ("Show B", 0.97, 0.22), ("Show C", 0.96, 0.24)]),
         scan("podcast", [("Pod", 0.90, 0.40)])]
    f = build_facts(g, "X")
    r = assemble("X", f, {"collaborations": ["Show A", "Show B", "Show C"]})
    assert {c.entity.domain for c in r.collaborations} == {"tv_show", "podcast"}
    assert len(r.collaborations) == 3


def test_top_up_prefers_new_kinds_of_partner():
    g = [scan("tv_show", [("Show A", 0.98, 0.20), ("Show B", 0.97, 0.22)]),
         scan("artist", [("Band", 0.90, 0.40)]),
         scan("brand", [("Indie", 0.88, 0.45)])]
    r = assemble("X", build_facts(g, "X"), {})
    assert {c.entity.domain for c in r.collaborations} == {"tv_show", "artist", "brand"}


def test_collaboration_pool_holds_several_kinds_of_partner():
    g = [scan("tv_show", [(f"Show {c}", 0.99 - i / 100, 0.2) for i, c in enumerate("ABCDEFGHIJ")]),
         scan("artist", [("Band", 0.80, 0.5)])]
    pool = build_facts(g, "X")["collab_candidates"]
    assert sum(e.domain == "tv_show" for e in pool) == 4
    assert "Band" in names(pool)
