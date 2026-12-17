from app.engine import statcast

# Aaron Judge, 2026, as returned by the MLB Stats API
SEASON = {"plateAppearances": 285, "atBats": 237, "hits": 57, "doubles": 10, "triples": 0, "homeRuns": 18,
          "baseOnBalls": 43, "intentionalWalks": 5, "hitByPitch": 2, "sacFlies": 1, "avg": ".241", "rbi": 41}


def analyse(monkeypatch, stats):
    monkeypatch.setattr(statcast, "fetch_player_stats", lambda pid, year: stats)
    return statcast.get_anti_tilt_metrics(1)


def test_expected_and_actual_are_not_mixed_up(monkeypatch):
    m = analyse(monkeypatch, {("hitting", "season"): SEASON,
                              ("hitting", "expectedStatistics"): {"avg": ".261", "woba": ".396"}})
    assert (m["xwOBA"], m["wOBA"], m["xBA"], m["avg"]) == (0.396, 0.368, 0.261, 0.241)
    assert m["luck_delta"] == 0.028 and m["recommendation"] == "HOLD"
    assert m["actual_stats"]["HR"] == 18


def test_unlucky_means_the_opposite_for_pitchers(monkeypatch):
    expected = {"woba": ".300"}
    hitter = analyse(monkeypatch, {("hitting", "season"): SEASON, ("hitting", "expectedStatistics"): expected})
    pitcher = analyse(monkeypatch, {("pitching", "season"): {**SEASON, "battersFaced": 285},
                                    ("pitching", "expectedStatistics"): expected})
    assert hitter["recommendation"] == "SELL HIGH"
    assert pitcher["recommendation"] == "STREAM / BUY LOW"


def test_no_data(monkeypatch):
    assert analyse(monkeypatch, {})["recommendation"] == "Insufficient Data"


def test_traded_player_uses_the_combined_line():
    from app.mlb_data import _parse_player_stats
    splits = [{"numTeams": 2, "stat": {"homeRuns": 27}}, {"stat": {"homeRuns": 21}}, {"stat": {"homeRuns": 6}}]
    out = _parse_player_stats({"stats": [{"group": {"displayName": "hitting"},
                                          "type": {"displayName": "season"}, "splits": splits}]})
    assert out[("hitting", "season")] == {"homeRuns": 27}
