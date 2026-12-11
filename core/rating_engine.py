"""
Rating ve Etki Motoru (Rating Engine)
Oyuncu ve Takım Metriklerini, Motivasyon ve Taktiksel Çarpanlarla Birleştirir.
"""

from typing import Dict, Tuple
from core.models import Lineup, MatchContext, TacticalStyle


class RatingEngine:
    """
    Takımların ve sahadaki ilk 11'lerin gücünü hesaplayıp
    karşılıklı beklenen gol (xG / Lambda) potansiyeline dönüştürür.
    """

    # Taktiksel etkileşim matrisi: [Hücum/Stil][Rakip Savunma Stili]
    # Pozitif değer stil avantajını, negatif dezavantajı gösterir
    TACTICAL_MATRIX = {
        TacticalStyle.COUNTER_ATTACK: {
            TacticalStyle.HIGH_PRESS: +25.0,     # Kontra atak yüksek prese karşı alan bulur (+25 Elo avantajı)
            TacticalStyle.POSSESSION: +15.0,
            TacticalStyle.LOW_BLOCK: -20.0,      # Kapanan takıma karşı kontra işlemiyor
            TacticalStyle.BALANCED: 0.0,
        },
        TacticalStyle.HIGH_PRESS: {
            TacticalStyle.POSSESSION: +20.0,     # Topa sahip olmak isteyen takımı boğar
            TacticalStyle.LOW_BLOCK: +10.0,
            TacticalStyle.COUNTER_ATTACK: -25.0, # Arkasında büyük açıklar bırakır
            TacticalStyle.BALANCED: +5.0,
        },
        TacticalStyle.POSSESSION: {
            TacticalStyle.LOW_BLOCK: +15.0,      # Set hücumu ile kilidi açabilir
            TacticalStyle.HIGH_PRESS: -20.0,
            TacticalStyle.COUNTER_ATTACK: -15.0,
            TacticalStyle.BALANCED: +5.0,
        },
        TacticalStyle.LOW_BLOCK: {
            TacticalStyle.COUNTER_ATTACK: +20.0,
            TacticalStyle.POSSESSION: -15.0,
            TacticalStyle.HIGH_PRESS: -10.0,
            TacticalStyle.BALANCED: 0.0,
        },
        TacticalStyle.BALANCED: {
            style: 0.0 for style in TacticalStyle
        }
    }

    @classmethod
    def calculate_effective_ratings(
        cls, 
        home_lineup: Lineup, 
        away_lineup: Lineup, 
        context: MatchContext
    ) -> Dict[str, any]:
        """
        Ev sahibi ve Deplasman için tüm metrikleri harmanlayarak
        nihai maç içi hücum ve savunma güçlerini hesaplar.
        """
        home_team = home_lineup.team
        away_team = away_lineup.team

        # 1. İlk 11 Elo Dağılımları
        h_breakdown = home_lineup.get_lineup_elo_breakdown()
        a_breakdown = away_lineup.get_lineup_elo_breakdown()

        # 2. Takım ve Kadro Harmanı (Kadro %65, Kulüp Kurumsal Gücü %35)
        h_base = (h_breakdown["composite"] * 0.65) + (home_team.base_team_elo * 0.35)
        a_base = (a_breakdown["composite"] * 0.65) + (away_team.base_team_elo * 0.35)

        # 3. Form Etkisi (Son maçların sonuç ivmesi, -30 ile +30 Elo arası)
        h_form_bonus = home_team.get_team_form_rating() * 25.0
        a_form_bonus = away_team.get_team_form_rating() * 25.0

        # 4. Dinlenme / Yorgunluk Etkisi (Fiziksel zindelik)
        # 3 günden az dinlenme ciddi dezavantaj (-20 Elo), 7+ gün tam zindelik
        h_rest_adj = -20.0 if home_team.rest_days < 4 else (5.0 if home_team.rest_days >= 6 else 0.0)
        a_rest_adj = -20.0 if away_team.rest_days < 4 else (5.0 if away_team.rest_days >= 6 else 0.0)

        # 5. Ev Sahibi Saha Avantajı
        home_adv = 0.0 if context.is_neutral_ground else context.home_advantage_base_elo

        # 6. Taktiksel Stil Etkileşimi
        h_tac_bonus = cls.TACTICAL_MATRIX.get(home_team.tactical_style, {}).get(away_team.tactical_style, 0.0)
        a_tac_bonus = cls.TACTICAL_MATRIX.get(away_team.tactical_style, {}).get(home_team.tactical_style, 0.0)

        # 7. Hedef Maçtaki Kazanç & Motivasyon Çarpanı (Stakes / Urgency)
        h_urgency = home_team.stakes.calculate_urgency_factor()
        a_urgency = away_team.stakes.calculate_urgency_factor()

        # Nihai Genel Güç Skoru (Overall Match Power)
        h_final = (h_base + h_form_bonus + h_rest_adj + home_adv + h_tac_bonus) * h_urgency
        a_final = (a_base + a_form_bonus + a_rest_adj + a_tac_bonus) * a_urgency

        # 8. Sektörel Hücum vs Savunma Eşleşmesi
        # Ev Sahibinin Hücumu vs Deplasmanın Savunması
        # (Forvet + Orta Saha Elo) vs (Kaleci + Defans Elo)
        h_attack_power = ((h_breakdown["attack"] * 0.55 + h_breakdown["midfield"] * 0.45) + (home_adv * 0.5)) * h_urgency
        a_defense_power = ((a_breakdown["defense"] * 0.65 + a_breakdown["gk"] * 0.35)) * a_urgency

        # Deplasmanın Hücumu vs Ev Sahibinin Savunması
        a_attack_power = ((a_breakdown["attack"] * 0.55 + a_breakdown["midfield"] * 0.45)) * a_urgency
        h_defense_power = ((h_breakdown["defense"] * 0.65 + h_breakdown["gk"] * 0.35) + (home_adv * 0.5)) * h_urgency

        return {
            "home": {
                "base_elo": h_base,
                "form_bonus": h_form_bonus,
                "rest_adjustment": h_rest_adj,
                "home_advantage": home_adv,
                "tactical_bonus": h_tac_bonus,
                "urgency_factor": h_urgency,
                "final_rating": h_final,
                "attack_power": h_attack_power,
                "defense_power": h_defense_power,
            },
            "away": {
                "base_elo": a_base,
                "form_bonus": a_form_bonus,
                "rest_adjustment": a_rest_adj,
                "home_advantage": 0.0,
                "tactical_bonus": a_tac_bonus,
                "urgency_factor": a_urgency,
                "final_rating": a_final,
                "attack_power": a_attack_power,
                "defense_power": a_defense_power,
            },
            "rating_differential": h_final - a_final
        }
