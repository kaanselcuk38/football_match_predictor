"""
2026-2027 İngiltere Premier Lig 14. Hafta (5-6 Aralık 2026) Detaylı Tahmin Raporu
Model V2 ile GW 1-13 verilerinden öğrenilen güçler + güncel sakatlık/ceza & muhtemel ilk 11 analizi.
"""

import os
import sys
import json
import math
from datetime import datetime
from typing import Dict, List, Any

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.engine_v2 import (
    TeamStateV2,
    predict_match_v2,
    update_post_match_v2,
    dixon_coles_tau,
    poisson_pmf,
)
from backtest.epl_2627_v2_weeks_1_to_13 import (
    DATA_DIR,
    POS_MAP,
    compute_2026_27_initial_elos,
    load_2026_27_player_match_map,
    compute_rps,
)


def get_top_scorelines(lh: float, la: float, top_n: int = 3) -> List[str]:
    scores = []
    tot = 0.0
    for h in range(7):
        for a in range(7):
            p = poisson_pmf(h, lh) * poisson_pmf(a, la) * dixon_coles_tau(h, a, lh, la, -0.08)
            scores.append((f"{h}-{a}", p))
            tot += p
    scores.sort(key=lambda x: x[1], reverse=True)
    return [f"{s} (%{p/tot*100:.1f})" for s, p in scores[:top_n]]


def run_gw14_predictions():
    bs = json.load(open(os.path.join(DATA_DIR, "fpl_bootstrap_2627.json"), encoding="utf-8"))
    raw_fx = json.load(open(os.path.join(DATA_DIR, "fpl_fixtures_live_2627.json"), encoding="utf-8"))

    team_map = {t["id"]: t["name"] for t in bs["teams"]}
    init_elos, start_prices = compute_2026_27_initial_elos(bs)
    fixture_players = load_2026_27_player_match_map(bs, raw_fx)

    finished_fx = []
    gw14_fx = []
    for m in raw_fx:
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

    teams = {n: TeamStateV2(n, init_elos[n]) for n in team_map.values()}
    rps_sum = 0.0
    hits = 0

    for fx in finished_fx:
        gw, fid = fx["gw"], fx["id"]
        hn, an = fx["home"], fx["away"]
        hs, as_ = int(fx["h_score"]), int(fx["a_score"])
        act = "1" if hs > as_ else ("X" if hs == as_ else "2")
        hp, ap = fixture_players.get((fid, hn), []), fixture_players.get((fid, an), [])
        st = sorted(teams.items(), key=lambda x: (x[1].points, x[1].gd, x[1].gf), reverse=True)
        pr = predict_match_v2(
            teams[hn], teams[an],
            [x for x in hp if x["starts"] == 1],
            [x for x in ap if x["starts"] == 1],
            start_prices, st, teams, fx["date"], gw,
        )
        if pr["pick"] == act:
            hits += 1
        rps_sum += compute_rps(pr["p1"], pr["px"], pr["p2"], act)
        update_post_match_v2(teams[hn], teams[an], hs, as_, hp, ap, pr["lam_h"], pr["lam_a"], fx["date"])

    # Güncel Sakat & Cezalı Durumu (GW 14 Öncesi)
    avail_map = {}
    injured_notes: Dict[str, List[str]] = {n: [] for n in team_map.values()}
    for el in bs["elements"]:
        t_name = team_map[el["team"]]
        ch = el.get("chance_of_playing_next_round")
        st_code = el["status"]
        is_ok = (st_code == "a") or (ch is not None and ch >= 75)
        avail_map[el["id"]] = is_ok
        if not is_ok and el.get("minutes", 0) >= 270:
            tag = "Cezalı" if st_code == "s" else ("Sakat" if st_code == "i" else f"%{ch or 0}")
            injured_notes[t_name].append(f"{el['web_name']} ({tag})")

    def build_projected_xi(team_obj: TeamStateV2) -> List[Dict[str, Any]]:
        cands = []
        for pid, hist in team_obj.player_hist.items():
            if not avail_map.get(pid, True):
                continue
            rec = hist[-5:]
            st_cnt = sum(x["starts"] for x in rec)
            if st_cnt > 0:
                cands.append((st_cnt, rec[-1]["mins"], {
                    "id": pid, "name": rec[-1]["name"], "pos": rec[-1]["pos"], "starts": 1
                }))
        gks = [c[2] for c in sorted([c for c in cands if c[2]["pos"] == "GK"], key=lambda x: (x[0], x[1]), reverse=True)[:1]]
        outfield = [c[2] for c in sorted([c for c in cands if c[2]["pos"] != "GK"], key=lambda x: (x[0], x[1]), reverse=True)[:10]]
        return gks + outfield

    st_now = sorted(teams.items(), key=lambda x: (x[1].points, x[1].gd, x[1].gf), reverse=True)
    ranks = {n: r for r, (n, _) in enumerate(st_now, 1)}

    print("=" * 102)
    print(f" 🔮 2026-2027 PREMIER LİG 14. HAFTA (5-6 ARALIK 2026) MODEL V2 DETAYLI TAHMİN RAPORU 🔮")
    print(f" Baz Alınan Geçmiş: GW 1-13 (130 Maç | Kalibrasyon RPS: {rps_sum/len(finished_fx):.4f} | İsabet: {hits}/130)")
    print("=" * 102)

    for idx, fx in enumerate(gw14_fx, 1):
        hn, an = fx["home"], fx["away"]
        hxi, axi = build_projected_xi(teams[hn]), build_projected_xi(teams[an])
        pred = predict_match_v2(
            teams[hn], teams[an], hxi, axi, start_prices, st_now, teams, fx["date"], 14
        )
        p1, px, p2 = pred["p1"], pred["px"], pred["p2"]
        top_p = max(p1, px, p2)
        conf = "🔥 YÜKSEK" if top_p >= 0.60 else ("⚖️ ORTA" if top_p >= 0.45 else "🎲 DENGELİ / RİSKLİ")

        ou_pick = "2.5 ÜST" if pred["p_over25"] >= 0.52 else ("2.5 ALT" if pred["p_under25"] >= 0.52 else "ORTADA")
        btts_pick = f"KG VAR (%{pred['p_btts']*100:.1f})" if pred["p_btts"] >= 0.50 else f"KG YOK (%{(1.0 - pred['p_btts'])*100:.1f})"
        top_scores = get_top_scorelines(pred["lam_h"], pred["lam_a"], 3)

        h_gk_name = next((p["name"] for p in hxi if p["pos"] == "GK"), "-")
        a_gk_name = next((p["name"] for p in axi if p["pos"] == "GK"), "-")

        h_inj_str = ", ".join(injured_notes[hn][:4]) if injured_notes[hn] else "Tam kadro"
        a_inj_str = ", ".join(injured_notes[an][:4]) if injured_notes[an] else "Tam kadro"

        dt_str = fx["date"].strftime("%d.%m.%Y %H:%M UTC")
        print(f"\n[{idx:>2}] {hn} ({ranks[hn]}. | {teams[hn].points}p) vs {an} ({ranks[an]}. | {teams[an].points}p)  —  {dt_str}")
        print("-" * 102)
        print(f"  • Olasılık (1 - X - 2)  : %{p1*100:4.1f}  -  %{px*100:4.1f}  -  %{p2*100:4.1f}   ==> SEÇİM: [{pred['pick']}] ({conf})")
        print(f"  • Çifte Şans (Top-2)    : {'/'.join(pred['top2'])} (%{ (p1+px if set(pred['top2'])=={'1','X'} else (p2+px if set(pred['top2'])=={'2','X'} else p1+p2))*100:.1f})")
        print(f"  • Beklenen Gol (xG)     : {hn} {pred['lam_h']:.2f}  —  {pred['lam_a']:.2f} {an}")
        print(f"  • Gol & KG Pazarları    : {ou_pick} (Üst: %{pred['p_over25']*100:.1f} / Alt: %{pred['p_under25']*100:.1f}) | {btts_pick}")
        print(f"  • En Olası 3 Skor       : {' | '.join(top_scores)}")
        print(f"  • Kaleci Direnci        : {h_gk_name} ({pred['h_gk_bonus']:+.1f} Elo) vs {a_gk_name} ({pred['a_gk_bonus']:+.1f} Elo)")
        print(f"  • Eksikler / Cezalılar  : {hn}: [{h_inj_str}] | {an}: [{a_inj_str}]")
        if pred["h_missing"] or pred["a_missing"]:
            print(f"  • Otomatik Omurga Cezası: Ev: {', '.join(pred['h_missing']) or '-'} (-{pred['h_abs']:.0f}) | Dep: {', '.join(pred['a_missing']) or '-'} (-{pred['a_abs']:.0f})")

    print("\n" + "=" * 102)


if __name__ == "__main__":
    run_gw14_predictions()
