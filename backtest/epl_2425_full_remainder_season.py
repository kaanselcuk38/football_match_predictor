"""
2024-2025 İngiltere Premier Lig Kalan Sezon (16-38. Hafta / 231 Maç) ve Tüm Sezon (380 Maç) Simülatörü
Tüm Öğrenilmiş Dinamikler:
 - Dinamik Elo & Form & Dinlenme
 - Rakip Seviyesine Göre Motivasyon & Dead-Rubber Rehaveti
 - 0-0'ı Koruma / Park the Bus Taktik Motoru
 - Kadro Eksiklikleri ve Kırmızı Kart Cezaları (38 Hafta Boyunca)
 - Rasyonel Beraberlik Seçim Motoru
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

from backtest.epl_2425_weeks_6_to_10 import (
    TeamState2425, INITIAL_EPL_2425_ELOS, 
    calculate_opponent_relative_motivation, 
    apply_draw_protection_tactics, 
    calculate_match_probabilities, 
    pick_match_outcome, 
    update_elo
)
from backtest.lineup_absence_model import STRUCTURAL_ANCHORS


def load_all_absences(merged_path: str) -> Dict[Tuple[str, int], float]:
    penalties = {}
    with open(merged_path, mode='r', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            r = int(row['round'])
            name = row['name']
            if name in STRUCTURAL_ANCHORS:
                starts = int(row['starts']) if row['starts'] else 0
                mins = int(row['minutes']) if row['minutes'] else 0
                if starts == 0 and mins < 30:
                    team = row['team']
                    penalties[(team, r)] = penalties.get((team, r), 0.0) + STRUCTURAL_ANCHORS[name]
    return penalties


def run_full_season_simulation():
    fixtures_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/fpl_fixtures_2425.csv"
    teams_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/fpl_teams_2425.csv"
    merged_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/merged_gw_2425.csv"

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

    # Metrik sayaçları
    part1_hits = 0      # Hafta 1-15 (149 maç)
    part1_total = 0
    part1_top2 = 0

    remainder_hits = 0  # Hafta 16-38 (231 maç)
    remainder_total = 0
    remainder_top2 = 0
    remainder_draw_picks = 0
    remainder_draw_hits = 0

    gw_stats = {}
    for gw in range(1, 39):
        gw_stats[gw] = {"hits": 0, "total": 0, "top2": 0}

    match_log_remainder = []

    for fx in all_fixtures:
        gw = fx['gw']
        h_name, a_name = fx['home'], fx['away']
        h_score, a_score = fx['h_score'], fx['a_score']
        m_date = fx['date']
        actual = '1' if h_score > a_score else ('X' if h_score == a_score else '2')

        # Dinamik durumlar
        sorted_standings = sorted(
            teams.items(),
            key=lambda item: (item[1].points, item[1].gd, item[1].gf),
            reverse=True
        )

        f_h = teams[h_name].get_form_bonus()
        f_a = teams[a_name].get_form_bonus()
        r_h = teams[h_name].get_rest_adjustment(m_date)
        r_a = teams[a_name].get_rest_adjustment(m_date)

        mot_h = calculate_opponent_relative_motivation(h_name, a_name, sorted_standings, teams, gw)
        mot_a = calculate_opponent_relative_motivation(a_name, h_name, sorted_standings, teams, gw)

        # Sezon sonu Dead-Rubber Rehavet Cezası (Hafta 28+, orta sıra rahat takımlar)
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

        e_h = teams[h_name].elo + home_adv + f_h + r_h + mot_h - abs_h
        e_a = teams[a_name].elo + f_a + r_a + mot_a - abs_a

        lam_h, lam_a, is_draw_parked = apply_draw_protection_tactics(e_h, e_a)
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

        gw_stats[gw]["total"] += 1
        if is_hit:
            gw_stats[gw]["hits"] += 1
        if is_top2:
            gw_stats[gw]["top2"] += 1

        if gw <= 15:
            part1_total += 1
            if is_hit:
                part1_hits += 1
            if is_top2:
                part1_top2 += 1
        else:
            remainder_total += 1
            if is_hit:
                remainder_hits += 1
            if is_top2:
                remainder_top2 += 1
            if pick == 'X':
                remainder_draw_picks += 1
                if actual == 'X':
                    remainder_draw_hits += 1

            match_log_remainder.append({
                "gw": gw,
                "date": m_date,
                "home": h_name,
                "away": a_name,
                "score": f"{h_score}-{a_score}",
                "pick": pick,
                "actual": actual,
                "probs": (ph, pd, pa),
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
        if actual == '1':
            th.wins += 1
            ta.losses += 1
        elif actual == 'X':
            th.draws += 1
            ta.draws += 1
        else:
            ta.wins += 1
            th.losses += 1
        th.recent_form.append(res_h)
        ta.recent_form.append(res_a)
        th.last_match_date = m_date
        ta.last_match_date = m_date

        update_elo(th, ta, h_score, a_score, home_adv)

    # Raporlama
    total_season = part1_total + remainder_total
    total_hits = part1_hits + remainder_hits
    total_top2 = part1_top2 + remainder_top2

    print("=" * 90)
    print(" 🏆 2024-2025 PREMIER LİG KALAN SEZON (HAFTA 16-38) VE TÜM SEZON BÜYÜK ANALİZİ 🏆")
    print(" Model: Dinamik Elo | Form | Rakip Motivasyonu | Kadro Eksikleri | Beraberlik Motoru")
    print("=" * 90)

    print("\n" + "-" * 90)
    print("📊 1. SEZON DÖNEMLERİ BAZINDA BÜYÜK KARŞILAŞTIRMA")
    print("-" * 90)
    print(f"{'Sezon Dönemi':<35} | {'Toplam Maç':<11} | {'1X2 İsabet':<14} | {'Çifte Şans %':<12}")
    print("-" * 90)
    print(f"{'İlk 15 Hafta (Simüle Edilmişti)':<35} | {part1_total:<11} | {part1_hits}/{part1_total} (%{part1_hits/part1_total*100:.1f}) | %{part1_top2/part1_total*100:.1f}")
    print(f"{'Kalan Sezon (Hafta 16 - 38)':<35} | {remainder_total:<11} | {remainder_hits}/{remainder_total} (%{remainder_hits/remainder_total*100:.1f}) | %{remainder_top2/remainder_total*100:.1f}")
    print("-" * 90)
    print(f"{'🔥 TÜM SEZON TOPLAMI (38 HAFTA)':<35} | {total_season:<11} | {total_hits}/{total_season} (%{total_hits/total_season*100:.1f}) | %{total_top2/total_season*100:.1f}")
    print("-" * 90)

    # 2. Kalan Sezonun Dönem Kırılımları
    print("\n" + "-" * 90)
    print("📅 2. KALAN SEZONUN (HAFTA 16-38) DÖNEM BAZINDA PERFORMANSI")
    print("-" * 90)
    sub_periods = [
        ("Kış Yoğun Fikstürü (Hafta 16 - 21)", range(16, 22)),
        ("Bahar Dönemeci (Hafta 22 - 29)", range(22, 30)),
        ("Kritik Şampiyonluk & Düşme Finali (Hafta 30 - 38)", range(30, 39)),
    ]

    for p_name, w_range in sub_periods:
        h = sum(gw_stats[w]["hits"] for w in w_range)
        t = sum(gw_stats[w]["total"] for w in w_range)
        t2 = sum(gw_stats[w]["top2"] for w in w_range)
        print(f" • {p_name:<48}: {h}/{t} Doğru (%{h/t*100:.1f}) | Çifte Şans: %{t2/t*100:.1f}")

    print("-" * 90)

    # 3. Kalan Sezonda Yakalanan Önemli Maçlar
    print("\n" + "=" * 90)
    print("🔍 3. KALAN SEZONDA (16-38. HAFTALAR) MODELİN YAKALADIĞI KRİTİK MAÇLAR")
    print("=" * 90)
    print(f"{'Hafta':<5} | {'Karşılaşma':<30} | {'Skor':<5} | {'Model Oranları (1-X-2)':<22} | {'Seçim':<6} | {'Durum'}")
    print("-" * 90)

    notable_picks = [
        m for m in match_log_remainder 
        if m["is_hit"] and (m["pick"] == 'X' or "Liverpool" in m["home"] or "Arsenal" in m["home"] or "Man City" in m["home"])
    ][:10]

    for m in notable_picks:
        ph, pd, pa = m["probs"]
        p_str = f"%{ph*100:.0f} - %{pd*100:.0f} - %{pa*100:.0f}"
        print(f"GW {m['gw']:<2} | {m['home'][:13]} vs {m['away'][:13]:<14} | {m['score']:<5} | {p_str:<22} | [{m['pick']}]   | ✅ DOĞRU")

    print("-" * 90)

    # 4. Sezon Sonu Puan Tablosu ve Tahmin Uyumu
    final_standings = sorted(
        teams.items(),
        key=lambda item: (item[1].points, item[1].gd, item[1].gf),
        reverse=True
    )

    print("\n" + "=" * 90)
    print("🏆 4. 2024-2025 PREMIER LİG SEZON SONU MODEL PUAN TABLOSU")
    print("=" * 90)
    print(f"{'Sıra':<5} | {'Takım':<20} | {'O':<4} | {'G':<4} | {'B':<4} | {'M':<4} | {'Av':<5} | {'Puan':<5} | {'Durum'}")
    print("-" * 90)

    for r, (t_name, s) in enumerate(final_standings, 1):
        status = ""
        if r == 1:
            status = "🥇 ŞAMPİYON"
        elif r <= 4:
            status = "🇪🇺 Şampiyonlar Ligi"
        elif r <= 6:
            status = "🇪🇺 Avrupa Ligi"
        elif r >= 18:
            status = "🔻 Küme Düşme"
        print(f"{r:<5} | {t_name:<20} | {s.played:<4} | {s.wins:<4} | {s.draws:<4} | {s.losses:<4} | {s.gd:<+5} | {s.points:<5} | {status}")
    print("=" * 90)


if __name__ == "__main__":
    run_full_season_simulation()
