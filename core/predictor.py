"""
Olasılık ve Tahmin Motoru (Predictor Engine)
Poisson ve Dixon-Coles Dağılımı ile Maç Sonucu, Skor ve Gol İhtimallerini Hesaplar.
"""

import math
from typing import Dict, List, Tuple
from core.models import Lineup, MatchContext
from core.rating_engine import RatingEngine


def poisson_pmf(k: int, lamb: float) -> float:
    """Tekil bir skor için Poisson olasılık kütle fonksiyonu (P(X = k))."""
    if lamb <= 0:
        return 1.0 if k == 0 else 0.0
    return (lamb ** k) * math.exp(-lamb) / math.factorial(k)


def dixon_coles_tau(x: int, y: int, lambda_h: float, lambda_a: float, rho: float = -0.05) -> float:
    """
    Dixon-Coles düşük skor düzeltme çarpanı (tau).
    Futbolda 0-0, 1-0, 0-1, 1-1 gibi düşük skorların klasik bağımsız
    Poisson'a göre birbirine bağımlı olma korelasyonunu modeller.
    """
    if x == 0 and y == 0:
        return max(0.0, 1.0 - (lambda_h * lambda_a * rho))
    elif x == 0 and y == 1:
        return max(0.0, 1.0 + (lambda_h * rho))
    elif x == 1 and y == 0:
        return max(0.0, 1.0 + (lambda_a * rho))
    elif x == 1 and y == 1:
        return max(0.0, 1.0 - rho)
    else:
        return 1.0


class MatchPredictor:
    """
    Ev ve Deplasman güçlerinden beklenen gol (xG) hesaplar
    ve tam skor olasılık matrisini üretir.
    """
    # Ortalama bir lig maçında takım başına düşen standart gol beklentisi (baseline lambda)
    LEAGUE_BASE_HOME_GOALS = 1.48
    LEAGUE_BASE_AWAY_GOALS = 1.18

    @classmethod
    def calculate_expected_goals(cls, ratings_breakdown: Dict[str, any]) -> Tuple[float, float]:
        """
        Hücum ve Savunma güçleri arasındaki farktan yola çıkarak
        Ev sahibi (lambda_h) ve Deplasman (lambda_a) gol beklentilerini hesaplar.
        """
        home = ratings_breakdown["home"]
        away = ratings_breakdown["away"]

        # Ev sahibinin hücum gücü ile deplasmanın savunma gücü farkı
        # Yaklaşık her 100 Elo farkı beklenen golü ~1.28 katına çıkarır (log-lineer)
        h_net_advantage = (home["attack_power"] - away["defense_power"])
        a_net_advantage = (away["attack_power"] - home["defense_power"])

        # Hassasiyet katsayısı: 0.002 (yaklaşık 100 puanlık net üstünlük = +20-25% xG)
        lambda_h = cls.LEAGUE_BASE_HOME_GOALS * math.exp(h_net_advantage * 0.0018)
        lambda_a = cls.LEAGUE_BASE_AWAY_GOALS * math.exp(a_net_advantage * 0.0018)

        # Gerçekçi futbol sınırları (0.20 ile 4.50 arası xG)
        lambda_h = max(0.20, min(4.50, lambda_h))
        lambda_a = max(0.20, min(4.50, lambda_a))

        return round(lambda_h, 3), round(lambda_a, 3)

    @classmethod
    def predict_match(
        cls, 
        home_lineup: Lineup, 
        away_lineup: Lineup, 
        context: Optional[MatchContext] = None,
        max_goals: int = 7
    ) -> Dict[str, any]:
        """
        Maçın tüm olasılık dağılımını üretir.
        """
        if context is None:
            context = MatchContext()

        # 1. Bütün metrikleri birleştiren Rating motorunu çalıştır
        ratings = RatingEngine.calculate_effective_ratings(home_lineup, away_lineup, context)

        # 2. Beklenen Golleri (Lambda) üret
        lambda_h, lambda_a = cls.calculate_expected_goals(ratings)

        # 3. Skor Olasılık Matrisi (Grid) Hesaplama (Dixon-Coles düzeltmesiyle)
        score_matrix = {}
        p_home_win = 0.0
        p_draw = 0.0
        p_away_win = 0.0

        p_over_1_5 = 0.0
        p_over_2_5 = 0.0
        p_over_3_5 = 0.0
        p_btts = 0.0  # Karşılıklı Gol Var (Both Teams to Score)

        all_scores: List[Dict[str, any]] = []

        for h in range(max_goals + 1):
            for a in range(max_goals + 1):
                p_base = poisson_pmf(h, lambda_h) * poisson_pmf(a, lambda_a)
                tau = dixon_coles_tau(h, a, lambda_h, lambda_a)
                prob = p_base * tau

                score_key = f"{h}-{a}"
                score_matrix[score_key] = prob

                # 1X2 Dağılımı
                if h > a:
                    p_home_win += prob
                elif h == a:
                    p_draw += prob
                else:
                    p_away_win += prob

                # Alt / Üst
                total_g = h + a
                if total_g > 1.5:
                    p_over_1_5 += prob
                if total_g > 2.5:
                    p_over_2_5 += prob
                if total_g > 3.5:
                    p_over_3_5 += prob

                # KG Var
                if h > 0 and a > 0:
                    p_btts += prob

                all_scores.append({"score": score_key, "probability": prob})

        # Olasılıkları normalize et (toplamı tam 1.0 yap)
        total_p = p_home_win + p_draw + p_away_win
        p_home_win /= total_p
        p_draw /= total_p
        p_away_win /= total_p

        # Adil Bahis Oranları (Fair Odds = 1 / Probability)
        fair_odds = {
            "1 (Ev Sahibi)": round(1.0 / max(0.001, p_home_win), 2),
            "X (Beraberlik)": round(1.0 / max(0.001, p_draw), 2),
            "2 (Deplasman)": round(1.0 / max(0.001, p_away_win), 2),
        }

        # En olası ilk 5 skor
        top_scores = sorted(all_scores, key=lambda x: x["probability"], reverse=True)[:5]
        for item in top_scores:
            item["probability_pct"] = round(item["probability"] * 100, 2)

        return {
            "ratings": ratings,
            "expected_goals": {
                "home_xg": lambda_h,
                "away_xg": lambda_a,
                "total_xg": round(lambda_h + lambda_a, 2)
            },
            "probabilities": {
                "home_win_pct": round(p_home_win * 100, 2),
                "draw_pct": round(p_draw * 100, 2),
                "away_win_pct": round(p_away_win * 100, 2),
            },
            "fair_odds": fair_odds,
            "goals_markets": {
                "over_1_5_pct": round(p_over_1_5 * 100, 2),
                "under_1_5_pct": round((1.0 - p_over_1_5) * 100, 2),
                "over_2_5_pct": round(p_over_2_5 * 100, 2),
                "under_2_5_pct": round((1.0 - p_over_2_5) * 100, 2),
                "over_3_5_pct": round(p_over_3_5 * 100, 2),
                "under_3_5_pct": round((1.0 - p_over_3_5) * 100, 2),
                "btts_yes_pct": round(p_btts * 100, 2),
                "btts_no_pct": round((1.0 - p_btts) * 100, 2),
            },
            "top_most_likely_scores": top_scores
        }
