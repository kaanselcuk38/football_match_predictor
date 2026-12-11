"""
2024-2025 İngiltere Premier Lig 11-15. Hafta (49 Maç) Tahmin ve Analiz Motoru
Tüm Gelişmiş Özellikler Devrede:
 1. Dinamik Elo & Form & Dinlenme
 2. Rakip Seviyesine Bağlı Motivasyon (Düşme potası vs Zirve maçı)
 3. 0-0'ı Koruma / Park the Bus Taktik Motoru
 4. Kadro Eksiklikleri, Sakatlıklar ve Kırmızı Kart Cezaları (Rodri, Odegaard, Kudus, vb.)
 5. Rasyonel Beraberlik Seçim Motoru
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


def load_absences_and_bans_all(merged_path: str) -> Dict[Tuple[str, int], float]:
    penalties = {}
    with open(merged_path, mode='r', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            r = int(row['round'])
            if r > 16:
                continue
            name = row['name']
            if name in STRUCTURAL_ANCHORS:
                starts = int(row['starts']) if row['starts'] else 0
                mins = int(row['minutes']) if row['minutes'] else 0
                if starts == 0 and mins < 30:
                    team = row['team']
                    penalties[(team, r)] = penalties.get((team, r), 0.0) + STRUCTURAL_ANCHORS[name]
    return penalties


def run_epl_2425_weeks_11_to_15():
    fixtures_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/fpl_fixtures_2425.csv"
    teams_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/fpl_teams_2425.csv"
    merged_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/merged_gw_2425.csv"

    absences = load_absences_and_bans_all(merged_path)

    team_map = {}
    with open(teams_path, mode='r', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            team_map[int(r['id'])] = r['name']

    all_fixtures = []
    with open(fixtures_path, mode='r', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if r['event'] and int(r['event']) <= 15 and r['finished'] == 'True':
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

    # 1. Aşama: Hafta 1-10 arasındaki 100 maçı dinamik olarak işle (durumları eksiksiz devral)
    for fx in all_fixtures:
        if fx['gw'] <= 10:
            h_name, a_name = fx['home'], fx['away']
            h_score, a_score = fx['h_score'], fx['a_score']
            m_date = fx['date']
            actual = '1' if h_score > a_score else ('X' if h_score == a_score else '2')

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

    # 2. Aşama: Hafta 11-15 arasındaki maçları tahmin et
    target_fixtures = [fx for fx in all_fixtures if 11 <= fx['gw'] <= 15]

    total_matches = len(target_fixtures)
    correct_picks = 0
    draw_picks_count = 0
    draw_hits_count = 0
    top2_hits = 0
    gw_correct = {gw: 0 for gw in range(11, 16)}
    gw_total = {gw: 0 for gw in range(11, 16)}

    print("=" * 90)
    print(" 🚀 2024-2025 PREMIER LİG 11 - 15. HAFTA (49 MAÇ) TAHMİN RAPORU 🚀")
    print(" Tüm Dinamikler Devrede: Kadro Eksiklikleri + Motivasyon + Beraberlik Motoru")
    print("=" * 90)

    current_gw = 0

    for fx in target_fixtures:
        gw = fx['gw']
        if gw != current_gw:
            current_gw = gw
            print(f"\n{'='*39} [ HAFTA {current_gw} ] {'='*39}")
            print(f"{'Tarih':<11} | {'Karşılaşma':<30} | {'Skor':<6} | {'Olasılık (1-X-2)':<18} | {'Seçim':<6} | {'Gerçek':<6} | {'Durum'}")
            print("-" * 90)

        sorted_standings = sorted(
            teams.items(),
            key=lambda item: (item[1].points, item[1].gd, item[1].gf),
            reverse=True
        )

        h_name = fx['home']
        a_name = fx['away']
        h_score = fx['h_score']
        a_score = fx['a_score']
        m_date = fx['date']
        actual = '1' if h_score > a_score else ('X' if h_score == a_score else '2')

        f_h = teams[h_name].get_form_bonus()
        f_a = teams[a_name].get_form_bonus()
        r_h = teams[h_name].get_rest_adjustment(m_date)
        r_a = teams[a_name].get_rest_adjustment(m_date)

        mot_h = calculate_opponent_relative_motivation(h_name, a_name, sorted_standings, teams, gw)
        mot_a = calculate_opponent_relative_motivation(a_name, h_name, sorted_standings, teams, gw)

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
        if actual in top2:
            top2_hits += 1

        if pick == 'X':
            draw_picks_count += 1
            if actual == 'X':
                draw_hits_count += 1

        is_hit = (pick == actual)
        if is_hit:
            correct_picks += 1
            gw_correct[gw] += 1
        gw_total[gw] += 1

        status_str = "✅ DOĞRU" if is_hit else "❌ YANLIŞ"
        match_str = f"{h_name[:13]} vs {a_name[:13]}"
        probs_str = f"%{ph*100:.0f} - %{pd*100:.0f} - %{pa*100:.0f}"
        date_str = m_date.strftime("%d.%m.%Y")

        print(f"{date_str:<11} | {match_str:<30} | {h_score}-{a_score:<4} | {probs_str:<18} | [{pick}]   | [{actual}]   | {status_str}")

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

    print("\n" + "=" * 90)
    print(" 🎯 11-15. HAFTA GENEL PERFORMANS VE DEĞERLENDİRME")
    print("=" * 90)
    acc = (correct_picks / total_matches) * 100
    top2_acc = (top2_hits / total_matches) * 100
    print(f" • Toplam Maç Sayısı           : {total_matches} (GW 15'te 1 maç ertelendi)")
    print(f" • DOĞRU BİLİNEN MAÇ (1X2)    : {correct_picks} / {total_matches} (%{acc:.1f})")
    print(f" • Çifte Şans Başarısı (Top-2) : {top2_hits} / {total_matches} (%{top2_acc:.1f})")
    print(f" • Modelin [X] (Beraberlik) Tahmin Sayısı : {draw_picks_count} maç (İsabet: {draw_hits_count})")
    print("-" * 90)
    print("📅 Hafta Hafta Başarı:")
    for gw in range(11, 16):
        c = gw_correct[gw]
        t = gw_total[gw]
        print(f"   - Hafta {gw:<2}: {c}/{t} Doğru (%{(c/t)*100:.1f})")
    print("=" * 90)


if __name__ == "__main__":
    run_epl_2425_weeks_11_to_15()
