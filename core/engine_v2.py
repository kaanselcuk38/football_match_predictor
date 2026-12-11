"""
Futbol Maç Tahmin Motoru V2 (Unified Adaptive Engine)
İyileştirmeler:
 1. Çift Katmanlı Güç: Ayrı Hücum Elo + Savunma Elo + Genel Kulüp Elo
 2. xG Ağırlıklı Güncelleme: Gol skoru (%65) + xG üstünlüğü (%35) harmanı
 3. Pürüzsüz Sigmoid '0-0'ı Koruma' (Smooth Low-Block) eğrisi
 4. Sızıntısız Dinamik İlk 11 & Otomatik Yıldız Eksikliği / Kırmızı Kart Dedektörü
 5. Bayesyen Sönümlemeli Kaleci Formu (Zor Gol Yiyen Kaleci - N0=6 Shrinkage)
 6. Kalibre Lig Gol Ortalaması (1.53 Ev / 1.24 Dep) & Dixon-Coles (rho=-0.08)
"""

import math
from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Optional, Set, Tuple, Any


def dixon_coles_tau(x: int, y: int, lh: float, la: float, rho: float = -0.08) -> float:
    """Düşük skorlu maçlar için Dixon-Coles korelasyon düzeltmesi."""
    if x == 0 and y == 0:
        return max(0.0, 1.0 - lh * la * rho)
    if x == 0 and y == 1:
        return max(0.0, 1.0 + lh * rho)
    if x == 1 and y == 0:
        return max(0.0, 1.0 + la * rho)
    if x == 1 and y == 1:
        return max(0.0, 1.0 - rho)
    return 1.0


def poisson_pmf(k: int, lamb: float) -> float:
    """Poisson olasılık kütle fonksiyonu."""
    if lamb <= 0.0:
        return 1.0 if k == 0 else 0.0
    return (lamb ** k) * math.exp(-lamb) / math.factorial(k)


def calculate_match_probabilities_v2(
    lh: float,
    la: float,
    max_goals: int = 7,
    rho: float = -0.08
) -> Dict[str, Any]:
    """Dixon-Coles düzeltmeli skor matrisinden 1X2, Alt/Üst 2.5, KG Var ve en olası skoru üretir."""
    ph = pd = pa = p_under25 = p_btts = 0.0
    best_score = (0, 0)
    best_score_p = -1.0

    for h in range(max_goals + 1):
        p_h_k = poisson_pmf(h, lh)
        for a in range(max_goals + 1):
            prob = p_h_k * poisson_pmf(a, la) * dixon_coles_tau(h, a, lh, la, rho)
            if h > a:
                ph += prob
            elif h == a:
                pd += prob
            else:
                pa += prob

            if h + a < 2.5:
                p_under25 += prob
            if h > 0 and a > 0:
                p_btts += prob

            if prob > best_score_p:
                best_score_p = prob
                best_score = (h, a)

    total = max(1e-9, ph + pd + pa)
    return {
        "p1": ph / total,
        "px": pd / total,
        "p2": pa / total,
        "p_under25": p_under25 / total,
        "p_over25": 1.0 - (p_under25 / total),
        "p_btts": p_btts / total,
        "top_score": f"{best_score[0]}-{best_score[1]}",
        "top_score_prob": best_score_p / total,
    }


class TeamStateV2:
    """Takımın genel, hücum, savunma Elo puanlarını, xG formunu ve oyuncu geçmişini tutar."""

    def __init__(self, name: str, initial_elo: float):
        self.name = name
        self.elo = initial_elo
        self.att_elo = initial_elo
        self.def_elo = initial_elo
        self.points = 0
        self.played = 0
        self.wins = 0
        self.draws = 0
        self.losses = 0
        self.gf = 0
        self.ga = 0
        self.xg_for = 0.0
        self.xg_against = 0.0
        self.results: List[str] = []
        self.xg_diffs: List[float] = []
        self.last_date: Optional[datetime] = None
        self.player_hist: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
        self.last_match_reds: Set[int] = set()

    @property
    def gd(self) -> int:
        return self.gf - self.ga

    def get_form_bonus(self) -> float:
        """Son 5 maçın skor (%55) ve xG üstünlüğü (%45) tabanlı ağırlıklı form puanı (-28..+28 Elo)."""
        if not self.results:
            return 0.0
        vmap = {"W": 1.0, "D": 0.0, "L": -1.0}
        res_vals = [vmap[r] for r in self.results[-5:]]
        weights = [1.0, 1.2, 1.5, 1.8, 2.2][-len(res_vals):]
        w_sum = sum(weights)
        res_score = sum(v * w for v, w in zip(res_vals, weights)) / w_sum

        xg_vals = [max(-2.0, min(2.0, d)) / 1.5 for d in self.xg_diffs[-5:]]
        xg_score = sum(v * w for v, w in zip(xg_vals, weights)) / w_sum
        return (0.55 * res_score + 0.45 * xg_score) * 28.0

    def get_rest_adjustment(self, match_date: datetime) -> float:
        """Fikstür yoğunluğu / dinlenme günü ayarı."""
        if self.last_date is None:
            return 0.0
        days = (match_date - self.last_date).days
        if days < 4:
            return -18.0
        if days >= 6:
            return 6.0
        return 0.0

    def get_gk_form(self, gk_pid: Optional[int]) -> Tuple[float, float]:
        """Bayesyen sönümlemeli (N0=6) kaleci direnç bonusu (-12..+12 Elo) ve xG baskı çarpanı."""
        if not gk_pid or gk_pid not in self.player_hist:
            return 0.0, 1.0
        starts = [h for h in self.player_hist[gk_pid] if h["starts"] == 1][-6:]
        if not starts:
            return 0.0, 1.0

        k = len(starts)
        xgc = sum(h["xgc"] for h in starts)
        gc = sum(h["gc"] for h in starts)
        saves = sum(h["saves"] for h in starts)

        gp_rate = (xgc - gc) / (k + 6.0)
        sot = saves + gc
        save_pct = saves / sot if sot > 0 else 0.70
        save_adj = (save_pct - 0.70) * (k / (k + 6.0))

        bonus = max(-12.0, min(12.0, gp_rate * 20.0 + save_adj * 25.0))
        suppression = math.exp(-bonus * 0.0020)
        return bonus, suppression

    def evaluate_lineup_and_absences(
        self,
        starters: List[Dict[str, Any]],
        start_prices: Dict[int, float]
    ) -> Dict[str, Any]:
        """
        Sahadaki ilk 11'in mevkisel gücünü hesaplar ve geçmişte düzenli oynayan
        kritik oyuncuların eksikliğini/kırmızı kart cezasını dinamik olarak tespit eder.
        """
        if not starters or len(starters) < 10:
            return {
                "composite": self.elo,
                "attack": self.att_elo,
                "defense": self.def_elo,
                "absence_penalty": 0.0,
                "missing_anchors": [],
                "gk_pid": None,
            }

        starter_ids = {p["id"] for p in starters}
        gk_pid = None
        pos_deltas: Dict[str, List[float]] = defaultdict(list)

        for p in starters:
            pid = p["id"]
            if p["pos"] == "GK":
                gk_pid = pid
            sc = start_prices.get(pid, 5.5)
            price_delta = max(-55.0, min(75.0, (sc - 5.8) * 11.0))

            hist = self.player_hist.get(pid, [])[-6:]
            if hist:
                avg_inf = sum(h["inf"] for h in hist) / len(hist)
                inf_delta = max(-35.0, min(45.0, (avg_inf - 18.0) * 1.1))
                w_season = min(0.80, len(hist) / 10.0)
                q_delta = (1.0 - w_season) * price_delta + w_season * inf_delta
            else:
                q_delta = price_delta

            pos_deltas[p["pos"]].append(q_delta)

        def group_elo(pos: str, base_val: float) -> float:
            vals = pos_deltas.get(pos, [])
            return base_val + (sum(vals) / len(vals) if vals else 0.0)

        gk_e = group_elo("GK", self.def_elo)
        def_e = group_elo("DEF", self.def_elo)
        mid_e = group_elo("MID", (self.att_elo + self.def_elo) / 2.0)
        fwd_e = group_elo("FWD", self.att_elo)

        composite = 0.75 * (0.12 * gk_e + 0.28 * def_e + 0.35 * mid_e + 0.25 * fwd_e) + 0.25 * self.elo
        attack = 0.75 * (0.55 * fwd_e + 0.45 * mid_e) + 0.25 * self.att_elo
        defense = 0.75 * (0.68 * def_e + 0.32 * gk_e) + 0.25 * self.def_elo

        absence_penalty = 0.0
        missing_anchors: List[str] = []

        if self.played >= 3:
            reg_scores = []
            for pid, hist in self.player_hist.items():
                recent = hist[-8:]
                start_rate = sum(h["starts"] for h in recent) / len(recent)
                avg_inf = sum(h["inf"] for h in recent) / len(recent)
                name = recent[-1]["name"]
                if start_rate >= 0.55:
                    reg_scores.append((pid, name, avg_inf))

            reg_scores.sort(key=lambda x: x[2], reverse=True)
            pen_tiers = [15.0, 11.0, 8.0, 6.0, 4.0]
            for idx, (pid, name, _) in enumerate(reg_scores[:5]):
                if pid not in starter_ids:
                    pen = pen_tiers[idx]
                    tag = ""
                    if pid in self.last_match_reds:
                        pen += 5.0
                        tag = " [Kırmızı Kart]"
                    absence_penalty += pen
                    missing_anchors.append(f"{name}{tag}")

        return {
            "composite": composite,
            "attack": attack,
            "defense": defense,
            "absence_penalty": min(35.0, absence_penalty),
            "missing_anchors": missing_anchors,
            "gk_pid": gk_pid,
        }


def calculate_opponent_motivation_v2(
    team_name: str,
    opp_name: str,
    standings: List[Tuple[str, TeamStateV2]],
    teams: Dict[str, TeamStateV2],
    gw: int
) -> float:
    """Rakip seviyesine göre görev bilinci, 6 puanlık maçlar ve sezon sonu rehavet ayarı."""
    ranks = {n: r for r, (n, _) in enumerate(standings, 1)}
    tr = ranks[team_name]
    o_r = ranks[opp_name]
    te = teams[team_name].elo
    oe = teams[opp_name].elo
    o_form = teams[opp_name].get_form_bonus()

    mot = 0.0
    if tr >= 15 or te < 1680:
        if o_r <= 5 or (oe - te) > 150:
            mot = -8.0 if o_form > 10.0 else 0.0
        elif o_r >= 15 or oe < 1680:
            mot = 32.0
        else:
            mot = 12.0
    elif tr <= 4 or te > 1900:
        if o_r <= 5:
            mot = 32.0
        elif o_r >= 15:
            mot = 8.0
        else:
            mot = 12.0

    if gw >= 28 and len(standings) >= 18:
        fourth_pts = standings[3][1].points
        releg_pts = standings[17][1].points
        tp = teams[team_name].points
        if 8 <= tr <= 14 and (fourth_pts - tp) > 9 and (tp - releg_pts) > 9:
            mot -= 25.0

    return mot


def predict_match_v2(
    home_team: TeamStateV2,
    away_team: TeamStateV2,
    h_starters: List[Dict[str, Any]],
    a_starters: List[Dict[str, Any]],
    start_prices: Dict[int, float],
    standings: List[Tuple[str, TeamStateV2]],
    teams_dict: Dict[str, TeamStateV2],
    match_date: datetime,
    gw: int,
    home_adv: float = 52.0
) -> Dict[str, Any]:
    """Tek bir maç için sızıntısız V2 olasılık ve gol beklentisi tahminini üretir."""
    h_xi = home_team.evaluate_lineup_and_absences(h_starters, start_prices)
    a_xi = away_team.evaluate_lineup_and_absences(a_starters, start_prices)

    h_gkb, h_gksup = home_team.get_gk_form(h_xi["gk_pid"])
    a_gkb, a_gksup = away_team.get_gk_form(a_xi["gk_pid"])

    mh = calculate_opponent_motivation_v2(home_team.name, away_team.name, standings, teams_dict, gw)
    ma = calculate_opponent_motivation_v2(away_team.name, home_team.name, standings, teams_dict, gw)

    fh = home_team.get_form_bonus()
    fa = away_team.get_form_bonus()
    rh = home_team.get_rest_adjustment(match_date)
    ra = away_team.get_rest_adjustment(match_date)

    hab = h_xi["absence_penalty"]
    aab = a_xi["absence_penalty"]

    comp_diff = (h_xi["composite"] + home_adv + fh + rh + mh - hab) - (
        a_xi["composite"] + fa + ra + ma - aab
    )

    h_att_eff = h_xi["attack"] + (home_adv * 0.54) + fh * 0.6 + rh * 0.5 + mh * 0.5 - hab * 0.6
    a_def_eff = a_xi["defense"] + fa * 0.4 + ra * 0.5 + ma * 0.5 - aab * 0.4 + a_gkb * 0.6
    a_att_eff = a_xi["attack"] + fa * 0.6 + ra * 0.5 + ma * 0.5 - aab * 0.6
    h_def_eff = h_xi["defense"] + (home_adv * 0.46) + fh * 0.4 + rh * 0.5 + mh * 0.5 - hab * 0.4 + h_gkb * 0.6

    att_def_h = 0.55 * (h_att_eff - a_def_eff) + 0.45 * comp_diff
    att_def_a = 0.55 * (a_att_eff - h_def_eff) - 0.45 * comp_diff

    lh = 1.53 * math.exp(att_def_h * 0.00175) * a_gksup
    la = 1.24 * math.exp(att_def_a * 0.00175) * h_gksup

    # Pürüzsüz Sigmoid Low-Block (0-0'ı Koruma)
    park = 1.0 / (1.0 + math.exp(-(abs(comp_diff) - 140.0) / 35.0))
    if comp_diff > 0:
        la *= (1.0 - 0.20 * park)
        lh *= (1.0 - 0.05 * park)
    else:
        lh *= (1.0 - 0.20 * park)
        la *= (1.0 - 0.05 * park)

    probs = calculate_match_probabilities_v2(lh, la)
    p1, px, p2 = probs["p1"], probs["px"], probs["p2"]

    if px > p1 and px > p2:
        pick = "X"
    elif p1 >= p2:
        pick = "1"
    else:
        pick = "2"

    ranked = sorted([("1", p1), ("X", px), ("2", p2)], key=lambda x: x[1], reverse=True)

    return {
        **probs,
        "pick": pick,
        "top2": [ranked[0][0], ranked[1][0]],
        "lam_h": lh,
        "lam_a": la,
        "comp_diff": comp_diff,
        "h_abs": hab,
        "a_abs": aab,
        "h_missing": h_xi["missing_anchors"],
        "a_missing": a_xi["missing_anchors"],
        "h_gk_bonus": h_gkb,
        "a_gk_bonus": a_gkb,
    }


def update_post_match_v2(
    home_team: TeamStateV2,
    away_team: TeamStateV2,
    h_score: int,
    a_score: int,
    h_players: List[Dict[str, Any]],
    a_players: List[Dict[str, Any]],
    lam_h: float,
    lam_a: float,
    match_date: datetime,
    home_adv: float = 52.0
) -> None:
    """Maç bittikten sonra takımların Elo, Hücum/Savunma Elo, xG ve oyuncu geçmişlerini günceller."""
    h_xg = sum(x["xg"] for x in h_players)
    a_xg = sum(x["xg"] for x in a_players)
    h_xgc = max([x["xgc"] for x in h_players if x["mins"] >= 45], default=a_xg)
    a_xgc = max([x["xgc"] for x in a_players if x["mins"] >= 45], default=h_xg)

    if h_score > a_score:
        res_h, res_a = "W", "L"
        pts_h, pts_a = 3, 0
        w_goal = 1.0
        home_team.wins += 1
        away_team.losses += 1
    elif h_score == a_score:
        res_h, res_a = "D", "D"
        pts_h, pts_a = 1, 1
        w_goal = 0.5
        home_team.draws += 1
        away_team.draws += 1
    else:
        res_h, res_a = "L", "W"
        pts_h, pts_a = 0, 3
        w_goal = 0.0
        home_team.losses += 1
        away_team.wins += 1

    home_team.played += 1
    away_team.played += 1
    home_team.points += pts_h
    away_team.points += pts_a
    home_team.gf += h_score
    home_team.ga += a_score
    away_team.gf += a_score
    away_team.ga += h_score
    home_team.xg_for += h_xg
    home_team.xg_against += h_xgc
    away_team.xg_for += a_xg
    away_team.xg_against += a_xgc
    home_team.results.append(res_h)
    away_team.results.append(res_a)
    home_team.xg_diffs.append(h_xg - h_xgc)
    away_team.xg_diffs.append(a_xg - a_xgc)
    home_team.last_date = match_date
    away_team.last_date = match_date

    # xG Ağırlıklı Elo Güncellemesi (%65 Gol + %35 xG Farkı)
    dr = (home_team.elo + home_adv) - away_team.elo
    we = 1.0 / (1.0 + 10.0 ** (-dr / 400.0))
    w_xg = 1.0 / (1.0 + math.exp(-(h_xg - a_xg) * 1.4))
    w_blend = 0.65 * w_goal + 0.35 * w_xg
    gd = abs(h_score - a_score)
    g = 1.0 if gd <= 1 else (1.5 if gd == 2 else (11.0 + gd) / 8.0)
    avg_played = (home_team.played + away_team.played) / 2.0
    k_factor = 30.0 if avg_played <= 6 else (25.0 if avg_played <= 10 else 22.0)
    delta = k_factor * g * (w_blend - we)
    home_team.elo += delta
    away_team.elo -= delta

    # Hücum ve Savunma Elo'larının bağımsız güncellemesi
    h_att_perf = (0.6 * h_score + 0.4 * h_xg) - lam_h
    a_att_perf = (0.6 * a_score + 0.4 * a_xg) - lam_a
    home_team.att_elo += 12.0 * h_att_perf
    away_team.def_elo -= 12.0 * h_att_perf
    away_team.att_elo += 12.0 * a_att_perf
    home_team.def_elo -= 12.0 * a_att_perf

    home_team.last_match_reds = {x["id"] for x in h_players if x["red"] > 0}
    away_team.last_match_reds = {x["id"] for x in a_players if x["red"] > 0}

    for x in h_players:
        home_team.player_hist[x["id"]].append(x)
    for x in a_players:
        away_team.player_hist[x["id"]].append(x)
