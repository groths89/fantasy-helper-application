"""Is a player unlucky or overperforming? Compares actual wOBA with Statcast's expected wOBA."""
from app.config import current_season
from app.mlb_data import fetch_player_stats

# Standard linear weights; they move only a point or two from season to season.
WOBA_WEIGHTS = {'walk': 0.69, 'hbp': 0.72, 'single': 0.88, 'double': 1.25, 'triple': 1.58, 'homer': 2.03}

# Below this many plate appearances the gap is mostly noise.
MIN_PLATE_APPEARANCES = 50

STAT_LABELS = {
    'hitting': {'homeRuns': 'HR', 'runs': 'R', 'rbi': 'RBI', 'stolenBases': 'SB', 'avg': 'AVG'},
    'pitching': {'wins': 'W', 'losses': 'L', 'saves': 'SV', 'strikeOuts': 'K', 'era': 'ERA', 'whip': 'WHIP'},
}


def _number(value, default=0.0):
    try:
        return float(value)  # MLB sends '.241', and '-.--' when undefined
    except (TypeError, ValueError):
        return default


def actual_woba(s):
    """wOBA from season counting stats (for a pitcher, wOBA allowed)."""
    n = lambda key: _number(s.get(key))  # noqa: E731
    walks = n('baseOnBalls') - n('intentionalWalks')
    hbp = n('hitByPitch') or n('hitBatsmen')
    singles = n('hits') - n('doubles') - n('triples') - n('homeRuns')
    chances = n('atBats') + walks + n('sacFlies') + hbp
    if chances <= 0:
        return 0.0
    w = WOBA_WEIGHTS
    return (w['walk'] * walks + w['hbp'] * hbp + w['single'] * singles + w['double'] * n('doubles')
            + w['triple'] * n('triples') + w['homer'] * n('homeRuns')) / chances


def _pick_group(stats):
    """Batting data wins, so a position player's mop-up inning doesn't make him a pitcher."""
    for group in ('hitting', 'pitching'):
        if stats.get((group, 'season')):
            return group
    return None


def get_anti_tilt_metrics(player_id):
    """Luck analysis for an MLB player ID, from this season or, before it starts, last season."""
    season = current_season()
    stats, group = {}, None
    for year in (season, season - 1):
        stats = fetch_player_stats(player_id, year)
        group = _pick_group(stats)
        if group:
            break

    is_pitcher = group == 'pitching'
    line = stats.get((group, 'season')) or {}
    expected = stats.get((group, 'expectedStatistics')) or {}
    actual_stats = {label: _number(line[key]) for key, label in STAT_LABELS.get(group, {}).items() if key in line}

    # In this feed the expected values use the plain names: 'woba' is xwOBA, 'avg' is xBA.
    xwoba, xba = _number(expected.get('woba')), _number(expected.get('avg'))
    woba = round(actual_woba(line), 3)
    plate_appearances = _number(line.get('plateAppearances') or line.get('battersFaced'))

    luck_delta, patience_score, rec = 0.0, 50, "Insufficient Data"
    if xwoba and plate_appearances >= MIN_PLATE_APPEARANCES:
        # Positive always means unlucky: hitters below, or pitchers above, what contact deserved
        luck_delta = round(woba - xwoba if is_pitcher else xwoba - woba, 3)
        patience_score = int(min(max(50 + luck_delta * 500, 0), 100))
        threshold = 0.050 if is_pitcher else 0.040
        if luck_delta > threshold:
            rec = "STREAM / BUY LOW" if is_pitcher else "BUY LOW / HOLD"
            patience_score = patience_score if is_pitcher else 90
        elif luck_delta < -threshold:
            rec = "FADE / SELL HIGH" if is_pitcher else "SELL HIGH"
        else:
            rec = "HOLD"

    return {
        "player_id": player_id,
        "is_pitcher": is_pitcher,
        "xwoba": xwoba, "xwOBA": xwoba,
        "woba": woba, "wOBA": woba,
        "xba": xba, "xBA": xba,
        "avg": _number(line.get('avg')),
        "luck_delta": luck_delta,
        "patience_score": patience_score,
        "recommendation": rec,
        "actual_stats": actual_stats,
    }
