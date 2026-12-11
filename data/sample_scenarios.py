"""
Örnek Senaryo Veri Seti (Sample Scenarios)
Modelin tüm dinamiklerini (Elo, Form, Bireysel Motivasyon, Takım Hedefi, Yorgunluk)
test eden gerçekçi futbol maçları simülasyonu.
"""

from core.models import (
    Player, Position, PlayerMotivation, 
    Team, TeamStakes, TeamObjective, TacticalStyle, 
    Lineup, MatchContext
)


def get_championship_vs_relegation_scenario():
    """
    SENARYO 1: 34. Hafta - Şampiyonluk Kovalayan Lider vs Düşme Hattında Can Derdindeki Takım
    
    Ev Sahibi: 'Atlas SK'
      - Lig 1.si (Şampiyonluk potasında, 1 puan farkla lider)
      - Kalitesi çok yüksek (Elo 1760)
      - Yıldız Forveti 'Lucas Silva' ligde 24 golle Gol Krallığı yarışında (bireysel motivasyon tavan)
      - ANCAK: Hafta içi Avrupa maçı oynadı, sadece 3 gün dinlendi (fiziksel yorgunluk dezavantajı)
      
    Deplasman: 'Demirspor'
      - Lig 18.si (Düşme potasında, kurtulmak için en az 1 puana muhtaç)
      - Kalitesi düşük (Elo 1490)
      - ANCAK: 7 gündür bu maça bileniyor, tam zinde, taktik olarak derin savunma (Low Block) oynuyor
      - Takım motivasyonu: Ekstrem (Ölüm-kalım maçı)
    """
    # 1. Atlas SK (Ev Sahibi)
    atlas_team = Team(
        id="atlas_sk",
        name="Atlas SK (Lider)",
        base_team_elo=1760.0,
        recent_results=['W', 'W', 'W', 'D', 'W'],  # Formda
        tactical_style=TacticalStyle.POSSESSION,
        rest_days=3,  # Yorgun!
        stakes=TeamStakes(
            objective=TeamObjective.TITLE_RACE,
            is_derby=False,
            season_week=34,
            total_weeks=38,
            points_to_target=1
        )
    )

    atlas_gk = Player("a_gk", "Volkan Kaya", Position.GK, base_elo=1720.0, form_scores=[7.5, 8.0, 7.0, 8.5, 7.0], minutes_played_last_30d=360)
    
    atlas_def = [
        Player("a_d1", "M. Davies", Position.DEF, 1710.0, [7.0, 7.5, 7.0, 6.5, 7.5], 400),
        Player("a_d2", "K. Zouma", Position.DEF, 1750.0, [8.0, 7.5, 8.0, 7.0, 7.5], 420),
        Player("a_d3", "A. Bastoni", Position.DEF, 1770.0, [7.5, 8.0, 8.5, 8.0, 7.5], 450),
        Player("a_d4", "F. Dimarco", Position.DEF, 1740.0, [7.0, 7.5, 8.0, 7.0, 8.0], 390),
    ]

    atlas_mid = [
        Player("a_m1", "H. Calhanoglu", Position.MID, 1780.0, [8.0, 8.5, 7.5, 8.0, 8.5], 430),
        Player("a_m2", "N. Barella", Position.MID, 1790.0, [8.5, 7.5, 8.0, 8.5, 8.0], 440),
        Player("a_m3", "H. Mkhitaryan", Position.MID, 1730.0, [7.0, 7.0, 6.5, 7.5, 7.0], 350),
    ]

    # Yıldız golcü Lucas Silva: Gol Krallığı motivasyonu çok yüksek!
    atlas_fwd = [
        Player(
            "a_f1", "Lucas Silva", Position.FWD, 1840.0, [8.5, 9.0, 8.0, 8.5, 9.5], 380,
            motivation=PlayerMotivation(golden_boot_race=1.0, contract_showcase=0.5)
        ),
        Player("a_f2", "M. Thuram", Position.FWD, 1760.0, [7.5, 7.0, 8.0, 7.5, 8.0], 360),
        Player("a_f3", "J. Correa", Position.FWD, 1690.0, [6.5, 6.5, 7.0, 6.5, 6.0], 210),
    ]

    atlas_lineup = Lineup(atlas_team, atlas_gk, atlas_def, atlas_mid, atlas_fwd)

    # 2. Demirspor (Deplasman)
    demir_team = Team(
        id="demirspor",
        name="Demirspor (Düşme Hattı)",
        base_team_elo=1490.0,
        recent_results=['L', 'D', 'L', 'W', 'D'], # Kötü gidişat ama son haftalarda direnç
        tactical_style=TacticalStyle.LOW_BLOCK,     # Katı savunma
        rest_days=7,                              # Tam dinlenmiş
        stakes=TeamStakes(
            objective=TeamObjective.RELEGATION_BATTLE,
            is_derby=False,
            season_week=34,
            total_weeks=38,
            points_to_target=2                     # Kurtulmaya 2 puan
        )
    )

    demir_gk = Player("d_gk", "Ali Er", Position.GK, 1510.0, [8.0, 7.5, 6.5, 8.5, 8.0], 360,
                      motivation=PlayerMotivation(point_to_prove=0.8)) # Maçın yıldızı olmak istiyor
    
    demir_def = [
        Player("d_d1", "S. Kaya", Position.DEF, 1480.0, [7.0, 6.5, 6.0, 7.0, 7.0], 360),
        Player("d_d2", "I. Donk", Position.DEF, 1520.0, [7.5, 7.0, 6.5, 8.0, 7.5], 360),
        Player("d_d3", "E. Cocalic", Position.DEF, 1490.0, [6.5, 7.0, 6.5, 7.0, 6.5], 360),
        Player("d_d4", "O. Celik", Position.DEF, 1460.0, [6.5, 6.0, 6.5, 6.5, 7.0], 340),
    ]

    demir_mid = [
        Player("d_m1", "M. Topal", Position.MID, 1510.0, [7.0, 7.0, 6.5, 7.5, 7.0], 360),
        Player("d_m2", "G. Castro", Position.MID, 1500.0, [6.5, 6.5, 7.0, 7.0, 6.5], 350),
        Player("d_m3", "A. Ndiaye", Position.MID, 1520.0, [7.5, 7.0, 6.5, 8.0, 7.0], 360),
        Player("d_m4", "Y. Belhanda", Position.MID, 1530.0, [7.0, 6.0, 7.0, 7.5, 7.0], 310),
    ]

    demir_fwd = [
        Player("d_f1", "M. Balotelli", Position.FWD, 1540.0, [6.5, 7.5, 6.0, 8.0, 7.5], 290,
               motivation=PlayerMotivation(point_to_prove=1.0)), # Büyük maçta kendini kanıtlama
        Player("d_f2", "E. Akbaba", Position.FWD, 1490.0, [7.0, 6.5, 7.0, 7.0, 6.5], 340),
    ]

    demir_lineup = Lineup(demir_team, demir_gk, demir_def, demir_mid, demir_fwd)

    return atlas_lineup, demir_lineup, MatchContext()


def get_derby_scenario():
    """
    SENARYO 2: Ezeli Rekabet Derbisi (Puan tablosu önemsiz, maksimum hırs)
    """
    # Takım 1: Boğaziçi FK
    boga_team = Team(
        id="bogazici",
        name="Boğaziçi FK (Ev Sahibi)",
        base_team_elo=1680.0,
        recent_results=['W', 'L', 'W', 'D', 'W'],
        tactical_style=TacticalStyle.HIGH_PRESS,
        rest_days=6,
        stakes=TeamStakes(
            objective=TeamObjective.CHAMPIONS_LEAGUE,
            is_derby=True,
            season_week=28,
            total_weeks=38
        )
    )
    boga_gk = Player("b_gk", "U. Cakir", Position.GK, 1690.0, [7.5, 8.0, 7.0, 8.0, 7.5])
    boga_def = [
        Player("b_d1", "F. Kadioglu", Position.DEF, 1720.0, [8.0, 8.5, 7.5, 8.0, 8.5], motivation=PlayerMotivation(derby_passion=1.0)),
        Player("b_d2", "V. Nelsson", Position.DEF, 1680.0, [7.0, 7.5, 7.0, 7.5, 7.0]),
        Player("b_d3", "A. Bardakci", Position.DEF, 1700.0, [7.5, 8.0, 7.0, 8.0, 8.0], motivation=PlayerMotivation(derby_passion=1.0)),
        Player("b_d4", "S. Boey", Position.DEF, 1710.0, [8.0, 7.5, 8.0, 7.5, 8.0]),
    ]
    boga_mid = [
        Player("b_m1", "L. Torreira", Position.MID, 1730.0, [8.5, 8.0, 8.5, 8.0, 8.5], motivation=PlayerMotivation(derby_passion=0.9)),
        Player("b_m2", "G. Sara", Position.MID, 1690.0, [7.5, 7.0, 8.0, 7.5, 8.0]),
        Player("b_m3", "D. Mertens", Position.MID, 1710.0, [8.0, 7.5, 8.0, 7.0, 8.0]),
    ]
    boga_fwd = [
        Player("b_f1", "M. Icardi", Position.FWD, 1770.0, [8.0, 8.5, 7.5, 9.0, 8.5], motivation=PlayerMotivation(derby_passion=1.0, golden_boot_race=0.8)),
        Player("b_f2", "B. Yilmaz", Position.FWD, 1710.0, [8.0, 7.5, 8.5, 8.0, 7.5]),
        Player("b_f3", "K. Akturkoglu", Position.FWD, 1700.0, [7.5, 7.0, 7.5, 8.0, 8.0]),
    ]
    boga_lineup = Lineup(boga_team, boga_gk, boga_def, boga_mid, boga_fwd)

    # Takım 2: Galata Gençlik
    galata_team = Team(
        id="galata",
        name="Galata Gençlik (Deplasman)",
        base_team_elo=1665.0,
        recent_results=['W', 'W', 'D', 'W', 'L'],
        tactical_style=TacticalStyle.COUNTER_ATTACK,
        rest_days=6,
        stakes=TeamStakes(
            objective=TeamObjective.CHAMPIONS_LEAGUE,
            is_derby=True,
            season_week=28,
            total_weeks=38
        )
    )
    galata_gk = Player("g_gk", "D. Livakovic", Position.GK, 1680.0, [7.5, 7.0, 8.0, 7.5, 8.0])
    galata_def = [
        Player("g_d1", "B. Osayi", Position.DEF, 1670.0, [7.5, 7.5, 7.0, 7.5, 8.0]),
        Player("g_d2", "A. Djiku", Position.DEF, 1690.0, [7.5, 8.0, 7.5, 8.0, 7.5]),
        Player("g_d3", "R. Becao", Position.DEF, 1680.0, [7.0, 7.5, 7.0, 8.0, 7.0]),
        Player("g_d4", "J. Oosterwolde", Position.DEF, 1690.0, [8.0, 7.5, 8.0, 7.5, 8.0]),
    ]
    galata_mid = [
        Player("g_m1", "Fred", Position.MID, 1740.0, [8.5, 8.5, 8.0, 8.5, 8.0], motivation=PlayerMotivation(derby_passion=0.9)),
        Player("g_m2", "S. Szymanski", Position.MID, 1700.0, [7.5, 7.0, 7.5, 8.0, 7.5]),
        Player("g_m3", "I. Yuksek", Position.MID, 1670.0, [7.5, 8.0, 7.0, 7.5, 8.0]),
    ]
    galata_fwd = [
        Player("g_f1", "E. Dzeko", Position.FWD, 1740.0, [8.0, 7.5, 8.0, 7.5, 8.5], motivation=PlayerMotivation(derby_passion=0.9)),
        Player("g_f2", "D. Tadic", Position.FWD, 1730.0, [8.0, 8.0, 8.5, 7.5, 8.0]),
        Player("g_f3", "Allan Saint-Maximin", Position.FWD, 1710.0, [7.5, 7.0, 8.0, 8.5, 7.5]),
    ]
    galata_lineup = Lineup(galata_team, galata_gk, galata_def, galata_mid, galata_fwd)

    return boga_lineup, galata_lineup, MatchContext()
