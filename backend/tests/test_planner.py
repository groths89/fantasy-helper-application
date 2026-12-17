import itertools
import random

import pytest

from app.engine.planner import (Projections, expected_points, optimize_lineup, project,
                                waiver_suggestions)
from app.engine.points_calc import PointsEngine
from app.engine.projections import fetch_projections


def player(name, points=0.0, slot="BN", eligible=("OF",), locked=False, **kw):
    return {"name": name, "points": points, "slot": slot, "eligible": list(eligible),
            "locked": locked, "reason": "", "status": "", "type": "B", "position": "OF",
            "team": "NYY", **kw}


def game(**kw):
    return {"probable": None, "opp_probable": None, "lineup": [], **kw}


def slots_of(roster):
    return {p["name"]: p["best_slot"] for p in roster}


def test_benches_idle_starter_for_active_bench_player():
    roster = [player("Idle", 0, "OF"), player("Hot", 5, "BN")]
    result = optimize_lineup(roster, {"OF": 1, "BN": 2})
    assert slots_of(roster) == {"Idle": "BN", "Hot": "OF"}
    assert (result["current_points"], result["best_points"]) == (0, 5)


def test_shifts_a_flexible_player_to_open_a_slot():
    roster = [player("Flex", 4, "1B", ["1B", "OF"]), player("Corner", 3, "BN", ["1B"]),
              player("Weak", 1, "OF", ["OF"])]
    optimize_lineup(roster, {"1B": 1, "OF": 1, "BN": 1})
    assert slots_of(roster) == {"Flex": "OF", "Corner": "1B", "Weak": "BN"}


def test_no_moves_when_nothing_is_gained():
    roster = [player("A", 3, "OF"), player("B", 3, "BN"), player("Off", 0, "Util", ["Util"]),
              player("OffToo", 0, "BN", ["Util"])]
    assert optimize_lineup(roster, {"OF": 1, "Util": 1, "BN": 2})["moves"] == []


def test_locked_and_injured_players_stay_put():
    roster = [player("Locked", 0, "OF", locked=True), player("LockedBench", 9, "BN", locked=True),
              player("Hurt", 9, "IL"), player("Hot", 5, "BN")]
    result = optimize_lineup(roster, {"OF": 1, "BN": 3, "IL": 1})
    assert result["moves"] == []


def test_matches_brute_force():
    rng = random.Random(7)
    slots = {"1B": 1, "OF": 2, "Util": 1}
    names = [s for s, n in slots.items() for _ in range(n)]
    for _ in range(60):
        roster = [player(str(i), rng.randint(0, 9),
                         eligible=rng.sample(["1B", "OF"], rng.randint(1, 2)) + ["Util"])
                  for i in range(6)]
        best = max(sum(p["points"] for p, s in zip(perm, names) if s in p["eligible"])
                   for perm in itertools.permutations(roster, len(names)))
        result = optimize_lineup(roster, slots)
        assert result["best_points"] == best
        assert all(p["best_slot"] in p["eligible"] + ["BN"] for p in roster)


@pytest.fixture(scope="module")
def proj():
    from app.engine.projections import _load_projections
    from app.config import data_file
    df = _load_projections(data_file("hitter_projections.csv"), data_file("pitcher_projections.csv"))
    return Projections(df, PointsEngine())


SKUBAL = {"name": "Tarik Skubal", "team": "DET", "type": "P", "status": ""}
JUDGE = {"name": "Aaron Judge", "team": "NYY", "type": "B", "status": ""}


def test_starter_only_scores_on_his_day(proj):
    on, _ = expected_points(SKUBAL, game(probable="Tarik Skubal"), proj)
    off, _ = expected_points(SKUBAL, game(probable="Jack Flaherty"), proj)
    unknown, _ = expected_points(SKUBAL, game(), proj)
    assert on > 5 and off == 0 and 0 < unknown < on


def test_hitter_follows_the_posted_lineup(proj):
    playing, _ = expected_points(JUDGE, game(lineup=["aaron judge"]), proj)
    unposted, _ = expected_points(JUDGE, game(), proj)
    sitting, _ = expected_points(JUDGE, game(lineup=["someone else"]), proj)
    assert playing > unposted > sitting == 0


def test_ace_lowers_hitter_value(proj):
    ace, _ = expected_points(JUDGE, game(opp_probable="Tarik Skubal"), proj)
    assert ace < expected_points(JUDGE, game(), proj)[0]


def test_injured_player_projects_zero_but_day_to_day_does_not(proj):
    assert project({**JUDGE, "status": "IL10"}, [game()], proj)["points"] == 0
    assert project({**JUDGE, "status": "DTD"}, [game()], proj)["points"] > 0


def test_namesakes_are_separated_by_team(proj):
    lad = proj.get({"name": "Max Muncy", "team": "LAD", "type": "B"})
    ath = proj.get({"name": "Max Muncy", "team": "ATH", "type": "B"})
    assert lad and ath and lad != ath


def candidate(name, week, season, **kw):
    return player(name, week_points=week, season_points=season, games=3, starts=0, **kw)


def test_waivers_never_stream_over_a_star():
    roster = [candidate("Star", 0, 500), candidate("Solid", 8, 300), candidate("Scrub", 4, 100)]
    out = waiver_suggestions(roster, [candidate("Streamer", 12, 90), candidate("Better", 9, 200)])
    assert [(s["add"]["name"], s["drop"]["name"], s["kind"]) for s in out] == [
        ("Streamer", "Scrub", "stream"), ("Better", "Scrub", "upgrade")]


def test_waivers_skip_injured_and_unprojected():
    roster = [candidate("Hurt", 0, 10, status="IL10"), candidate("Mystery", 0, None), candidate("Ok", 5, 100)]
    out = waiver_suggestions(roster, [candidate("New", 12, 150), candidate("HurtFA", 12, 150, status="IL60")])
    assert [(s["add"]["name"], s["drop"]["name"]) for s in out] == [("New", "Ok")]


def test_projection_ids_are_real_and_unique():
    df = fetch_projections()
    assert df["id"].is_unique
    assert df.loc[df["name"] == "Tarik Skubal", "id"].item() == 669373
    assert set(df.loc[df["name"] == "Max Muncy", "id"]) == {571970, 691777}
