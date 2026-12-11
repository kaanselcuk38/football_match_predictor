"""
2026-2027 İngiltere Premier Lig İlk 13 Hafta (130 Maç) Model V1 vs V2 Karşılaştırması
ve 14. Hafta (Gelecek Hafta) Öngörü Raporu

Veri Kaynakları (Sıfır Veri Sızıntısı):
 - 2025-26 Sezon Sonu Elo Taşıması (fpl_fixtures_2526.csv)
 - 2026-27 Sezon Başı Kadro Değerleri (now_cost - cost_change_start)
 - 2026-27 Resmi FPL API Canlı Oyuncu & Maç Verileri (GW 1 - GW 13)
"""

import os
import sys
import csv
import json
import math
from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Tuple, Any

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.engine_v2 import (
    TeamStateV2,
    predict_match_v2,
    update_post_match_v2,
)
from backtest.epl_2425_weeks_6_to_10 import (
    TeamState2425,
    INITIAL_EPL_2425_ELOS,
    calculate_opponent_relative_motivation,
    apply_draw_protection_tactics,
    calculate_match_probabilities,
    update_elo as update_elo_v1,
)

DATA_DIR = os.path.join(PROJECT_ROOT, "data")
POS_MAP = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}


def compute_rps(p1: float, px: float, p2: float, actual: str) -> float:
    o1 = 1.0 if actual == "1" else 0.0
    ox = 1.0 if actual == "X" else 0.0
    return 0.5 * ((p1 - o1) ** 2 + ((p1 + px) - (o1 + ox)) ** 2)


def compute_2026_27_initial_elos(bs: Dict[str, Any]) -> Tuple[Dict[str, float], Dict[int, float]]:
    """
    2024-25 -> 2025-26 gerçek sonuçlarından sezon başı Elo taşır ve
    2026-27 sezon öncesi FPL açılış fiyatlarıyla harmanlar (sıfır gelecek bilgisi).
    """
    def sim_elo(fix_csv: str, teams_csv: str, start_elos: Dict[str, float]) -> Dict[str, float]:
        tmap = {int(r["id"]): r["name"] for r in csv.DictReader(open(teams_csv, encoding="utf-8"))}
        elos = {name: start_elos.get(name, 1615.0) for name in tmap.values()}
        fx = []
        with open(fix_csv, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["event"] and r["finished"] == "True":
                    fx.append({
                        "id": int(r["id"]),
                        "date": datetime.strptime(r["kickoff_time"], "%Y-%m-%dT%H:%M:%SZ"),
                        "h": tmap[int(r["team_h"])],
                        "a": tmap[int(r["team_a"])],
                        "hs": int(r["team_h_score"]),
                        "as": int(r["team_a_score"]),
                    })
        fx.sort(key=lambda x: (x["date"], x["id"]))
        for m in fx:
            h, a, hs, as_ = m["h"], m["a"], m["hs"], m["as"]
            dr = (elos[h] + 52.0) - elos[a]
            we = 1.0 / (1.0 + 10.0 ** (-dr / 400.0))
            w = 1.0 if hs > as_ else (0.5 if hs == as_ else 0.0)
            gd = abs(hs - as_)
            g = 1.0 if gd <= 1 else (1.5 if gd == 2 else (11.0 + gd) / 8.0)
            d = 20.0 * g * (w - we)
            elos[h] += d
            elos[a] -= d
        return elos

    e24_end = sim_elo(
        os.path.join(DATA_DIR, "fpl_fixtures_2425.csv"),
        os.path.join(DATA_DIR, "fpl_teams_2425.csv"),
        INITIAL_EPL_2425_ELOS,
    )
    e25_start = {n: 0.70 * e24_end.get(n, 1615.0) + 0.30 * 1730.0 for n in e24_end}
    e25_end = sim_elo(
        os.path.join(DATA_DIR, "fpl_fixtures_2526.csv"),
        os.path.join(DATA_DIR, "fpl_teams_2526.csv"),
        e25_start,
    )

    start_prices: Dict[int, float] = {}
    for el in bs["elements"]:
        start_prices[el["id"]] = (el["now_cost"] - el["cost_change_start"]) / 10.0

    initial_elos: Dict[str, float] = {}
    for t in bs["teams"]:
        name = t["name"]
        players = [el for el in bs["elements"] if el["team"] == t["id"]]
        sc = sorted([(el["now_cost"] - el["cost_change_start"]) / 10.0 for el in players], reverse=True)
        top14 = sum(sc[:14]) / max(1, len(sc[:14]))
        market_elo = 1730.0 + (top14 - 5.8) * 165.0
        if name in e25_end:
            carry = 0.70 * e25_end[name] + 0.30 * 1730.0
            initial_elos[name] = round(0.75 * carry + 0.25 * market_elo, 1)
        else:
            initial_elos[name] = round(0.65 * 1605.0 + 0.35 * market_elo, 1)

    return initial_elos, start_prices


def load_2026_27_player_match_map(bs: Dict[str, Any], raw_fixtures: List[Dict[str, Any]]) -> Dict[Tuple[int, str], List[Dict[str, Any]]]:
    """GW 1-13 canlı JSON ve GW 1-10 CSV'yi birleştirerek her maçın oyuncu kayıtlarını çıkarır."""
    teams = {t["id"]: t["name"] for t in bs["teams"]}
    el_meta = {
        e["id"]: {
            "name": e["web_name"],
            "team": teams[e["team"]],
            "pos": POS_MAP[e["element_type"]],
        }
        for e in bs["elements"]
    }
    fx_teams = {m["id"]: (teams[m["team_h"]], teams[m["team_a"]]) for m in raw_fixtures}

    # GW 1-10 CSV'den erken transfer olanların o haftaki takımını al (varsa)
    csv_team_override: Dict[Tuple[int, int], str] = {}
    merged_csv = os.path.join(DATA_DIR, "merged_gw_2627.csv")
    if os.path.exists(merged_csv):
        with open(merged_csv, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                csv_team_override[(int(r["fixture"]), int(r["element"]))] = r["team"]

    fixture_players: Dict[Tuple[int, str], List[Dict[str, Any]]] = defaultdict(list)

    for gw in range(1, 14):
        live_path = os.path.join(DATA_DIR, "fpl_live_2627", f"gw_{gw}.json")
        if not os.path.exists(live_path):
            continue
        with open(live_path, encoding="utf-8") as f:
            gw_data = json.load(f)

        for el in gw_data["elements"]:
            pid = el["id"]
            meta = el_meta.get(pid)
            if not meta:
                continue
            stats = el["stats"]
            for exp in el.get("explain", []):
                fid = exp["fixture"]
                if fid not in fx_teams:
                    continue
                t_name = csv_team_override.get((fid, pid), meta["team"])
                if t_name not in fx_teams[fid]:
                    continue
                fixture_players[(fid, t_name)].append({
                    "id": pid,
                    "name": meta["name"],
                    "pos": meta["pos"],
                    "starts": int(stats.get("starts") or 0),
                    "mins": int(stats.get("minutes") or 0),
                    "inf": float(stats.get("influence") or 0.0),
                    "xg": float(stats.get("expected_goals") or 0.0),
                    "xgc": float(stats.get("expected_goals_conceded") or 0.0),
                    "gc": float(stats.get("goals_conceded") or 0.0),
                    "saves": float(stats.get("saves") or 0.0),
                    "cs": float(stats.get("clean_sheets") or 0.0),
                    "red": int(stats.get("red_cards") or 0),
                })

    return fixture_players


def run_2026_27_analysis():
    bs = json.load(open(os.path.join(DATA_DIR, "fpl_bootstrap_2627.json"), encoding="utf-8"))
    raw_fixtures = json.load(open(os.path.join(DATA_DIR, "fpl_fixtures_live_2627.json"), encoding="utf-8"))

    team_map = {t["id"]: t["name"] for t in bs["teams"]}
    initial_elos, start_prices = compute_2026_27_initial_elos(bs)
    fixture_players = load_2026_27_player_match_map(bs, raw_fixtures)

    finished_fx = []
    gw14_fx = []
    for m in raw_fixtures:
        ev = m.get("event")
        if not ev:
            continue
        item = {
            "id": m["id"],
            "gw": int(ev),
            "date": datetime.strptime(m["kickoff_time"], "%Y-%m-%dT%H:%M:%SZ"),
            "home": team_map[m["team_h"]],
            "away": team_map[m["team_a"]],
            "h_score": m.get("team_h_score"),
            "a_score": m.get("team_a_score"),
        }
        if m.get("finished") and 1 <= item["gw"] <= 13:
            finished_fx.append(item)
        elif item["gw"] == 14:
            gw14_fx.append(item)

    finished_fx.sort(key=lambda x: (x["date"], x["id"]))
    gw14_fx.sort(key=lambda x: (x["date"], x["id"]))

    # V1 vs V2 aynı sezon başı Elo ile başlatılır
    teams_v1 = {n: TeamState2425(n, initial_elos[n]) for n in team_map.values()}
    teams_v2 = {n: TeamStateV2(n, initial_elos[n]) for n in team_map.values()}

    v1_hits = v1_top2 = v1_ou = 0
    v1_rps = v1_ll = 0.0

    v2_hits = v2_top2 = v2_ou = 0
    v2_rps = v2_ll = 0.0

    gw_stats = {gw: {"v1_hits": 0, "v2_hits": 0, "v2_top2": 0, "total": 0} for gw in range(1, 14)}
    gw13_logs = []
    notable_wins = []
    absence_cases = []

    for fx in finished_fx:
        gw, fid = fx["gw"], fx["id"]
        hn, an = fx["home"], fx["away"]
        hs, as_ = int(fx["h_score"]), int(fx["a_score"])
        act = "1" if hs > as_ else ("X" if hs == as_ else "2")
        act_under = (hs + as_) < 2.5

        # --- V1 TAHMİNİ ---
        st1 = sorted(teams_v1.items(), key=lambda x: (x[1].points, x[1].gd, x[1].gf), reverse=True)
        e_h1 = (
            teams_v1[hn].elo + 55.0 + teams_v1[hn].get_form_bonus()
            + teams_v1[hn].get_rest_adjustment(fx["date"])
            + calculate_opponent_relative_motivation(hn, an, st1, teams_v1, gw)
        )
        e_a1 = (
            teams_v1[an].elo + teams_v1[an].get_form_bonus()
            + teams_v1[an].get_rest_adjustment(fx["date"])
            + calculate_opponent_relative_motivation(an, hn, st1, teams_v1, gw)
        )
        lh1, la1, park1 = apply_draw_protection_tactics(e_h1, e_a1)
        ph1, pd1, pa1 = calculate_match_probabilities(lh1, la1)
        diff1 = abs(ph1 - pa1)
        if park1 and pd1 >= 0.23 and diff1 <= 0.20:
            pk1 = "X"
        elif diff1 <= 0.09 and pd1 >= 0.25:
            pk1 = "X"
        elif ph1 >= pa1:
            pk1 = "1"
        else:
            pk1 = "2"

        p_under1 = sum(
            (math.exp(-lh1) * (lh1**h) / math.factorial(h)) * (math.exp(-la1) * (la1**a) / math.factorial(a))
            for h in range(3) for a in range(3 - h)
        )
        t2_1 = [x[0] for x in sorted([("1", ph1), ("X", pd1), ("2", pa1)], key=lambda x: x[1], reverse=True)[:2]]
        if pk1 == act:
            v1_hits += 1
            gw_stats[gw]["v1_hits"] += 1
        if act in t2_1:
            v1_top2 += 1
        if (p_under1 >= 0.50) == act_under:
            v1_ou += 1
        v1_rps += compute_rps(ph1, pd1, pa1, act)
        p_act1 = ph1 if act == "1" else (pd1 if act == "X" else pa1)
        v1_ll -= math.log(max(1e-6, p_act1))

        # --- V2 TAHMİNİ ---
        hp = fixture_players.get((fid, hn), [])
        ap = fixture_players.get((fid, an), [])
        h_starters = [x for x in hp if x["starts"] == 1]
        a_starters = [x for x in ap if x["starts"] == 1]

        st2 = sorted(teams_v2.items(), key=lambda x: (x[1].points, x[1].gd, x[1].gf), reverse=True)
        pred2 = predict_match_v2(
            teams_v2[hn], teams_v2[an],
            h_starters, a_starters, start_prices,
            st2, teams_v2, fx["date"], gw,
        )
        pk2 = pred2["pick"]
        is_hit2 = (pk2 == act)
        is_top2_2 = (act in pred2["top2"])

        if is_hit2:
            v2_hits += 1
            gw_stats[gw]["v2_hits"] += 1
        if is_top2_2:
            v2_top2 += 1
            gw_stats[gw]["v2_top2"] += 1
        if (pred2["p_under25"] >= 0.50) == act_under:
            v2_ou += 1
        v2_rps += compute_rps(pred2["p1"], pred2["px"], pred2["p2"], act)
        p_act2 = pred2["p1"] if act == "1" else (pred2["px"] if act == "X" else pred2["p2"])
        v2_ll -= math.log(max(1e-6, p_act2))

        gw_stats[gw]["total"] += 1

        if gw == 13:
            gw13_logs.append({
                "match": f"{hn} vs {an}",
                "score": f"{hs}-{as_}",
                "probs": f"%{pred2['p1']*100:.0f}-%{pred2['px']*100:.0f}-%{pred2['p2']*100:.0f}",
                "lam": f"{pred2['lam_h']:.2f}-{pred2['lam_a']:.2f}",
                "pick": pk2,
                "actual": act,
                "hit": is_hit2,
                "top2": is_top2_2,
                "miss": pred2["h_missing"] + pred2["a_missing"],
            })

        if pk1 != act and is_hit2:
            notable_wins.append((gw, f"{hn} vs {an}", f"{hs}-{as_}", pk1, pk2, pred2["p1"], pred2["px"], pred2["p2"]))

        if pred2["h_abs"] >= 15.0 or pred2["a_abs"] >= 15.0:
            absence_cases.append((gw, f"{hn} vs {an}", f"{hs}-{as_}", pred2["h_missing"], pred2["a_missing"], is_hit2))

        # --- MAÇ SONU GÜNCELLEMELERİ ---
        # V1 Update
        pts_h = 3 if act == "1" else (1 if act == "X" else 0)
        pts_a = 3 if act == "2" else (1 if act == "X" else 0)
        teams_v1[hn].played += 1; teams_v1[an].played += 1
        teams_v1[hn].points += pts_h; teams_v1[an].points += pts_a
        teams_v1[hn].gf += hs; teams_v1[hn].ga += as_
        teams_v1[an].gf += as_; teams_v1[an].ga += hs
        teams_v1[hn].recent_form.append("W" if act == "1" else ("D" if act == "X" else "L"))
        teams_v1[an].recent_form.append("W" if act == "2" else ("D" if act == "X" else "L"))
        teams_v1[hn].last_match_date = fx["date"]; teams_v1[an].last_match_date = fx["date"]
        update_elo_v1(teams_v1[hn], teams_v1[an], hs, as_, 55.0)

        # V2 Update
        update_post_match_v2(
            teams_v2[hn], teams_v2[an],
            hs, as_, hp, ap,
            pred2["lam_h"], pred2["lam_a"], fx["date"],
        )

    n = len(finished_fx)
    print("=" * 96)
    print(" 🚀 2026-2027 PREMIER LİG İLK 13 HAFTA (130 MAÇ) — MODEL V1 vs MODEL V2 PERFORMANS RAPORU 🚀")
    print("=" * 96)
    print(f"{'Metrik':<34} | {'Eski Model (V1)':<24} | {'Yeni Model (V2)':<24} | {'Fark'}")
    print("-" * 96)
    print(f"{'1X2 Tekil Tahmin İsabeti':<34} | {v1_hits}/{n} (%{v1_hits/n*100:.1f}){'':<10} | {v2_hits}/{n} (%{v2_hits/n*100:.1f}){'':<10} | {v2_hits-v1_hits:+d} maç")
    print(f"{'Çifte Şans (Top-2) İsabeti':<34} | {v1_top2}/{n} (%{v1_top2/n*100:.1f}){'':<10} | {v2_top2}/{n} (%{v2_top2/n*100:.1f}){'':<10} | {v2_top2-v1_top2:+d} maç")
    print(f"{'2.5 Gol Alt / Üst İsabeti':<34} | {v1_ou}/{n} (%{v1_ou/n*100:.1f}){'':<10} | {v2_ou}/{n} (%{v2_ou/n*100:.1f}){'':<10} | {v2_ou-v1_ou:+d} maç")
    print(f"{'Ortalama RPS (Düşük = Daha İyi)':<34} | {v1_rps/n:.4f}{'':<18} | {v2_rps/n:.4f}{'':<18} | {(v2_rps-v1_rps)/n:+.4f}")
    print(f"{'Ortalama Log-Loss (Düşük = İyi)':<34} | {v1_ll/n:.4f}{'':<18} | {v2_ll/n:.4f}{'':<18} | {(v2_ll-v1_ll)/n:+.4f}")
    print("=" * 96)

    print("\n📅 1. HAFTA HAFTA PERFORMANS (GW 1 - GW 13)")
    print("-" * 78)
    print(f"{'Hafta':<8} | {'V1 İsabet':<14} | {'V2 İsabet':<14} | {'V2 Çifte Şans (Top-2)'}")
    print("-" * 78)
    for gw in range(1, 14):
        s = gw_stats[gw]
        t = s["total"]
        print(f"GW {gw:<5} | {s['v1_hits']}/{t} (%{s['v1_hits']/t*100:>4.0f}){'':<4} | {s['v2_hits']}/{t} (%{s['v2_hits']/t*100:>4.0f}){'':<4} | {s['v2_top2']}/{t} (%{s['v2_top2']/t*100:>4.0f})")

    print("\n🔥 2. V2'NİN V1'E KARŞI ÇEVİRDİĞİ KRİTİK MAÇLAR (V1 ❌ -> V2 ✅)")
    print("-" * 96)
    for gw, m, sc, pk1, pk2, p1, px, p2 in notable_wins[:10]:
        print(f"GW {gw:<2} | {m:<32} | Skor: {sc:<5} | V1:[{pk1}] -> V2:[{pk2}] (%{p1*100:.0f}-%{px*100:.0f}-%{p2*100:.0f})")

    print("\n⚽ 3. SON HAFTA (GW 13: 1-3 ARALIK 2026) MAÇ MAÇ TAHMİN KARNESİ")
    print("-" * 96)
    print(f"{'Karşılaşma':<30} | {'Skor':<5} | {'xG (Ev-Dep)':<11} | {'Olasılık (1-X-2)':<17} | {'Tahmin':<6} | {'Durum'}")
    print("-" * 96)
    for g in gw13_logs:
        st = "✅ DOĞRU" if g["hit"] else ("🟡 TOP-2" if g["top2"] else "❌ YANLIŞ")
        print(f"{g['match'][:28]:<30} | {g['score']:<5} | {g['lam']:<11} | {g['probs']:<17} | [{g['pick']}]    | {st}")

    print("\n📊 4. GW 13 SONRASI 2026-27 GÜÇ SIRALAMASI VE xG KARŞILAŞTIRMASI (TOP 10 + DİP 5)")
    print("-" * 96)
    print(f"{'Sıra':<4} | {'Takım':<16} | {'Puan':<4} | {'Dinamik Elo':<11} | {'Hücum / Sav':<13} | {'Gerçek Av':<9} | {'xG Farkı'}")
    print("-" * 96)
    ranked_v2 = sorted(teams_v2.values(), key=lambda t: (t.points, t.gd, t.gf), reverse=True)
    for idx, t in enumerate(ranked_v2, 1):
        if idx <= 10 or idx >= 16:
            xgd = t.xg_for - t.xg_against
            print(f"{idx:>2}.  | {t.name:<16} | {t.points:<4} | {t.elo:<11.1f} | {t.att_elo:.0f} / {t.def_elo:.0f}  | {t.gd:>+9d} | {xgd:+.2f}")

    # --- 5. GW 14 GELECEK HAFTA TAHMİNLERİ ---
    if gw14_fx:
        print("\n🔮 5. GELECEK HAFTA (GW 14) MODEL V2 ÖNGÖRÜLERİ (MUHTEMEL İLK 11 & SAKAT/CEZALI FİLTRELİ)")
        print("-" * 96)
        print(f"{'Tarih':<11} | {'Karşılaşma':<30} | {'xG Beklenti':<11} | {'Olasılık (1-X-2)':<17} | {'Seçim':<5} | {'Favori Skor'}")
        print("-" * 96)

        # Her takımın en son düzenli ilk 11'ini çıkar (sakat/cezalıları düşerek)
        avail_map = {}
        for el in bs["elements"]:
            ch = el.get("chance_of_playing_next_round")
            is_ok = (el["status"] == "a") or (ch is not None and ch >= 75)
            avail_map[el["id"]] = is_ok

        def projected_xi(team_obj: TeamStateV2) -> List[Dict[str, Any]]:
            cands = []
            for pid, hist in team_obj.player_hist.items():
                if not avail_map.get(pid, True):
                    continue
                rec = hist[-4:]
                st_cnt = sum(x["starts"] for x in rec)
                if st_cnt > 0:
                    cands.append((st_cnt, rec[-1]["mins"], {
                        "id": pid, "name": rec[-1]["name"], "pos": rec[-1]["pos"], "starts": 1
                    }))
            # 1 GK + 10 saha içi (en düzenli 11)
            gks = [c[2] for c in sorted([c for c in cands if c[2]["pos"] == "GK"], key=lambda x: (x[0], x[1]), reverse=True)[:1]]
            outfield = [c[2] for c in sorted([c for c in cands if c[2]["pos"] != "GK"], key=lambda x: (x[0], x[1]), reverse=True)[:10]]
            return gks + outfield

        st_now = sorted(teams_v2.items(), key=lambda x: (x[1].points, x[1].gd, x[1].gf), reverse=True)
        for fx in gw14_fx:
            hn, an = fx["home"], fx["away"]
            pred = predict_match_v2(
                teams_v2[hn], teams_v2[an],
                projected_xi(teams_v2[hn]), projected_xi(teams_v2[an]),
                start_prices, st_now, teams_v2, fx["date"], 14,
            )
            dt_str = fx["date"].strftime("%d.%m.%Y")
            m_str = f"{hn[:13]} vs {an[:13]}"
            xg_str = f"{pred['lam_h']:.2f} - {pred['lam_a']:.2f}"
            pr_str = f"%{pred['p1']*100:.0f} - %{pred['px']*100:.0f} - %{pred['p2']*100:.0f}"
            print(f"{dt_str:<11} | {m_str:<30} | {xg_str:<11} | {pr_str:<17} | [{pred['pick']}]   | {pred['top_score']} (%{pred['top_score_prob']*100:.1f})")
    print("=" * 96)


if __name__ == "__main__":
    run_2026_27_analysis()
