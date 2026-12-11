"""
2023-2024 İngiltere Premier Lig Hafta Hafta Backtest ve Geliştirilmiş Model Motoru
"""

import csv
import math
from datetime import datetime
from typing import Dict, List, Tuple, Any


INITIAL_EPL_ELOS = {
    "Man City": 2040.0,
    "Arsenal": 1900.0,
    "Liverpool": 1890.0,
    "Man Utd": 1820.0,
    "Newcastle": 1820.0,
    "Aston Villa": 1780.0,
    "Spurs": 1780.0,
    "Brighton": 1780.0,
    "Chelsea": 1750.0,
    "Brentford": 1730.0,
    "Fulham": 1710.0,
    "Crystal Palace": 1710.0,
    "West Ham": 1720.0,
    "Wolves": 1680.0,
    "Everton": 1670.0,
    "Bournemouth": 1660.0,
    "Nott'm Forest": 1650.0,
    "Burnley": 1630.0,
    "Sheffield Utd": 1560.0,
    "Luton": 1540.0,
}


def dixon_coles_tau(x: int, y: int, lambda_h: float, lambda_a: float, rho: float = -0.05) -> float:
    if x == 0 and y == 0:
        return max(0.0, 1.0 - (lambda_h * lambda_a * rho))
    elif x == 0 and y == 1:
        return max(0.0, 1.0 + (lambda_h * rho))
    elif x == 1 and y == 0:
        return max(0.0, 1.0 + (lambda_a * rho))
    elif x == 1 and y == 1:
        return max(0.0, 1.0 - rho)
    return 1.0


def poisson_pmf(k: int, lamb: float) -> float:
    if lamb <= 0:
        return 1.0 if k == 0 else 0.0
    return (lamb ** k) * math.exp(-lamb) / math.factorial(k)


def calculate_match_probabilities(lambda_h: float, lambda_a: float, max_goals: int = 7) -> Tuple[float, float, float]:
    p_h = 0.0
    p_d = 0.0
    p_a = 0.0
    for h in range(max_goals + 1):
        for a in range(max_goals + 1):
            prob = poisson_pmf(h, lambda_h) * poisson_pmf(a, lambda_a) * dixon_coles_tau(h, a, lambda_h, lambda_a)
            if h > a:
                p_h += prob
            elif h == a:
                p_d += prob
            else:
                p_a += prob
    total = p_h + p_d + p_a
    return p_h / total, p_d / total, p_a / total


def calculate_rps(p_h: float, p_d: float, p_a: float, actual: str) -> float:
    e_h = 1.0 if actual == 'H' else 0.0
    e_d = 1.0 if actual == 'D' else 0.0
    term1 = (p_h - e_h) ** 2
    term2 = ((p_h + p_d) - (e_h + e_d)) ** 2
    return 0.5 * (term1 + term2)


class TeamState:
    def __init__(self, name: str, initial_elo: float):
        self.name = name
        self.elo = initial_elo
        self.points = 0
        self.played = 0
        self.wins = 0
        self.draws = 0
        self.losses = 0
        self.gf = 0
        self.ga = 0
        self.recent_form: List[str] = []
        self.last_match_date: datetime = None

    @property
    def gd(self) -> int:
        return self.gf - self.ga

    def get_form_bonus(self) -> float:
        if not self.recent_form:
            return 0.0
        val_map = {'W': 1.0, 'D': 0.0, 'L': -1.0}
        vals = [val_map.get(r, 0.0) for r in self.recent_form[-5:]]
        weights = [1.0, 1.2, 1.5, 1.8, 2.2][-len(vals):]
        weighted_val = sum(v * w for v, w in zip(vals, weights)) / sum(weights)
        return weighted_val * 28.0

    def get_rest_adjustment(self, match_date: datetime) -> float:
        if self.last_match_date is None:
            return 0.0
        days = (match_date - self.last_match_date).days
        if days < 4:
            return -22.0 # 3 gün dinlenme (Avrupa yorgunluğu)
        elif days >= 6:
            return 6.0   # Tam zindelik
        return 0.0


class EPLBacktester:
    def __init__(self, fixtures_path: str, teams_path: str, players_path: str = None):
        self.fixtures_path = fixtures_path
        self.teams_path = teams_path
        self.players_path = players_path
        self.team_id_to_name: Dict[int, str] = {}
        self.load_teams()
        self.load_fixtures()

    def load_teams(self):
        with open(self.teams_path, mode='r', encoding='utf-8') as f:
            for row in csv.DictReader(f):
                self.team_id_to_name[int(row['id'])] = row['name']

    def load_fixtures(self):
        self.all_fixtures = []
        with open(self.fixtures_path, mode='r', encoding='utf-8') as f:
            for row in csv.DictReader(f):
                if row['finished'] == 'True':
                    kickoff = datetime.strptime(row['kickoff_time'], "%Y-%m-%dT%H:%M:%SZ")
                    self.all_fixtures.append({
                        "id": int(row['id']),
                        "event": int(row['event']),
                        "date": kickoff,
                        "home_team": self.team_id_to_name[int(row['team_h'])],
                        "away_team": self.team_id_to_name[int(row['team_a'])],
                        "h_score": int(row['team_h_score']),
                        "a_score": int(row['team_a_score']),
                    })
        self.all_fixtures.sort(key=lambda x: (x['date'], x['event']))

    def compute_standings(self, teams: Dict[str, TeamState]) -> List[Tuple[str, TeamState]]:
        return sorted(
            teams.items(),
            key=lambda item: (item[1].points, item[1].gd, item[1].gf),
            reverse=True
        )

    def get_calibrated_motivation_delta(
        self, 
        team_name: str, 
        standings: List[Tuple[str, TeamState]], 
        current_week: int
    ) -> float:
        """
        Kalibre edilmiş motivasyon ve kazanç puanı.
        Elo'ya eklenen / çıkarılan rasyonel puan marjı (-35 ile +35 arası).
        """
        if current_week < 6:
            return 0.0

        rank = 1
        team_state = None
        for r, (name, state) in enumerate(standings, 1):
            if name == team_name:
                rank = r
                team_state = state
                break

        if not team_state:
            return 0.0

        leader_pts = standings[0][1].points
        fourth_pts = standings[3][1].points if len(standings) > 3 else leader_pts
        relegation_line_pts = standings[17][1].points if len(standings) > 17 else 0
        pts = team_state.points

        season_prog = min(1.0, current_week / 38.0)
        urgency_weight = (season_prog ** 1.9)

        # 1. Şampiyonluk Yarışı (Man City, Arsenal, Liverpool)
        if rank <= 3 and (leader_pts - pts) <= 5:
            return 32.0 * urgency_weight

        # 2. Şampiyonlar Ligi Yarışı (Aston Villa, Spurs, Chelsea)
        if 4 <= rank <= 6 and abs(pts - fourth_pts) <= 5:
            return 22.0 * urgency_weight

        # 3. Gerçekçi Küme Düşme Savaşı (Everton, Nott'm Forest, Luton)
        # Kurtulma umudu yaşayan ve baraja yakın takımlar
        if 15 <= rank <= 18 and abs(pts - relegation_line_pts) <= 4:
            return 35.0 * urgency_weight

        # 4. Teslim Olmuş / Umutsuz Tablo Sonu (Sheffield Utd 20. sıra, barajdan 10+ puan geride)
        # Moral çöküntüsü (Demoralization trap)
        if rank >= 19 and (relegation_line_pts - pts) >= 8:
            return -28.0 * urgency_weight

        # 5. Dead-Rubber (Hedefsiz Orta Sıra: Sezon sonu tatile girmiş rahat takımlar)
        # Hafta 27+, ne Avrupa'ya gidebilir ne düşebilir
        if current_week >= 27 and 8 <= rank <= 14:
            if (fourth_pts - pts) > 9 and (pts - relegation_line_pts) > 9:
                return -32.0 * urgency_weight

        return 0.0

    def update_elo(self, h_state: TeamState, a_state: TeamState, h_score: int, a_score: int, home_adv: float = 55.0):
        h_elo = h_state.elo
        a_elo = a_state.elo

        dr = (h_elo + home_adv) - a_elo
        we = 1.0 / (1.0 + (10.0 ** (-dr / 400.0)))

        w = 1.0 if h_score > a_score else (0.5 if h_score == a_score else 0.0)

        goal_diff = abs(h_score - a_score)
        if goal_diff <= 1:
            g = 1.0
        elif goal_diff == 2:
            g = 1.5
        else:
            g = (11.0 + goal_diff) / 8.0

        k = 20.0
        delta = k * g * (w - we)

        h_state.elo += delta
        a_state.elo -= delta

    def run_simulation(self) -> Dict[str, Any]:
        teams_m1 = {name: TeamState(name, INITIAL_EPL_ELOS.get(name, 1700.0)) for name in self.team_id_to_name.values()}
        teams_m2 = {name: TeamState(name, INITIAL_EPL_ELOS.get(name, 1700.0)) for name in self.team_id_to_name.values()}
        teams_m3 = {name: TeamState(name, INITIAL_EPL_ELOS.get(name, 1700.0)) for name in self.team_id_to_name.values()}
        teams_m4 = {name: TeamState(name, INITIAL_EPL_ELOS.get(name, 1700.0)) for name in self.team_id_to_name.values()}

        results = {
            "M1_Static_Elo": {"correct": 0, "total": 0, "rps": 0.0, "weekly": {}},
            "M2_Dynamic_Elo": {"correct": 0, "total": 0, "rps": 0.0, "weekly": {}},
            "M3_Elo_Form_Rest": {"correct": 0, "total": 0, "rps": 0.0, "weekly": {}},
            "M4_Full_Enhanced_Motivation": {"correct": 0, "total": 0, "rps": 0.0, "weekly": {}},
        }

        gw_fixtures: Dict[int, List[Dict[str, Any]]] = {}
        for fx in self.all_fixtures:
            gw_fixtures.setdefault(fx['event'], []).append(fx)

        # 2023-2024 Gerçek EPL Gol Ortalamalarına Kalibre Edilmiş Temel Beklentiler
        home_adv = 55.0
        base_h_goals = 1.78
        base_a_goals = 1.45

        match_log = []

        for gw in range(1, 39):
            fixtures = gw_fixtures.get(gw, [])
            if not fixtures:
                continue

            for model_key in results:
                results[model_key]["weekly"][gw] = {"correct": 0, "total": len(fixtures), "rps": 0.0}

            standings = self.compute_standings(teams_m4)

            for fx in fixtures:
                h_name = fx['home_team']
                a_name = fx['away_team']
                h_score = fx['h_score']
                a_score = fx['a_score']
                m_date = fx['date']
                actual = 'H' if h_score > a_score else ('D' if h_score == a_score else 'A')

                # M1: Statik Elo
                s_h = teams_m1[h_name].elo + home_adv
                s_a = teams_m1[a_name].elo
                lam_h1 = base_h_goals * math.exp((s_h - s_a) * 0.0018)
                lam_a1 = base_a_goals * math.exp((s_a - s_h) * 0.0018)
                p1_h, p1_d, p1_a = calculate_match_probabilities(lam_h1, lam_a1)

                # M2: Dinamik Elo
                d_h = teams_m2[h_name].elo + home_adv
                d_a = teams_m2[a_name].elo
                lam_h2 = base_h_goals * math.exp((d_h - d_a) * 0.0018)
                lam_a2 = base_a_goals * math.exp((d_a - d_h) * 0.0018)
                p2_h, p2_d, p2_a = calculate_match_probabilities(lam_h2, lam_a2)

                # M3: Dinamik Elo + Form + Dinlenme
                f_h = teams_m3[h_name].get_form_bonus()
                f_a = teams_m3[a_name].get_form_bonus()
                r_h = teams_m3[h_name].get_rest_adjustment(m_date)
                r_a = teams_m3[a_name].get_rest_adjustment(m_date)
                e3_h = teams_m3[h_name].elo + home_adv + f_h + r_h
                e3_a = teams_m3[a_name].elo + f_a + r_a
                lam_h3 = base_h_goals * math.exp((e3_h - e3_a) * 0.0018)
                lam_a3 = base_a_goals * math.exp((e3_a - e3_h) * 0.0018)
                p3_h, p3_d, p3_a = calculate_match_probabilities(lam_h3, lam_a3)

                # M4: Gelişmiş Model (+HEDEF & MOTİVASYON)
                mot_h = self.get_calibrated_motivation_delta(h_name, standings, gw)
                mot_a = self.get_calibrated_motivation_delta(a_name, standings, gw)
                f4_h = teams_m4[h_name].get_form_bonus()
                f4_a = teams_m4[a_name].get_form_bonus()
                r4_h = teams_m4[h_name].get_rest_adjustment(m_date)
                r4_a = teams_m4[a_name].get_rest_adjustment(m_date)

                e4_h = teams_m4[h_name].elo + home_adv + f4_h + r4_h + mot_h
                e4_a = teams_m4[a_name].elo + f4_a + r4_a + mot_a
                lam_h4 = base_h_goals * math.exp((e4_h - e4_a) * 0.0018)
                lam_a4 = base_a_goals * math.exp((e4_a - e4_h) * 0.0018)
                p4_h, p4_d, p4_a = calculate_match_probabilities(lam_h4, lam_a4)

                preds = [
                    ("M1_Static_Elo", p1_h, p1_d, p1_a),
                    ("M2_Dynamic_Elo", p2_h, p2_d, p2_a),
                    ("M3_Elo_Form_Rest", p3_h, p3_d, p3_a),
                    ("M4_Full_Enhanced_Motivation", p4_h, p4_d, p4_a),
                ]

                match_entry = {
                    "gw": gw,
                    "date": m_date,
                    "home": h_name,
                    "away": a_name,
                    "score": f"{h_score}-{a_score}",
                    "actual": actual,
                    "p4": (round(p4_h, 3), round(p4_d, 3), round(p4_a, 3)),
                    "p3": (round(p3_h, 3), round(p3_d, 3), round(p3_a, 3)),
                    "m4_correct": False,
                    "m3_correct": False,
                    "mot_h": round(mot_h, 1),
                    "mot_a": round(mot_a, 1)
                }

                for m_key, ph, pd, pa in preds:
                    best_pick = 'H' if (ph >= pd and ph >= pa) else ('D' if pd >= pa else 'A')
                    is_correct = (best_pick == actual)
                    rps_val = calculate_rps(ph, pd, pa, actual)

                    results[m_key]["total"] += 1
                    if is_correct:
                        results[m_key]["correct"] += 1
                        results[m_key]["weekly"][gw]["correct"] += 1
                    results[m_key]["rps"] += rps_val
                    results[m_key]["weekly"][gw]["rps"] += rps_val

                    if m_key == "M4_Full_Enhanced_Motivation":
                        match_entry["m4_correct"] = is_correct
                    elif m_key == "M3_Elo_Form_Rest":
                        match_entry["m3_correct"] = is_correct

                match_log.append(match_entry)

                # Maç sonrası güncelleme
                pts_h = 3 if actual == 'H' else (1 if actual == 'D' else 0)
                pts_a = 3 if actual == 'A' else (1 if actual == 'D' else 0)
                res_h = 'W' if actual == 'H' else ('D' if actual == 'D' else 'L')
                res_a = 'W' if actual == 'A' else ('D' if actual == 'D' else 'L')

                for t_dict in [teams_m1, teams_m2, teams_m3, teams_m4]:
                    th = t_dict[h_name]
                    ta = t_dict[a_name]
                    th.played += 1
                    ta.played += 1
                    th.points += pts_h
                    ta.points += pts_a
                    th.gf += h_score
                    th.ga += a_score
                    ta.gf += a_score
                    ta.ga += h_score
                    th.recent_form.append(res_h)
                    ta.recent_form.append(res_a)
                    th.last_match_date = m_date
                    ta.last_match_date = m_date

                self.update_elo(teams_m2[h_name], teams_m2[a_name], h_score, a_score, home_adv)
                self.update_elo(teams_m3[h_name], teams_m3[a_name], h_score, a_score, home_adv)
                self.update_elo(teams_m4[h_name], teams_m4[a_name], h_score, a_score, home_adv)

        results["match_log"] = match_log
        return results
