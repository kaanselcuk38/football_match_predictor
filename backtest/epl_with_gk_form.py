"""
Zor Gol Yiyen Kaleci Formu Entegre Edilmiş 2024-2025 Tam Sezon (380 Maç) Tahmin Motoru
"""

import os
import sys
import csv
import math
from datetime import datetime
from typing import Dict, List, Tuple, Any

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.starting_xi_engine import StartingXIEngine
from core.goalkeeper_form_engine import GoalkeeperFormEngine
from backtest.epl_2425_weeks_6_to_10 import (
    TeamState2425, INITIAL_EPL_2425_ELOS, 
    calculate_opponent_relative_motivation, 
    apply_draw_protection_tactics, 
    calculate_match_probabilities, 
    pick_match_outcome, 
    update_elo
)
from backtest.epl_2425_full_remainder_season import load_all_absences


def run_gk_form_full_season():
    fixtures_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/fpl_fixtures_2425.csv"
    teams_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/fpl_teams_2425.csv"
    players_raw_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/fpl_players_2425.csv"
    merged_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/merged_gw_2425.csv"

    # Motorları Başlat
    xi_engine = StartingXIEngine(players_raw_path, merged_path)
    gk_engine = GoalkeeperFormEngine(merged_path)
    absences = load_all_absences(merged_path)

    team_map = {}
    with open(teams_path, mode='r', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            team_map[int(r['id'])] = r['name']

    all_fixtures = []
    with open(fixtures_path, mode='r', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if r['event'] and r['finished'] == 'True':
                all_fixtures.append({
                    "id": int(r['id']),
                    "gw": int(r['event']),
                    "date": datetime.strptime(r['kickoff_time'], "%Y-%m-%dT%H:%M:%SZ"),
                    "home": team_map[int(r['team_h'])],
                    "away": team_map[int(r['team_a'])],
                    "h_score": int(r['team_h_score']),
                    "a_score": int(r['team_a_score']),
                })

    all_fixtures.sort(key=lambda x: (x['date'], x['id']))
    teams = {name: TeamState2425(name, INITIAL_EPL_2425_ELOS.get(name, 1700.0)) for name in team_map.values()}
    home_adv = 55.0

    total_matches = len(all_fixtures)
    correct_picks = 0
    top2_hits = 0
    draw_picks = 0
    draw_hits = 0

    hot_gk_matches = []

    for fx in all_fixtures:
        gw = fx['gw']
        h_name, a_name = fx['home'], fx['away']
        h_score, a_score = fx['h_score'], fx['a_score']
        m_date = fx['date']
        actual = '1' if h_score > a_score else ('X' if h_score == a_score else '2')

        # 1. Sahadaki İlk 11 Gücü
        h_xi = xi_engine.calculate_lineup_strength(h_name, gw, teams[h_name].elo)
        a_xi = xi_engine.calculate_lineup_strength(a_name, gw, teams[a_name].elo)

        # 2. Kaleci Formu (Zor Gol Yiyen Kaleci İndeksi)
        h_gk_name = gk_engine.get_starting_gk(h_name, gw)
        a_gk_name = gk_engine.get_starting_gk(a_name, gw)

        h_gk_info = gk_engine.calculate_gk_form_bonus(h_gk_name, gw)
        a_gk_info = gk_engine.calculate_gk_form_bonus(a_gk_name, gw)

        h_gk_elo = h_gk_info["elo_bonus"]
        a_gk_elo = a_gk_info["elo_bonus"]

        # 3. Form ve Dinlenme
        f_h = teams[h_name].get_form_bonus()
        f_a = teams[a_name].get_form_bonus()
        r_h = teams[h_name].get_rest_adjustment(m_date)
        r_a = teams[a_name].get_rest_adjustment(m_date)

        # 4. Motivasyon ve Cezalar
        sorted_standings = sorted(teams.items(), key=lambda item: (item[1].points, item[1].gd, item[1].gf), reverse=True)
        mot_h = calculate_opponent_relative_motivation(h_name, a_name, sorted_standings, teams, gw)
        mot_a = calculate_opponent_relative_motivation(a_name, h_name, sorted_standings, teams, gw)

        if gw >= 28:
            fourth_pts = sorted_standings[3][1].points if len(sorted_standings) > 3 else 50
            releg_pts = sorted_standings[17][1].points if len(sorted_standings) > 17 else 25
            for t_name, m_sign in [(h_name, 'h'), (a_name, 'a')]:
                t_rank = next((r for r, (n, _) in enumerate(sorted_standings, 1) if n == t_name), 10)
                t_pts = teams[t_name].points
                if 8 <= t_rank <= 14 and (fourth_pts - t_pts) > 9 and (t_pts - releg_pts) > 9:
                    if m_sign == 'h':
                        mot_h -= 25.0
                    else:
                        mot_a -= 25.0

        abs_h = absences.get((h_name, gw), 0.0)
        abs_a = absences.get((a_name, gw), 0.0)

        # Kaleci form bonusu takımın savunma direncini doğrudan artırır
        h_eff = h_xi["composite"] + home_adv + f_h + r_h + mot_h - abs_h + (h_gk_elo * 0.5)
        a_eff = a_xi["composite"] + f_a + r_a + mot_a - abs_a + (a_gk_elo * 0.5)

        lam_h, lam_a, is_draw_parked = apply_draw_protection_tactics(h_eff, a_eff)

        # Kalecinin form çarpanı rakibin xG'sini doğrudan baskılar
        lam_h *= a_gk_info["xg_suppression"] # Deplasman kalecisi ev sahibinin golünü baskılar
        lam_a *= h_gk_info["xg_suppression"] # Ev sahibi kalecisi deplasmanın golünü baskılar

        ph, pd, pa = calculate_match_probabilities(lam_h, lam_a)

        diff = abs(ph - pa)
        if is_draw_parked and pd >= 0.23 and diff <= 0.20:
            pick = 'X'
        elif diff <= 0.09 and pd >= 0.25:
            pick = 'X'
        elif ph >= pa:
            pick = '1'
        else:
            pick = '2'

        prob_list = sorted([('1', ph), ('X', pd), ('2', pa)], key=lambda x: x[1], reverse=True)
        top2 = [prob_list[0][0], prob_list[1][0]]
        is_top2 = (actual in top2)
        is_hit = (pick == actual)

        if is_hit:
            correct_picks += 1
        if is_top2:
            top2_hits += 1
        if pick == 'X':
            draw_picks += 1
            if actual == 'X':
                draw_hits += 1

        if (h_gk_elo >= 15.0 or a_gk_elo >= 15.0) and len(hot_gk_matches) < 8:
            hot_gk_matches.append({
                "gw": gw,
                "match": f"{h_name} vs {a_name}",
                "score": f"{h_score}-{a_score}",
                "h_gk": f"{h_gk_name} (+{h_gk_elo})" if h_gk_elo >= 15.0 else "-",
                "a_gk": f"{a_gk_name} (+{a_gk_elo})" if a_gk_elo >= 15.0 else "-",
                "pick": pick,
                "actual": actual,
                "is_hit": is_hit
            })

        # Güncelleme
        pts_h = 3 if actual == '1' else (1 if actual == 'X' else 0)
        pts_a = 3 if actual == '2' else (1 if actual == 'X' else 0)
        res_h = 'W' if actual == '1' else ('D' if actual == 'X' else 'L')
        res_a = 'W' if actual == '2' else ('D' if actual == 'X' else 'L')

        th = teams[h_name]
        ta = teams[a_name]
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

        update_elo(th, ta, h_score, a_score, home_adv)

    print("=" * 88)
    print(" 🧤 ZOR GOL YİYEN KALECİ FORMU ENTEGRELİ PREMIER LİG ANALİZİ (380 MAÇ) 🧤")
    print(" Metrikler: Kurtarılan Gol (xGC - GC) | Clean Sheet Sıklığı | Kurtarış % (Save %)")
    print("=" * 88)

    acc = (correct_picks / total_matches) * 100
    top2_acc = (top2_hits / total_matches) * 100
    print(f"\n📈 1. TÜM SEZON PERFORMANSI")
    print("-" * 88)
    print(f" • Toplam Maç Sayısı           : {total_matches}")
    print(f" • 1X2 TEKİL İSABET (Tam Doğru): {correct_picks} / {total_matches} (%{acc:.1f})")
    print(f" • ÇİFTE ŞANS (Top-2) BAŞARISI : {top2_hits} / {total_matches} (%{top2_acc:.1f})")
    print(f" • Modelin [X] (Beraberlik) Tahmini : {draw_picks} maç (İsabet: {draw_hits})")
    print("-" * 88)

    print("\n🔍 2. 'DUVAR / ZOR GOL YİYEN' KALECİLERİN ETKİ ETTİĞİ ÖRNEK MAÇLAR")
    print("-" * 88)
    print(f"{'Hafta':<5} | {'Karşılaşma':<30} | {'Skor':<6} | {'Ev Sahibi Kaleci':<22} | {'Dep Kaleci':<22} | {'Durum'}")
    print("-" * 88)
    for m in hot_gk_matches:
        status = "✅ DOĞRU" if m["is_hit"] else "❌ YANLIŞ"
        print(f"GW {m['gw']:<2} | {m['match'][:28]:<30} | {m['score']:<6} | {m['h_gk']:<22} | {m['a_gk']:<22} | {status}")
    print("=" * 88)


if __name__ == "__main__":
    run_gk_form_full_season()
