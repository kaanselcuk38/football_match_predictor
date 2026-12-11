"""
Zor Gol Yiyen Kaleci Formu Motoru (Goalkeeper Form & Resiliency Engine)
Kullanıcının Prensibi:
 'Zor gol yiyen kalecinin artan formunu ve kurtarış güvenini modele ekle.'
"""

import csv
import math
from typing import Dict, List, Tuple, Any


class GoalkeeperFormEngine:
    def __init__(self, merged_gw_path: str):
        self.merged_gw_path = merged_gw_path
        # (gk_name, gw) -> (saves, gc, xgc, cs)
        self.gk_match_records: Dict[str, Dict[int, Dict[str, float]]] = {}
        # (team, gw) -> starting_gk_name
        self.team_starting_gk: Dict[Tuple[str, int], str] = {}
        self.load_gk_data()

    def load_gk_data(self):
        with open(self.merged_gw_path, mode='r', encoding='utf-8') as f:
            for row in csv.DictReader(f):
                if row['position'] == 'GK' and row['starts'] == '1':
                    name = row['name']
                    team = row['team']
                    gw = int(row['round'])
                    saves = float(row['saves']) if row['saves'] else 0.0
                    gc = float(row['goals_conceded']) if row['goals_conceded'] else 0.0
                    xgc = float(row['expected_goals_conceded']) if row['expected_goals_conceded'] else 0.0
                    cs = float(row['clean_sheets']) if row['clean_sheets'] else 0.0

                    self.gk_match_records.setdefault(name, {})[gw] = {
                        "saves": saves,
                        "gc": gc,
                        "xgc": xgc,
                        "cs": cs
                    }
                    self.team_starting_gk[(team, gw)] = name

    def get_starting_gk(self, team: str, gw: int) -> str:
        return self.team_starting_gk.get((team, gw), None)

    def calculate_gk_form_bonus(self, gk_name: str, current_gw: int) -> Dict[str, Any]:
        """
        Kalecinin son 4 maçlık performansını analiz ederek:
        - Önlenen Gol (Goals Prevented = xGC - GC)
        - Clean Sheet (Gol Yememe) Sıklığı
        - Kurtarış Yüzdesi (Save %)
        kriterlerine göre -25 ile +25 Elo arasında kaleci form bonusu/cezası üretir.
        """
        if not gk_name or gk_name not in self.gk_match_records:
            return {"elo_bonus": 0.0, "xg_suppression": 1.0, "status": "Bilinmiyor"}

        history = self.gk_match_records[gk_name]
        
        # Sadece bu haftadan ÖNCE oynanmış son 4 maçı al (Kesinlikle veri sızıntısı yok!)
        past_gws = sorted([w for w in history.keys() if w < current_gw])
        recent_gws = past_gws[-4:] if len(past_gws) >= 4 else past_gws

        if not recent_gws:
            return {"elo_bonus": 0.0, "xg_suppression": 1.0, "status": "Sezon Başı Nötr"}

        total_saves = sum(history[w]["saves"] for w in recent_gws)
        total_gc = sum(history[w]["gc"] for w in recent_gws)
        total_xgc = sum(history[w]["xgc"] for w in recent_gws)
        total_cs = sum(history[w]["cs"] for w in recent_gws)
        k = len(recent_gws)

        # 1. Maç Başına Kurtarılan Gol (xGC - GC)
        goals_prevented_per_game = (total_xgc - total_gc) / k

        # 2. Gol Yememe (Clean Sheet) Oranı
        cs_rate = total_cs / k

        # 3. Kurtarış Yüzdesi
        shots_on_target = total_saves + total_gc
        save_pct = (total_saves / shots_on_target) if shots_on_target > 0 else 0.70

        # Form Puanı Formülasyonu
        # Pozitif GP, yüksek CS ve %75+ kurtarış yüzdesi kaleciyi "Duvar" yapar
        raw_bonus = (goals_prevented_per_game * 18.0) + (cs_rate * 14.0) + ((save_pct - 0.70) * 25.0)
        elo_bonus = max(-25.0, min(25.0, raw_bonus))

        # Rakip beklenen golünü (xG / Lambda) doğrudan bastırma çarpanı
        # Kaleci çok formdaysa rakibin beklenen golü %5 ile %15 oranında baskılanır
        xg_suppression = math.exp(-elo_bonus * 0.0025)

        status = "Normal"
        if elo_bonus >= 12.0:
            status = "🔥 DUVAR / ZOR GOL YİYOR"
        elif elo_bonus <= -10.0:
            status = "⚠️ FORM DÜŞÜK / KOLAY GOL YİYOR"

        return {
            "elo_bonus": round(elo_bonus, 1),
            "xg_suppression": round(xg_suppression, 3),
            "goals_prevented_rate": round(goals_prevented_per_game, 2),
            "cs_rate": round(cs_rate, 2),
            "save_pct": round(save_pct * 100, 1),
            "status": status,
            "gk_name": gk_name
        }
