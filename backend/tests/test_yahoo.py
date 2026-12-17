from app import yahoo
from app.engine.points_calc import PointsEngine
from app.mlb_data import _parse_schedule, normalize_name


def test_parse_player_reads_slot_and_eligibility():
    p = yahoo.parse_player([
        [{"player_key": "469.p.1"}, {"name": {"full": "Shohei Ohtani (Batter)"}}, [],
         {"editorial_team_abbr": "LAD"}, {"display_position": "Util"}, {"position_type": "B"},
         {"eligible_positions": [{"position": "Util"}]}],
        {"selected_position": [{"coverage_type": "date"}, {"position": "BN"}, {"is_flex": 0}]},
    ])
    assert (p["slot"], p["eligible"], p["type"]) == ("BN", ["Util"], "B")
    assert normalize_name(p["name"]) == "shohei ohtani"


LEAGUE = [{"league_key": "469.l.1", "num_teams": 9}, {"settings": [{
    "roster_positions": [{"roster_position": {"position": "OF", "count": 3}},
                         {"roster_position": {"position": "BN", "count": "5"}}],
    "stat_categories": {"stats": [
        {"stat": {"stat_id": 12, "display_name": "HR", "position_type": "B"}},
        {"stat": {"stat_id": 21, "display_name": "K", "position_type": "B"}},
        {"stat": {"stat_id": 42, "display_name": "K", "position_type": "P"}},
        {"stat": {"stat_id": 34, "display_name": "H", "position_type": "P"}}]},
    "stat_modifiers": {"stats": [
        {"stat": {"stat_id": 12, "value": "9.4"}}, {"stat": {"stat_id": 21, "value": "-1"}},
        {"stat": {"stat_id": 42, "value": "3"}}, {"stat": {"stat_id": 34, "value": "-1.3"}}]},
}]}]


def test_settings_give_slots_and_exact_scoring():
    s = yahoo.parse_settings(LEAGUE)
    assert s["slots"] == {"OF": 3, "BN": 5} and s["num_teams"] == 9
    assert s["scoring"] == {"hitter": {"HR": 9.4, "K": -1.0}, "pitcher": {"K": 3.0, "H_allowed": -1.3}}


def test_category_league_has_no_scoring():
    settings = {k: v for k, v in LEAGUE[1]["settings"][0].items() if k != "stat_modifiers"}
    assert yahoo.parse_settings([LEAGUE[0], {"settings": [settings]}])["scoring"] is None


def test_synced_scoring_zeroes_what_the_league_does_not_score():
    engine = PointsEngine()
    engine.apply_league_scoring(yahoo.parse_settings(LEAGUE)["scoring"])
    assert engine.calculate_hitter_points({"HR": 10, "R": 50, "SO": 20}) == 74.0
    assert PointsEngine().hitter_weights["R"] == 0.0  # survives a restart


def test_schedule_skips_postponed_and_normalizes_teams():
    def g(state):
        return {"gamePk": 1, "gameDate": "2026-07-07T18:00:00Z",
                "status": {"abstractGameState": "Preview", "detailedState": state},
                "teams": {"home": {"team": {"abbreviation": "AZ"}, "probablePitcher": {"fullName": "Zac Gallen"}},
                          "away": {"team": {"abbreviation": "ATH"}}},
                "lineups": {"homePlayers": [{"fullName": "Iván Herrera"}]}}
    out = _parse_schedule({"dates": [{"date": "2026-07-07", "games": [g("Scheduled"), g("Postponed")]}]})
    assert [(x["team"], x["opponent"], x["opp_probable"]) for x in out] == [
        ("AZ", "ATH", None), ("ATH", "AZ", "Zac Gallen")]
    assert out[0]["lineup"] == ["ivan herrera"] and out[1]["lineup"] == []
