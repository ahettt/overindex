"""Qloo response parsing: every getter tolerates missing or relocated fields."""
from qloo import parsers


def test_lists_found_nested_under_results():
    resp = {"results": {"entities": [{"entity_id": "a"}]}}
    assert parsers.insight_entities(resp) == [{"entity_id": "a"}]


def test_lists_found_at_top_level_or_as_results_list():
    assert parsers.search_results({"results": [{"id": "a"}]}) == [{"id": "a"}]
    assert parsers.search_results({"data": [{"id": "b"}]}) == [{"id": "b"}]


def test_unexpected_shapes_give_an_empty_list():
    for resp in (None, [], "error", {"results": None}, {"results": {"other": 1}}):
        assert parsers.insight_entities(resp) == []


def test_entity_id_falls_back_across_keys():
    assert parsers.entity_id({"entity_id": "E1", "id": "X"}) == "E1"
    assert parsers.entity_id({"id": 42}) == "42"
    assert parsers.entity_id({"qloo_id": "Q"}) == "Q"
    assert parsers.entity_id({}) is None


def test_affinity_prefers_the_query_block():
    e = {"query": {"affinity": 0.9}, "affinity": 0.1, "properties": {"affinity": 0.2}}
    assert parsers.affinity(e) == 0.9
    assert parsers.affinity({"properties": {"affinity": 0.3}}) == 0.3
    assert parsers.affinity({"query": {"affinity": "high"}}) is None


def test_popularity_and_name_fallbacks():
    assert parsers.popularity({"properties": {"popularity": 0.4}}) == 0.4
    assert parsers.popularity({}) is None
    assert parsers.name_of({"properties": {"name": "Inside"}}) == "Inside"
    assert parsers.name_of({"title": "T"}) == "T"
    assert parsers.name_of({}) == "(unknown)"


def test_image_url_from_object_or_string():
    assert parsers.image_of({"properties": {"image": {"url": "u"}}}) == "u"
    assert parsers.image_of({"image": "s"}) == "s"
    assert parsers.image_of({"image": 3}) is None
