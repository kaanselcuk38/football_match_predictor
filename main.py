"""
Futbol Maç Tahmin Sistemi - Prototip Çalıştırıcı (Main Runner)
"""

import sys
from core.predictor import MatchPredictor
from core.models import TeamObjective
from data.sample_scenarios import get_championship_vs_relegation_scenario, get_derby_scenario


def print_banner():
    print("=" * 76)
    print("       ⚽ GELİŞMİŞ FUTBOL MAÇ SONUCU TAHMİN SİSTEMİ ⚽")
    print(" Metrikler: Oyuncu & Takım Elo | Form Eğrisi | Hedef & Motivasyon | Taktik")
    print("=" * 76)


def format_breakdown(res: dict, home_name: str, away_name: str):
    ratings = res["ratings"]
    h_r = ratings["home"]
    a_r = ratings["away"]

    print("\n" + "-" * 76)
    print(f"📊 1. METRİK VE GÜÇ ANALİZİ")
    print("-" * 76)
    print(f"{'Metrik / Faktör':<30} | {home_name[:22]:<22} | {away_name[:22]:<22}")
    print("-" * 76)
    print(f"{'Kadro + Kulüp Temel Elo':<30} | {h_r['base_elo']:<22.1f} | {a_r['base_elo']:<22.1f}")
    print(f"{'Form Etkisi (Son Maçlar)':<30} | {f'{h_r['form_bonus']:+.1f}':<22} | {f'{a_r['form_bonus']:+.1f}':<22}")
    print(f"{'Dinlenme / Fiziksel Durum':<30} | {f'{h_r['rest_adjustment']:+.1f}':<22} | {f'{a_r['rest_adjustment']:+.1f}':<22}")
    print(f"{'Ev Sahibi Avantajı':<30} | {f'{h_r['home_advantage']:+.1f}':<22} | {'-':<22}")
    print(f"{'Taktiksel Eşleşme Bonusu':<30} | {f'{h_r['tactical_bonus']:+.1f}':<22} | {f'{a_r['tactical_bonus']:+.1f}':<22}")
    print(f"{'Hedef & Motivasyon Çarpanı':<30} | {f'x{h_r['urgency_factor']:.3f}':<22} | {f'x{a_r['urgency_factor']:.3f}':<22}")
    print("-" * 76)
    print(f"{'NİHAİ EFEKTİF GÜÇ PUANI':<30} | {h_r['final_rating']:<22.1f} | {a_r['final_rating']:<22.1f}")
    print(f"{'Net Hücum Gücü':<30} | {h_r['attack_power']:<22.1f} | {a_r['attack_power']:<22.1f}")
    print(f"{'Net Savunma Gücü':<30} | {h_r['defense_power']:<22.1f} | {a_r['defense_power']:<22.1f}")
    print("-" * 76)

    xg = res["expected_goals"]
    print(f"\n🎯 2. BEKLENEN GOL (xG / LAMBDA) DEĞERLERİ")
    print(f"  • {home_name} Beklenen Gol (xG): {xg['home_xg']:.2f}")
    print(f"  • {away_name} Beklenen Gol (xG): {xg['away_xg']:.2f}")
    print(f"  • Toplam Beklenen Gol: {xg['total_xg']:.2f}")

    probs = res["probabilities"]
    odds = res["fair_odds"]
    print(f"\n🎲 3. MAÇ SONUCU OLASILIKLARI & ADİL ORANLAR")
    print(f"  [1] {home_name} Kazanır : %{probs['home_win_pct']:<5.1f}  (Adil Oran: {odds['1 (Ev Sahibi)']})")
    print(f"  [X] Beraberlik            : %{probs['draw_pct']:<5.1f}  (Adil Oran: {odds['X (Beraberlik)']})")
    print(f"  [2] {away_name} Kazanır : %{probs['away_win_pct']:<5.1f}  (Adil Oran: {odds['2 (Deplasman)']})")

    goals = res["goals_markets"]
    print(f"\n⚽ 4. GOL VE SKOR BAHİSLERİ")
    print(f"  • 2.5 Üstü : %{goals['over_2_5_pct']}  |  2.5 Altı : %{goals['under_2_5_pct']}")
    print(f"  • Karşılıklı Gol Var (KG): %{goals['btts_yes_pct']}  |  Yok: %{goals['btts_no_pct']}")

    print(f"\n🔮 5. EN OLASI İLK 5 SKOR TAHMİNİ:")
    for i, s in enumerate(res["top_most_likely_scores"], 1):
        print(f"   {i}. Skor [{s['score']}] -> %{s['probability_pct']}")


def run_sensitivity_comparison():
    """
    Kullanıcının önerdiği 'Hedef Maçtaki Kazanç (Motivasyon)' metriğinin
    maç sonucuna doğrudan etkisini kanıtlayan A/B karşılaştırması.
    """
    print("\n" + "=" * 76)
    print("🔬 SENSİTİVİTY ANALİZİ: MOTİVASYON VE KAZANÇ METRİĞİ ETKİSİ")
    print("=" * 76)

    # 1. Gerçek Senaryo: Düşme hattındaki Demirspor can havliyle oynuyor
    h_lineup, a_lineup, ctx = get_championship_vs_relegation_scenario()
    res_real = MatchPredictor.predict_match(h_lineup, a_lineup, ctx)

    # 2. Karşılaştırma Senaryosu: Demirspor düşme potasında değil, hedefsiz orta sırada (Mid-Table) olsaydı?
    a_lineup.team.stakes.objective = TeamObjective.MID_TABLE_SAFE
    res_relaxed = MatchPredictor.predict_match(h_lineup, a_lineup, ctx)

    print(f"\nÖrnek Vaka: Demirspor'un 'Ligde Kalma Mücadelesi' (Motivasyon Farkı):")
    print(f"{'Durum':<35} | {'Demirspor Puan İhtimali (X veya 2)':<35}")
    print("-" * 76)
    
    real_pts = res_real['probabilities']['draw_pct'] + res_real['probabilities']['away_win_pct']
    relax_pts = res_relaxed['probabilities']['draw_pct'] + res_relaxed['probabilities']['away_win_pct']
    
    print(f"{'1. Can Havliyle (Düşme Savaşı)':<35} | %{real_pts:.1f} (Puan Alma Olasılığı)")
    print(f"{'2. Hedefsiz / Rahat Orta Sıra':<35} | %{relax_pts:.1f} (Puan Alma Olasılığı)")
    print(f"{'Fark (Motivasyonun Yarattığı Direnç)':<35} | +%{real_pts - relax_pts:.1f} puan direnç artışı!")
    print("-" * 76)


def main():
    print_banner()

    print("\n>>> SENARYO 1 ÇALIŞTIRILIYOR:")
    print("34. Hafta: Şampiyonluk Adayı (Yorgun, Gol Krallığı Kovalayan Forvet) vs.")
    print("          Düşme Hattındaki Takım (Dinlenmiş, Can Derdinde)")
    
    h_lineup, a_lineup, ctx = get_championship_vs_relegation_scenario()
    result1 = MatchPredictor.predict_match(h_lineup, a_lineup, ctx)
    format_breakdown(result1, h_lineup.team.name, a_lineup.team.name)

    # Motivasyon Metriği A/B Testi
    run_sensitivity_comparison()

    print("\n" + "=" * 76)
    print(">>> SENARYO 2 ÇALIŞTIRILIYOR: EZELİ DERBİ MAÇI")
    print("=" * 76)
    b_lineup, g_lineup, ctx_derby = get_derby_scenario()
    result2 = MatchPredictor.predict_match(b_lineup, g_lineup, ctx_derby)
    format_breakdown(result2, b_lineup.team.name, g_lineup.team.name)


if __name__ == "__main__":
    main()
