"""
İlk 11 Tabanlı Kadro Gücü ve Eşleşme Motoru (Starting XI Engine)
Kullanıcının Belirttiği Prensip:
 'İlk 11'deki oyuncular yaklaşık 60-90 dakika sahada kalıyor,
  maçın büyük bir bölümünü onlar belirliyor.'
"""

import csv
from typing import Dict, List, Tuple, Any

# Mevki kodları
POS_MAP = {
    "GK": "GK",
    "DEF": "DEF",
    "MID": "MID",
    "FWD": "FWD"
}


class StartingXIEngine:
    def __init__(self, players_raw_path: str, merged_gw_path: str):
        self.players_raw_path = players_raw_path
        self.merged_gw_path = merged_gw_path
        self.player_base_ratings: Dict[int, float] = {}
        self.player_meta: Dict[int, Dict[str, Any]] = {}
        self.gw_starting_xis: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
        self.load_data()

    def load_data(self):
        # 1. Oyuncu temel kalitesini ve mevkisini yükle
        with open(self.players_raw_path, mode='r', encoding='utf-8') as f:
            for p in csv.DictReader(f):
                pid = int(p['id'])
                cost = float(p['now_cost']) / 10.0 # 4.0m - 15.0m
                
                # Fiyat ve oyuncu önem derecesinden temel bireysel yetenek sapması (-60 ile +80 Elo)
                # Ortalama bir ilk 11 oyuncusu ~6.0m kabul edilir.
                # 14.0m (Haaland/Salah) -> +80 Elo, 4.5m yedek -> -40 Elo
                quality_delta = (cost - 6.0) * 12.0
                quality_delta = max(-60.0, min(85.0, quality_delta))

                self.player_meta[pid] = {
                    "name": f"{p['first_name']} {p['second_name']}",
                    "web_name": p['web_name'],
                    "team_id": int(p['team']),
                    "pos_code": int(p['element_type']), # 1: GK, 2: DEF, 3: MID, 4: FWD
                    "cost": cost,
                    "quality_delta": quality_delta
                }

        # 2. Her maçın ve haftanın kesin ilk 11'lerini yükle
        with open(self.merged_gw_path, mode='r', encoding='utf-8') as f:
            for row in csv.DictReader(f):
                starts = int(row['starts']) if row['starts'] else 0
                if starts == 1:
                    team = row['team']
                    round_no = int(row['round'])
                    element = int(row['element'])
                    pos = row['position']
                    mins = int(row['minutes']) if row['minutes'] else 90

                    meta = self.player_meta.get(element, {})
                    q_delta = meta.get("quality_delta", 0.0)

                    player_entry = {
                        "element": element,
                        "name": row['name'],
                        "pos": pos,
                        "minutes": mins,
                        "quality_delta": q_delta
                    }
                    key = (team, round_no)
                    self.gw_starting_xis.setdefault(key, []).append(player_entry)

    def calculate_lineup_strength(
        self, 
        team_name: str, 
        round_no: int, 
        base_team_elo: float
    ) -> Dict[str, float]:
        """
        Sahadaki 11'in mevkisel ve genel efektif gücünü hesaplar.
        """
        starters = self.gw_starting_xis.get((team_name, round_no), [])

        # Eğer ilk 11 verisi eksikse varsayılan temel takım Elo'su döner
        if not starters or len(starters) < 10:
            return {
                "composite": base_team_elo,
                "defense": base_team_elo,
                "attack": base_team_elo,
                "midfield": base_team_elo,
                "gk": base_team_elo
            }

        gk_list = [p for p in starters if p['pos'] == 'GK']
        def_list = [p for p in starters if p['pos'] == 'DEF']
        mid_list = [p for p in starters if p['pos'] == 'MID']
        fwd_list = [p for p in starters if p['pos'] == 'FWD']

        # Her oyuncunun maça çıktığı Elo'su: Takım Bazı + Bireysel Kalite Farkı
        def avg_group_elo(group: List[Dict[str, Any]]) -> float:
            if not group:
                return base_team_elo
            return sum((base_team_elo + p['quality_delta']) for p in group) / len(group)

        gk_elo = avg_group_elo(gk_list)
        def_elo = avg_group_elo(def_list)
        mid_elo = avg_group_elo(mid_list)
        fwd_elo = avg_group_elo(fwd_list)

        # Kullanıcının belirttiği gibi ilk 11 maçın %70-80'ini oynar:
        # Savunma Hattı Gücü (Kaleci + Defans)
        lineup_def = (gk_elo * 0.35) + (def_elo * 0.65)
        # Hücum Hattı Gücü (Forvet + Orta Saha)
        lineup_att = (fwd_elo * 0.55) + (mid_elo * 0.45)
        # Bileşik İlk 11 Gücü
        lineup_composite = (gk_elo * 0.12) + (def_elo * 0.28) + (mid_elo * 0.35) + (fwd_elo * 0.25)

        # İlk 11 (%75) ile Kulüp Kurumsal Derinliği (%25) harmanı
        final_team_power = (lineup_composite * 0.75) + (base_team_elo * 0.25)

        return {
            "composite": final_team_power,
            "defense": lineup_def,
            "attack": lineup_att,
            "midfield": mid_elo,
            "gk": gk_elo
        }
