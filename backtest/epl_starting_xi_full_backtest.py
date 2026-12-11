"""
İlk 11 Odaklı Tam Sezon (380 Maç) Tahmin Motoru (Starting XI Backtest)
Kullanıcının İlkesi: Sahadaki 11 oyuncu yaklaşık 60-90 dakika oynar ve maçın kaderini onlar belirler.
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
from backtest.epl_2425_weeks_6_to_10 import (
    TeamState2425, INITIAL_EPL_2425_ELOS, 
    calculate_opponent_relative_motivation, 
    apply_draw_protection_tactics, 
    calculate_match_probabilities, 
    pick_match_outcome, 
    update_elo
)
from backtest.epl_2425_full_remainder_season import load_all_absences


def run_starting_xi_backtest():
    fixtures_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/fpl_fixtures_2425.csv"
    teams_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/fpl_teams_2425.csv"
    players_raw_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/fpl_players_2425.csv"
    merged_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/merged_gw_2425.csv"

    # İlk 11 Motorunu Başlat
    xi_engine = StartingXIEngine(players_raw_path, merged_path)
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

    period_stats = {
        "Hafta 1-10 (Erken Sezon)": {"hits": 0, "total": 0, "top2": 0},
        "Hafta 11-20 (Orta Sezon)": {"hits": 0, "total": 0, "top2": 0},
        "Hafta 21-30 (Bahar Virajı)": {"hits": 0, "total": 0, "top2": 0},
        "Hafta 31-38 (Sezon Finali)": {"hits": 0, "total": 0, "top2": 0},
    }

    sample_lineups = []

    for fx in all_fixtures:
        gw = fx['gw']
        h_name, a_name = fx['home'], fx['away']
        h_score, a_score = fx['h_score'], fx['a_score']
        m_date = fx['date']
        actual = '1' if h_score > a_score else ('X' if h_score == a_score else '2')

        # 1. Sahadaki İlk 11 Gücünü Hesapla (Kullanıcının Vurguladığı 60-90 Dakika Ağırlığı)
        h_xi = xi_engine.calculate_lineup_strength(h_name, gw, teams[h_name].elo)
        a_xi = xi_engine.calculate_lineup_strength(a_name, gw, teams[a_name].elo)

        # 2. Form ve Dinlenme
        f_h = teams[h_name].get_form_bonus()
        f_a = teams[a_name].get_form_bonus()
        r_h = teams[h_name].get_rest_adjustment(m_date)
        r_a = teams[a_name].get_rest_adjustment(m_date)

        # 3. Rakip Seviyesine Göre Motivasyon
        sorted_standings = sorted(
            teams.items(),
            key=lambda item: (item[1].points, item[1].gd, item[1].gf),
            reverse=True
        )
        mot_h = calculate_opponent_relative_motivation(h_name, a_name, sorted_standings, teams, gw)
        mot_a = calculate_opponent_relative_motivation(a_name, h_name, sorted_standings, teams, gw)

        # Dead-Rubber (Hafta 28+)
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

        # Kilit Eksiklik Cezası
        abs_h = absences.get((h_name, gw), 0.0)
        abs_a = absences.get((a_name, gw), 0.0)

        # 4. Sektörel İlk 11 Eşleşmesi:
        # Sahadaki ilk 11'in net hücum vs savunma çatışması
        h_eff = h_xi["composite"] + home_adv + f_h + r_h + mot_h - abs_h
        a_eff = a_xi["composite"] + f_a + r_a + mot_a - abs_a

        # 5. '0-0'ı Koruma Taktik Motoru & Olasılıklar
        lam_h, lam_a, is_draw_parked = apply_draw_protection_tactics(h_eff, a_eff)
        ph, pd, pa = calculate_match_probabilities(lam_h, lam_a)

        # Rasyonel Seçim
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

        # Dönemsel sayaçlar
        if gw <= 10:
            p_key = "Hafta 1-10 (Erken Sezon)"
        elif gw <= 20:
            p_key = "Hafta 11-20 (Orta Sezon)"
        elif gw <= 30:
            p_key = "Hafta 21-30 (Bahar Virajı)"
        else:
            p_key = "Hafta 31-38 (Sezon Finali)"
        period_stats[p_key]["total"] += 1
        if is_hit:
            period_stats[p_key]["hits"] += 1
        if is_top2:
            period_stats[p_key]["top2"] += 1

        if gw in [1, 8, 14, 24] and len(sample_lineups) < 6:
            sample_lineups.append({
                "gw": gw,
                "home": h_name,
                "away": a_name,
                "score": f"{h_score}-{a_score}",
                "h_att": round(h_xi["attack"], 1),
                "a_def": round(a_xi["defense"], 1),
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
    print(" 🏟️ İLK 11 TABANLI 2024-2025 PREMIER LİG BÜYÜK ANALİZ RAPORU (380 MAÇ) 🏟️")
    print(" Prensip: Sahadaki 11 oyuncu ortalama 60-90 dk oynar; maçın kaderini sahadakiler belirler.")
    print("=" * 88)

    print("\n" + "-" * 88)
    print("📊 1. TÜM SEZON (380 MAÇ) BÜYÜK BAŞARI TABLOSU")
    print("-" * 88)
    acc = (correct_picks / total_matches) * 100
    top2_acc = (top2_hits / total_matches) * 100
    print(f" • Toplam Maç Sayısı           : {total_matches}")
    print(f" • 1X2 TEKİL İSABET (Tam Doğru): {correct_picks} / {total_matches} (%{acc:.1f})")
    print(f" • ÇİFTE ŞANS (Top-2) BAŞARISI : {top2_hits} / {total_matches} (%{top2_acc:.1f})")
    print(f" • Modelin [X] (Beraberlik) Tahmini : {draw_picks} maç (İsabet: {draw_hits})")
    print("-" * 88)

    print("\n" + "-" * 88)
    print("📅 2. DÖNEM BAZINDA İLK 11 PERFORMANSI")
    print("-" * 88)
    print(f"{'Dönem':<35} | {'1X2 İsabet':<15} | {'Çifte Şans %':<12}")
    print("-" * 88)
    for p_name, st in period_stats.items():
        p_acc = (st["hits"] / st["total"]) * 100
        p_top2 = (st["top2"] / st["total"]) * 100
        print(f"{p_name:<35} | {st['hits']}/{st['total']} (%{p_acc:.1f})   | %{p_top2:.1f}")
    print("-" * 88)

    print("\n" + "=" * 88)
    print("🔍 3. İLK 11 HÜCUM VS SAVUNMA EŞLEŞMESİNDEN ÖRNEK VAKALAR")
    print("=" * 88)
    print(f"{'Hafta':<5} | {'Karşılaşma':<30} | {'Skor':<6} | {'Ev Hüc.':<8} | {'Dep Sav.':<8} | {'Seçim':<6} | {'Durum'}")
    print("-" * 88)
    for s in sample_lineups:
        status = "✅ DOĞRU" if s["is_hit"] else "❌ YANLIŞ"
        match_str = f"{s['home'][:13]} vs {s['away'][:13]}"
        print(f"GW {s['gw']:<2} | {match_str:<30} | {s['score']:<6} | {s['h_att']:<8.1f} | {s['a_def']:<8.1f} | [{s['pick']}]   | {status}")
    print("=" * 88)


if __name__ == "__main__":
    run_starting_xi_backtest()
