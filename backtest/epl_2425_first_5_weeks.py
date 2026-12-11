"""
2024-2025 İngiltere Premier Lig İlk 5 Hafta (50 Maç) Test ve Tahmin Motoru
Yeni Özellikler:
 1. 'Rakip Seviyesine Bağlı Motivasyon'
 2. 'Beraberliği Koruma / 0-0'ı Savunma' Taktik Modülü (Park the Bus)
 3. 'Rasyonel Beraberlik (X) Seçim Motoru'
"""

import os
import sys
import csv
import math
from datetime import datetime
from typing import Dict, List, Tuple, Any

# 2024-2025 Sezon Başı (Ağustos 2024) Referans Elo Güçleri
INITIAL_EPL_2425_ELOS = {
    "Man City": 2070.0,
    "Arsenal": 1960.0,
    "Liverpool": 1900.0,
    "Aston Villa": 1830.0,
    "Chelsea": 1820.0,
    "Newcastle": 1810.0,
    "Spurs": 1800.0,
    "Man Utd": 1780.0,
    "Crystal Palace": 1760.0,
    "Brighton": 1740.0,
    "West Ham": 1720.0,
    "Bournemouth": 1710.0,
    "Fulham": 1700.0,
    "Everton": 1700.0,
    "Brentford": 1690.0,
    "Wolves": 1680.0,
    "Nott'm Forest": 1660.0,
    "Leicester": 1630.0,      # Championship Şampiyonu
    "Southampton": 1600.0,    # Play-off
    "Ipswich": 1590.0,        # 2. olarak yükseldi
}


def dixon_coles_tau(x: int, y: int, lambda_h: float, lambda_a: float, rho: float = -0.06) -> float:
    """Dixon-Coles düşük skor (0-0, 1-1, 1-0, 0-1) düzeltmesi"""
    if x == 0 and y == 0:
        return max(0.0, 1.0 - (lambda_h * lambda_a * rho))
    elif x == 0 and y == 1:
        return max(0.0, 1.0 + (lambda_h * rho))
    elif x == 1 and y == 0:
        return max(0.0, 1.0 + (lambda_a * rho))
    elif x == 1 and y == 1:
        return max(0.0, 1.0 - rho)
    return 1.0


def poisson_pmf(k: int, lamb: float) -> float:
    if lamb <= 0:
        return 1.0 if k == 0 else 0.0
    return (lamb ** k) * math.exp(-lamb) / math.factorial(k)


def calculate_match_probabilities(lambda_h: float, lambda_a: float, max_goals: int = 7) -> Tuple[float, float, float]:
    p_h, p_d, p_a = 0.0, 0.0, 0.0
    for h in range(max_goals + 1):
        for a in range(max_goals + 1):
            prob = poisson_pmf(h, lambda_h) * poisson_pmf(a, lambda_a) * dixon_coles_tau(h, a, lambda_h, lambda_a)
            if h > a:
                p_h += prob
            elif h == a:
                p_d += prob
            else:
                p_a += prob
    total = p_h + p_d + p_a
    return p_h / total, p_d / total, p_a / total


class TeamState2425:
    def __init__(self, name: str, initial_elo: float):
        self.name = name
        self.elo = initial_elo
        self.points = 0
        self.played = 0
        self.wins = 0
        self.draws = 0
        self.losses = 0
        self.gf = 0
        self.ga = 0
        self.recent_form: List[str] = []
        self.last_match_date: datetime = None

    @property
    def gd(self) -> int:
        return self.gf - self.ga

    def get_form_bonus(self) -> float:
        if not self.recent_form:
            return 0.0
        val_map = {'W': 1.0, 'D': 0.0, 'L': -1.0}
        vals = [val_map.get(r, 0.0) for r in self.recent_form[-5:]]
        weights = [1.0, 1.2, 1.5, 1.8, 2.2][-len(vals):]
        return (sum(v * w for v, w in zip(vals, weights)) / sum(weights)) * 25.0

    def get_rest_adjustment(self, match_date: datetime) -> float:
        if self.last_match_date is None:
            return 0.0
        days = (match_date - self.last_match_date).days
        if days < 4:
            return -20.0
        elif days >= 6:
            return 5.0
        return 0.0


def calculate_opponent_relative_motivation(
    team_name: str, 
    opp_name: str, 
    standings: List[Tuple[str, TeamState2425]], 
    teams_dict: Dict[str, TeamState2425],
    gw: int
) -> float:
    team_rank = 10
    opp_rank = 10
    for r, (n, _) in enumerate(standings, 1):
        if n == team_name:
            team_rank = r
        if n == opp_name:
            opp_rank = r

    t_elo = teams_dict[team_name].elo
    o_elo = teams_dict[opp_name].elo
    o_form = teams_dict[opp_name].get_form_bonus()

    # Düşme potası veya ligin alt kısmı
    if team_rank >= 15 or t_elo < 1680:
        if opp_rank <= 5 or (o_elo - t_elo) > 150:
            if o_form > 10.0:
                return -10.0
            return 0.0
        elif opp_rank >= 15 or o_elo < 1680:
            return +35.0 # Doğrudan 6 puanlık maç
        else:
            return +15.0

    # Şampiyonluk kovalayan / Zirve takımı
    elif team_rank <= 4 or t_elo > 1900:
        if opp_rank <= 5:
            return +35.0 # Zirve maçı tam odak
        elif opp_rank >= 15:
            return +10.0
        else:
            return +15.0

    return 0.0


def apply_draw_protection_tactics(
    h_elo: float, 
    a_elo: float, 
    base_h_goals: float = 1.75, 
    base_a_goals: float = 1.40
) -> Tuple[float, float, bool]:
    """
    KULLANICININ BELİRTTİĞİ '0-0'I KORUMA / BERABERLİK HEDEFİ' MOTORU:
    'Maç 0-0 başlıyor nasıl olsa. Elo farkı yüksek olan takımlara karşı
     zayıf takım kazanmak için değil, beraberliği korumak için oynar.'
     
    Bu strateji gerçekleştiğinde:
    1. Zayıf takım hücum riskini minimize eder (Kendi xG'si ciddi oranda kısılır).
    2. Kendi ceza sahasına 10 kişi kapanarak (Low block / Otobüs çekme)
       büyük takımın alan bulmasını engeller (Büyük takımın xG'si baskılanır).
    3. Sonuç: Toplam maç gol beklentisi düşer, 0-0 ve 1-1 beraberlik ihtimali tavan yapar.
    """
    elo_diff = h_elo - a_elo
    is_draw_parked = False

    lam_h = base_h_goals * math.exp(elo_diff * 0.0018)
    lam_a = base_a_goals * math.exp(-elo_diff * 0.0018)

    # Senaryo 1: Deplasman takımı zayıf ve favori ev sahibine karşı beraberliği korumaya oynuyor
    if elo_diff > 100.0:
        is_draw_parked = True
        lam_a *= 0.65  # Deplasman hücumu neredeyse tamamen feda ediyor (kontra hariç)
        lam_h *= 0.80  # Ev sahibi 10 kişilik duvarı aşmakta zorlanıyor
    
    # Senaryo 2: Ev sahibi zayıf ama deplasman devi karşısında sahasında 0-0'ı savunuyor
    elif elo_diff < -100.0:
        is_draw_parked = True
        lam_h *= 0.65
        lam_a *= 0.80

    return lam_h, lam_a, is_draw_parked


def pick_match_outcome(ph: float, pd: float, pa: float, is_draw_parked: bool) -> str:
    """
    RASYONEL SEÇİM MOTORU (BERABERLİK BİR SEÇENEKTİR):
    Klasik argmax yerine:
    - İki takım birbirine yakınsa (|ph - pa| <= 0.12) ve Beraberlik ihtimali %24+ ise,
      veya maçta 'Beraberliği Koruma' taktiği devredeyken pd %22+ ise 'X' (Beraberlik) seçilir.
    """
    diff = abs(ph - pa)

    # 1. Beraberliği koruma taktiğinde beraberlik eşiği
    if is_draw_parked and pd >= 0.22 and diff <= 0.25:
        # Eğer favori çok ezici değilse (örn. ph < 0.65), beraberlik sürprizi seçilebilir
        if max(ph, pa) < 0.65:
            return 'X'

    # 2. Dengeli maçlarda beraberlik seçimi
    if diff <= 0.10 and pd >= 0.24:
        return 'X'

    # 3. Klasik baskın tercih
    if ph >= pa and ph >= pd:
        return '1'
    elif pa >= ph and pa >= pd:
        return '2'
    else:
        return 'X'


def update_elo(h_state: TeamState2425, a_state: TeamState2425, h_score: int, a_score: int, home_adv: float = 55.0):
    dr = (h_state.elo + home_adv) - a_state.elo
    we = 1.0 / (1.0 + (10.0 ** (-dr / 400.0)))
    w = 1.0 if h_score > a_score else (0.5 if h_score == a_score else 0.0)
    goal_diff = abs(h_score - a_score)
    g = 1.0 if goal_diff <= 1 else (1.5 if goal_diff == 2 else (11.0 + goal_diff) / 8.0)
    delta = 20.0 * g * (w - we)
    h_state.elo += delta
    a_state.elo -= delta


def run_epl_2425_first_5_weeks_with_draw_engine():
    fixtures_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/fpl_fixtures_2425.csv"
    teams_path = "/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor/data/fpl_teams_2425.csv"

    team_map = {}
    with open(teams_path, mode='r', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            team_map[int(r['id'])] = r['name']

    fixtures = []
    with open(fixtures_path, mode='r', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if r['event'] and int(r['event']) <= 5 and r['finished'] == 'True':
                fixtures.append({
                    "id": int(r['id']),
                    "gw": int(r['event']),
                    "date": datetime.strptime(r['kickoff_time'], "%Y-%m-%dT%H:%M:%SZ"),
                    "home": team_map[int(r['team_h'])],
                    "away": team_map[int(r['team_a'])],
                    "h_score": int(r['team_h_score']),
                    "a_score": int(r['team_a_score']),
                })

    fixtures.sort(key=lambda x: (x['date'], x['id']))
    teams = {name: TeamState2425(name, INITIAL_EPL_2425_ELOS.get(name, 1700.0)) for name in team_map.values()}

    home_adv = 55.0
    total_matches = len(fixtures)
    correct_picks = 0
    draw_picks_count = 0
    draw_hits_count = 0
    gw_correct = {gw: 0 for gw in range(1, 6)}
    gw_total = {gw: 0 for gw in range(1, 6)}

    print("=" * 90)
    print(" 🚀 2024-2025 PREMIER LİG İLK 5 HAFTA (50 MAÇ) TAHMİN RAPORU 🚀")
    print(" Yeni Dinamik: '0-0'ı Koruma Taktik Modülü' & 'Rasyonel Beraberlik (X) Seçim Motoru'")
    print("=" * 90)

    current_gw = 0

    for fx in fixtures:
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

        e_h = teams[h_name].elo + home_adv + f_h + r_h + mot_h
        e_a = teams[a_name].elo + f_a + r_a + mot_a

        # '0-0'ı Koruma / Park the bus taktiği ve xG ayarlaması
        lam_h, lam_a, is_draw_parked = apply_draw_protection_tactics(e_h, e_a)

        ph, pd, pa = calculate_match_probabilities(lam_h, lam_a)

        # Rasyonel Seçim
        pick = pick_match_outcome(ph, pd, pa, is_draw_parked)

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

        # Durum güncelle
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
    print(" 🎯 GENEL PERFORMANS VE BERABERLİK ANALİZİ")
    print("=" * 90)
    acc = (correct_picks / total_matches) * 100
    print(f" • Toplam Maç Sayısı   : {total_matches}")
    print(f" • DOĞRU BİLİNEN MAÇ   : {correct_picks} / {total_matches} (%{acc:.1f})")
    print(f" • Modelin 'X' (Beraberlik) Tahmin Sayısı : {draw_picks_count} maç (İsabet: {draw_hits_count})")
    print("-" * 90)
    print("📅 Hafta Hafta Dağılım:")
    for gw in range(1, 6):
        c = gw_correct[gw]
        t = gw_total[gw]
        print(f"   - Hafta {gw}: {c}/{t} Doğru (%{(c/t)*100:.1f})")
    print("=" * 90)


if __name__ == "__main__":
    run_epl_2425_first_5_weeks_with_draw_engine()
