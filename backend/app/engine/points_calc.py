import json
import os

from app.config import BUNDLED_DATA_DIR, data_file, state_path

# Roster spots per team, used to work out replacement level for VORP
STARTERS_PER_TEAM = {'C': 1, '1B': 1, '2B': 1, '3B': 1, 'SS': 1, 'OF': 3, 'SP': 5, 'RP': 2}

def primary_position(position):
    """First listed position, with LF/CF/RF folded into OF."""
    first = str(position).split(',')[0].strip()
    return 'OF' if first in ('LF', 'CF', 'RF') else first

class PointsEngine:
    def __init__(self):
        self.load_settings()

    def load_settings(self):
        # Default values (Standard Yahoo H2H)
        self.hitter_weights = {
            '1B': 1.0, '2B': 2.0, '3B': 3.0, 'HR': 4.0, 'RBI': 1.0, 'R': 1.0, 'SB': 2.0, 'BB': 1.0, 'HBP': 1.0, 'K': -0.5, 'CYC': 4.0
        }
        self.pitcher_weights = {
            'IP': 1.0, 'W': 3.0, 'L': -3.0, 'SV': 3.0, 'HLD': 2.0, 'ER': -0.5, 'K': 0.25, 'QS': 2.0, 'CG': 3.0, 'SHO': 4.0, 'BSV': -3.0, 'NH': 3.0, 'PG': 4.0
        }

        settings_file = data_file('scoring_settings.json')
        if os.path.exists(settings_file):
            try:
                with open(settings_file, 'r') as f:
                    data = json.load(f)
                    if 'hitter' in data:
                        self.hitter_weights.update(data['hitter'])
                    if 'pitcher' in data:
                        self.pitcher_weights.update(data['pitcher'])
            except Exception as e:
                print(f"Error loading scoring settings: {e}")

    def save_settings(self, settings):
        """Persists new weights and applies them immediately."""
        with open(state_path('scoring_settings.json', BUNDLED_DATA_DIR), 'w') as f:
            json.dump(settings, f, indent=2)
        self.load_settings()

    def apply_league_scoring(self, scoring):
        """Replaces the weights with a league's; stats it doesn't score become 0."""
        self.save_settings({
            'hitter': {**dict.fromkeys(self.hitter_weights, 0.0), **scoring['hitter']},
            'pitcher': {**dict.fromkeys(self.pitcher_weights, 0.0), **scoring['pitcher']},
        })

    def calculate_hitter_points(self, proj):
        """Calculates total projected points for a hitter"""
        score = (
            proj.get('H', 0) * self.hitter_weights.get('H', 0) +
            proj.get('1B', 0) * self.hitter_weights.get('1B', 0) + 
            proj.get('2B', 0) * self.hitter_weights.get('2B', 0) + 
            proj.get('3B', 0) * self.hitter_weights.get('3B', 0) + 
            proj.get('HR', 0) * self.hitter_weights.get('HR', 0) +
            proj.get('RBI', 0) * self.hitter_weights.get('RBI', 0) + 
            proj.get('R', 0) * self.hitter_weights.get('R', 0) +
            proj.get('SB', 0) * self.hitter_weights.get('SB', 0) + 
            proj.get('BB', 0) * self.hitter_weights.get('BB', 0) +
            proj.get('HBP', 0) * self.hitter_weights.get('HBP', 0) +
            proj.get('SO', 0) * self.hitter_weights.get('K', 0) + # Map Proj SO to Settings K
            proj.get('CYC', 0) * self.hitter_weights.get('CYC', 0)
        )
        return round(score, 1)

    def calculate_pitcher_points(self, proj):
        """Calculates total projected points for a pitcher"""
        ip = proj.get('IP', 0)
        era = proj.get('ERA', 0)
        # Estimate ER if not explicitly provided in projections
        er = proj.get('ER', (era * ip) / 9.0 if ip > 0 else 0)
        
        score = (
            ip * self.pitcher_weights.get('IP', 0) +
            ip * 3 * self.pitcher_weights.get('OUT', 0) +
            proj.get('W', 0) * self.pitcher_weights.get('W', 0) +
            proj.get('L', 0) * self.pitcher_weights.get('L', 0) +
            proj.get('SV', 0) * self.pitcher_weights.get('SV', 0) +
            proj.get('HLD', 0) * self.pitcher_weights.get('HLD', 0) +
            er * self.pitcher_weights.get('ER', 0) +
            proj.get('K', 0) * self.pitcher_weights.get('K', 0) +
            proj.get('QS', 0) * self.pitcher_weights.get('QS', 0) +
            proj.get('CG', 0) * self.pitcher_weights.get('CG', 0) +
            proj.get('SHO', 0) * self.pitcher_weights.get('SHO', 0) +
            proj.get('BSV', 0) * self.pitcher_weights.get('BSV', 0) +
            proj.get('NH', 0) * self.pitcher_weights.get('NH', 0) +
            proj.get('PG', 0) * self.pitcher_weights.get('PG', 0) +
            proj.get('H_allowed', 0) * self.pitcher_weights.get('H_allowed', 0) +
            proj.get('BB_allowed', 0) * self.pitcher_weights.get('BB_allowed', 0) +
            proj.get('HR_allowed', 0) * self.pitcher_weights.get('HR_allowed', 0)
        )
        return round(score, 1)

    def replacement_levels(self, df, num_teams):
        """Points of the best player left at each position once every team has starters."""
        positions = df['position'].map(primary_position)
        levels = {}
        for pos, per_team in STARTERS_PER_TEAM.items():
            pool = df.loc[positions == pos, 'total_points'].nlargest(per_team * num_teams + 1)
            if not pool.empty:
                levels[pos] = float(pool.iloc[-1])
        return levels

    def calculate_vorp(self, player_points, position, levels):
        # DH-only and unlisted players are judged against the deepest hitting pool.
        base = levels.get(primary_position(position), levels.get('OF', 0.0))
        return round(player_points - base, 1)


points_engine = PointsEngine()
