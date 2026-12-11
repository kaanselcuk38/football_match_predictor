"""
Veri Modelleri (Data Classes)
Futbol Maç Tahmin Sistemi için Temel Veri Yapıları
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Optional


class Position(str, Enum):
    GK = "GK"      # Kaleci
    DEF = "DEF"    # Defans
    MID = "MID"    # Orta Saha
    FWD = "FWD"    # Forvet


class TeamObjective(str, Enum):
    TITLE_RACE = "TITLE_RACE"                # Şampiyonluk yarışı (Çok Yüksek)
    CHAMPIONS_LEAGUE = "CHAMPIONS_LEAGUE"    # Şampiyonlar Ligi potası (Yüksek)
    EUROPA_CONFERENCE = "EUROPA_CONFERENCE"  # Diğer Avrupa kupaları (Orta-Yüksek)
    MID_TABLE_SAFE = "MID_TABLE_SAFE"        # Hedefsiz / Rahat orta sıra (Düşük)
    RELEGATION_BATTLE = "RELEGATION_BATTLE"  # Küme düşme savaşı (Ekstrem Yüksek)
    CUP_FINAL_FOCUS = "CUP_FINAL_FOCUS"      # Ligi boşlayıp kupa finaline odaklanmış (Düşük Lig Motivasyonu)


class TacticalStyle(str, Enum):
    POSSESSION = "POSSESSION"      # Topa sahip olma / Set hücumu
    COUNTER_ATTACK = "COUNTER"     # Hızlı geçiş / Kontra atak
    HIGH_PRESS = "HIGH_PRESS"      # Ön alan baskısı
    LOW_BLOCK = "LOW_BLOCK"        # Derin savunma / Katı defans
    BALANCED = "BALANCED"          # Dengeli oyun


@dataclass
class PlayerMotivation:
    """Oyuncunun maça özel bireysel motivasyon faktörleri (0.0 - 1.0 aralığında ağırlık)"""
    golden_boot_race: float = 0.0      # Gol / Asist krallığı yarışında olma
    contract_showcase: float = 0.0     # Sözleşme son 6 ayı / transfer vitrini
    national_team_spot: float = 0.0    # Yaklaşan milli takım turnuvası öncesi kendini kanıtlama
    derby_passion: float = 0.0         # Altyapıdan yetişme / kulüple duygusal bağ
    point_to_prove: float = 0.0        # Sakatlıktan dönüş veya eski takımına karşı oynama
    
    def calculate_score(self) -> float:
        """Bireysel motivasyon çarpanını hesaplar (1.0 nötr, 1.05 - 1.15 ekstra motivasyon)."""
        raw_boost = (
            self.golden_boot_race * 0.08 +
            self.contract_showcase * 0.05 +
            self.national_team_spot * 0.04 +
            self.derby_passion * 0.06 +
            self.point_to_prove * 0.04
        )
        return 1.0 + min(0.20, raw_boost)


@dataclass
class Player:
    id: str
    name: str
    position: Position
    base_elo: float = 1500.0             # Oyuncunun temel yetenek Elo'su (1300-1900 arası)
    form_scores: List[float] = field(default_factory=list)  # Son 5 maçtaki performans puanları (1-10)
    minutes_played_last_30d: int = 270   # Son 30 gündeki yıpranma dakikası
    motivation: PlayerMotivation = field(default_factory=PlayerMotivation)

    def get_effective_form(self) -> float:
        """
        Son maçların üssel ağırlıklı (EMA) form katsayısını hesaplar.
        7.0 standart nötr puandır. 7.0 üstü pozitif, altı negatif etki yapar.
        """
        if not self.form_scores:
            return 7.0
        
        # Son maçlara daha çok ağırlık veren katsayılar
        weights = [0.10, 0.15, 0.20, 0.25, 0.30][-len(self.form_scores):]
        norm_weights = [w / sum(weights) for w in weights]
        
        weighted_avg = sum(score * w for score, w in zip(self.form_scores, norm_weights))
        return weighted_avg

    def get_match_ready_elo(self) -> float:
        """
        Oyuncunun maça çıkacağı anki efektif Elo puanı:
        Temel Elo + Form Düzeltmesi * Motivasyon Çarpanı
        """
        form = self.get_effective_form()
        # Form sapması: (form - 7.0) * 20 puan Elo etkisi (örn: 8.5 form -> +30 Elo, 5.5 form -> -30 Elo)
        form_delta = (form - 7.0) * 20.0
        
        # Yorgunluk cezası (Son 30 günde 360 dakikadan fazla oynayanlarda hafif yıpranma)
        fatigue_penalty = max(0.0, (self.minutes_played_last_30d - 360) * 0.05)
        
        adjusted_elo = (self.base_elo + form_delta - fatigue_penalty)
        # Bireysel motivasyon çarpanı
        return adjusted_elo * self.motivation.calculate_score()


@dataclass
class TeamStakes:
    """Takımın hedef maçtaki puan ihtiyacı ve motivasyon bağlamı"""
    objective: TeamObjective = TeamObjective.MID_TABLE_SAFE
    is_derby: bool = False
    season_week: int = 25              # Sezonun kaçıncı haftası (son haftalarda baskı katlanır)
    total_weeks: int = 38
    points_to_target: int = 3          # Hedefe (şampiyonluk, ligde kalma) uzaklık
    
    def calculate_urgency_factor(self) -> float:
        """
        Takımın maça ne kadar 'ölüm-kalım' gözüyle baktığını hesaplar.
        Nötr değer 1.0'dır. En yüksek motivasyon 1.25'e kadar çıkabilir.
        Dead-rubber (hedefsiz) takımlar 0.88'e kadar gerileyebilir.
        """
        season_progress = self.season_week / self.total_weeks  # 0.0 -> 1.0
        late_season_boost = 1.0 + (season_progress ** 2) * 0.5  # Sezon sonuna doğru katsayı artar
        
        base_urgency = 1.0
        if self.objective == TeamObjective.RELEGATION_BATTLE:
            # Küme düşme savaşı sezon sonlarında inanılmaz bir direnç getirir
            base_urgency = 1.0 + (0.15 * late_season_boost)
        elif self.objective == TeamObjective.TITLE_RACE:
            base_urgency = 1.0 + (0.12 * late_season_boost)
        elif self.objective == TeamObjective.CHAMPIONS_LEAGUE:
            base_urgency = 1.0 + (0.08 * late_season_boost)
        elif self.objective == TeamObjective.MID_TABLE_SAFE:
            # Sezon sonu rahat orta sıra takımı motivasyon kaybeder
            base_urgency = 1.0 - (0.12 * late_season_boost)
        elif self.objective == TeamObjective.CUP_FINAL_FOCUS:
            base_urgency = 0.85  # Lig maçında rotasyon ve rölanti
            
        if self.is_derby:
            # Derbilerde hedefsiz dahi olsa motivasyon tavana vurur
            base_urgency = max(base_urgency, 1.15)
            
        return base_urgency


@dataclass
class Team:
    id: str
    name: str
    base_team_elo: float = 1600.0        # Kulüp kurumsal gücü / derinliği Elo'su
    recent_results: List[str] = field(default_factory=list) # Son 5 maç: ['W', 'D', 'W', 'W', 'L']
    tactical_style: TacticalStyle = TacticalStyle.BALANCED
    rest_days: int = 7                   # Son maçtan sonra dinlendiği gün
    stakes: TeamStakes = field(default_factory=TeamStakes)

    def get_team_form_rating(self) -> float:
        """Son maçların sonuçlarına göre takım form puanı (-1.0 ile +1.0 arası)"""
        if not self.recent_results:
            return 0.0
        result_map = {'W': 1.0, 'D': 0.0, 'L': -1.0}
        vals = [result_map.get(r, 0.0) for r in self.recent_results]
        weights = [1.0, 1.2, 1.5, 1.8, 2.2][-len(vals):]
        return sum(v * w for v, w in zip(vals, weights)) / sum(weights)


@dataclass
class Lineup:
    """Maça çıkan 11 oyuncu"""
    team: Team
    goalkeeper: Player
    defenders: List[Player]
    midfielders: List[Player]
    forwards: List[Player]

    def validate(self) -> bool:
        total = 1 + len(self.defenders) + len(self.midfielders) + len(self.forwards)
        return total == 11 and self.goalkeeper.position == Position.GK

    def get_lineup_elo_breakdown(self) -> Dict[str, float]:
        """Pozisyon bazında ortalama efektif Elo'ları hesaplar."""
        gk_elo = self.goalkeeper.get_match_ready_elo()
        def_elo = sum(p.get_match_ready_elo() for p in self.defenders) / max(1, len(self.defenders))
        mid_elo = sum(p.get_match_ready_elo() for p in self.midfielders) / max(1, len(self.midfielders))
        fwd_elo = sum(p.get_match_ready_elo() for p in self.forwards) / max(1, len(self.forwards))
        
        # Futbolda pozisyon ağırlık dağılımı:
        # Savunma sağlamlığı (GK: 12%, DEF: 28%) = 40%
        # Orta saha hakimiyeti = 35%
        # Forvet bitiriciliği = 25%
        weighted_lineup_elo = (gk_elo * 0.12) + (def_elo * 0.28) + (mid_elo * 0.35) + (fwd_elo * 0.25)
        
        return {
            "gk": gk_elo,
            "defense": def_elo,
            "midfield": mid_elo,
            "attack": fwd_elo,
            "composite": weighted_lineup_elo
        }


@dataclass
class MatchContext:
    """Maçın oynandığı bağlam ve koşullar"""
    is_neutral_ground: bool = False
    home_advantage_base_elo: float = 65.0 # Standart ev sahibi saha avantajı (Elo cinsinden ~ +65)
    referee_strictness: float = 1.0       # 1.0 standart; >1.0 daha çok kart ve penaltı
