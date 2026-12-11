"""
Model Geliştirme ve Kalibrasyon Deneyi
Motivasyon çarpanını ve form ağırlıklarını optimize eder.
"""

import os
import sys
import math
from datetime import datetime

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from backtest.epl_backtester import EPLBacktester, TeamState, calculate_match_probabilities, calculate_rps, INITIAL_EPL_ELOS


def run_calibrated_experiment(
    motivation_max_elo: float = 35.0,
    dead_rubber_penalty: float = 30.0,
    title_race_boost: float = 25.0,
    doomed_relegation_penalty: float = 25.0
):
    fixtures_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/fpl_fixtures_2324.csv"
    teams_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/fpl_teams_2324.csv"

    bt = EPLBacktester(fixtures_path, teams_path)
    
    # 2 model koşturalım:
    # 1. M3: Dinamik Elo + Form + Dinlenme (Motivasyonsuz)
    # 2. M4_Calibrated: Dinamik Elo + Form + Dinlenme + Kalibre Edilmiş Mantıksal Motivasyon
    
    teams_m3 = {name: TeamState(name, INITIAL_EPL_ELOS.get(name, 1700.0)) for name in bt.team_id_to_name.values()}
    teams_m4 = {name: TeamState(name, INITIAL_EPL_ELOS.get(name, 1700.0)) for name in bt.team_id_to_name.values()}

    m3_correct, m4_correct = 0, 0
    m3_rps, m4_rps = 0.0, 0.0
    total = 0

    m3_late_correct, m4_late_correct = 0, 0
    late_total = 0

    gw_fixtures = {}
    for fx in bt.all_fixtures:
        gw_fixtures.setdefault(fx['event'], []).append(fx)

    home_adv = 55.0
    base_h_goals = 1.78
    base_a_goals = 1.45

    for gw in range(1, 39):
        fixtures = gw_fixtures.get(gw, [])
        if not fixtures:
            continue

        standings = bt.compute_standings(teams_m4)
        is_late_season = (gw >= 28)

        for fx in fixtures:
            h_name = fx['home_team']
            a_name = fx['away_team']
            h_score = fx['h_score']
            a_score = fx['a_score']
            m_date = fx['date']
            actual = 'H' if h_score > a_score else ('D' if h_score == a_score else 'A')

            # --- M3: Motivasyonsuz ---
            f_h = teams_m3[h_name].get_form_bonus()
            f_a = teams_m3[a_name].get_form_bonus()
            r_h = teams_m3[h_name].get_rest_adjustment(m_date)
            r_a = teams_m3[a_name].get_rest_adjustment(m_date)
            
            e3_h = teams_m3[h_name].elo + home_adv + f_h + r_h
            e3_a = teams_m3[a_name].elo + f_a + r_a
            lam_h3 = base_h_goals * math.exp((e3_h - e3_a) * 0.0018)
            lam_a3 = base_a_goals * math.exp((e3_a - e3_h) * 0.0018)
            p3_h, p3_d, p3_a = calculate_match_probabilities(lam_h3, lam_a3)

            # --- M4: Kalibre Edilmiş Motivasyon Elo Etkisi (Katkısal / Additive) ---
            # Motivasyonu Elo'yu 1.25 ile çarparak 400 puan uçurmak yerine
            # gerçekçi futbol dinamiği olarak +-35 Elo puanı aralığında modelliyoruz.
            def get_calibrated_motivation_delta(t_name):
                if gw < 6:
                    return 0.0
                rank = 1
                t_state = None
                for r, (n, s) in enumerate(standings, 1):
                    if n == t_name:
                        rank = r
                        t_state = s
                        break
                if not t_state:
                    return 0.0
                
                leader_pts = standings[0][1].points
                fourth_pts = standings[3][1].points if len(standings) > 3 else leader_pts
                relegation_line_pts = standings[17][1].points if len(standings) > 17 else 0
                pts = t_state.points

                season_weight = (gw / 38.0) ** 1.8

                # A. Şampiyonluk Yarışı (Man City / Arsenal / Liverpool)
                if rank <= 3 and (leader_pts - pts) <= 5:
                    return title_race_boost * season_weight

                # B. Şampiyonlar Ligi Yarışı (Aston Villa / Spurs)
                if 4 <= rank <= 6 and abs(pts - fourth_pts) <= 5:
                    return (title_race_boost * 0.7) * season_weight

                # C. Gerçek Küme Düşme Savaşı (Kurtulma umudu olanlar: 16-18. sıralar, max 4 puan fark)
                if 15 <= rank <= 18 and abs(pts - relegation_line_pts) <= 4:
                    return motivation_max_elo * season_weight

                # D. Teslim Olmuş / Umutsuz Düşenler (19-20. sıra ve 8+ puan geride olanlar: Demoralizasyon!)
                if rank >= 19 and (relegation_line_pts - pts) >= 8:
                    return -doomed_relegation_penalty * season_weight

                # E. Dead-Rubber (Hedefsiz Orta Sıra: Sezon sonu tatile girmiş takımlar)
                if gw >= 27 and 8 <= rank <= 14:
                    if (fourth_pts - pts) > 10 and (pts - relegation_line_pts) > 10:
                        return -dead_rubber_penalty * season_weight

                return 0.0

            mot_h = get_calibrated_motivation_delta(h_name)
            mot_a = get_calibrated_motivation_delta(a_name)

            f4_h = teams_m4[h_name].get_form_bonus()
            f4_a = teams_m4[a_name].get_form_bonus()
            r4_h = teams_m4[h_name].get_rest_adjustment(m_date)
            r4_a = teams_m4[a_name].get_rest_adjustment(m_date)

            e4_h = teams_m4[h_name].elo + home_adv + f4_h + r4_h + mot_h
            e4_a = teams_m4[a_name].elo + f4_a + r4_a + mot_a
            lam_h4 = base_h_goals * math.exp((e4_h - e4_a) * 0.0018)
            lam_a4 = base_a_goals * math.exp((e4_a - e4_h) * 0.0018)
            p4_h, p4_d, p4_a = calculate_match_probabilities(lam_h4, lam_a4)

            # Değerlendirme
            pick3 = 'H' if (p3_h >= p3_d and p3_h >= p3_a) else ('D' if p3_d >= p3_a else 'A')
            pick4 = 'H' if (p4_h >= p4_d and p4_h >= p4_a) else ('D' if p4_d >= p4_a else 'A')

            if pick3 == actual:
                m3_correct += 1
                if is_late_season:
                    m3_late_correct += 1
            if pick4 == actual:
                m4_correct += 1
                if is_late_season:
                    m4_late_correct += 1

            m3_rps += calculate_rps(p3_h, p3_d, p3_a, actual)
            m4_rps += calculate_rps(p4_h, p4_d, p4_a, actual)

            total += 1
            if is_late_season:
                late_total += 1

            # Durum güncellemeleri
            pts_h = 3 if actual == 'H' else (1 if actual == 'D' else 0)
            pts_a = 3 if actual == 'A' else (1 if actual == 'D' else 0)
            res_h = 'W' if actual == 'H' else ('D' if actual == 'D' else 'L')
            res_a = 'W' if actual == 'A' else ('D' if actual == 'D' else 'L')

            for t_dict in [teams_m3, teams_m4]:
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

            bt.update_elo(teams_m3[h_name], teams_m3[a_name], h_score, a_score)
            bt.update_elo(teams_m4[h_name], teams_m4[a_name], h_score, a_score)

    return {
        "m3_acc": (m3_correct / total) * 100,
        "m4_acc": (m4_correct / total) * 100,
        "m3_rps": m3_rps / total,
        "m4_rps": m4_rps / total,
        "m3_late_acc": (m3_late_correct / late_total) * 100,
        "m4_late_acc": (m4_late_correct / late_total) * 100,
        "m3_total_corr": m3_correct,
        "m4_total_corr": m4_correct,
        "m3_late_corr": m3_late_correct,
        "m4_late_corr": m4_late_correct,
        "late_total": late_total
    }


if __name__ == "__main__":
    res = run_calibrated_experiment(
        motivation_max_elo=40.0,
        dead_rubber_penalty=30.0,
        title_race_boost=30.0,
        doomed_relegation_penalty=30.0
    )
    print("Kalibrasyon Deneyi Sonuçları:")
    print(f"M3 (Motivasyonsuz)     : Genel %{res['m3_acc']:.2f} ({res['m3_total_corr']}/380) | Sezon Sonu: %{res['m3_late_acc']:.2f} ({res['m3_late_corr']}/{res['late_total']}) | RPS: {res['m3_rps']:.4f}")
    print(f"M4 (Kalibre Motivasyon): Genel %{res['m4_acc']:.2f} ({res['m4_total_corr']}/380) | Sezon Sonu: %{res['m4_late_acc']:.2f} ({res['m4_late_corr']}/{res['late_total']}) | RPS: {res['m4_rps']:.4f}")
