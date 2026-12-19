"""Offline tests for the guardrails. No API key needed:  python -m pytest agent/"""
from drone_agent import is_recent, merge_and_build, normalize_url, validate

GOOD = {
    "name": "F10 Lightrunner", "maker": "Skydio", "category": "Public safety",
    "announced": "2026-09-24", "stage": "Shipping", "key_specs": "Fixed-wing, up to 100 mph",
    "why_trending": "Skydio's first fixed-wing drone.",
    "source_url": "https://dronelife.com/a/", "source_name": "DroneLife",
}
SEEN = {normalize_url("https://dronelife.com/a")}


def rows(n, **override):
    return [{**GOOD, "name": f"Drone {i}", **override} for i in range(n)]


def test_accepts_clean_rows():
    clean, problems = validate({"drones": rows(5)}, SEEN)
    assert len(clean) == 5 and problems == []


def test_rejects_url_that_search_never_returned():
    clean, problems = validate({"drones": rows(5, source_url="https://made-up.example/x")}, SEEN)
    assert clean == [] and any("hallucination" in p for p in problems)


def test_rejects_bad_category_and_date():
    bad = rows(5)
    bad[0]["category"] = "Toys"
    bad[1]["announced"] = "last week"
    clean, problems = validate({"drones": bad}, SEEN)
    assert len(clean) == 3 and len(problems) == 3  # 2 bad rows + "too few rows"


def test_drops_duplicates_case_insensitively():
    clean, _ = validate({"drones": rows(5) + [{**GOOD, "name": "drone 0"}]}, SEEN)
    assert len(clean) == 5


def test_merge_keeps_first_seen():
    prev = {"drones": [{"name": "Drone 0", "first_seen": "2026-11-01"}]}
    usage = {"input_tokens": 1, "output_tokens": 1, "web_searches": 3}
    out = merge_and_build(rows(2), "s", usage, prev)
    by = {r["name"]: r for r in out["drones"]}
    assert by["Drone 0"]["first_seen"] == "2026-11-01" and not by["Drone 0"]["is_new"]
    assert by["Drone 1"]["is_new"]
    assert out["run"]["search_fee_usd"] == 0.03


def test_rejects_legacy_drones_launched_before_2026():
    old = rows(5)
    old[0]["announced"] = "2022-12-14"   # e.g. an older airframe back in the news
    old[1]["announced"] = "2025"
    clean, problems = validate({"drones": old}, SEEN)
    assert len(clean) == 3 and sum("legacy" in p for p in problems) == 2


def test_is_recent_handles_partial_dates():
    assert is_recent("2026", "2026-01-01") and is_recent("2026-01", "2026-01-01")
    assert not is_recent("2025-12-31", "2026-01-01") and not is_recent("2025", "2026-01-01")


def test_rejects_unknown_stage():
    clean, problems = validate({"drones": rows(5, stage="Retired")}, SEEN)
    assert clean == [] and any("stage" in p for p in problems)
