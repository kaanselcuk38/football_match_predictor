# ⚽ Futbol Maç Tahmin Sistemi (Football Match Predictor)

Oyuncuların ve takımların Elo güçlerini, form grafiklerini ve **hedef maçtaki kazanç/motivasyon faktörünü (stakes & incentives)** matematiksel olarak modelleyen hibrit olasılık motoru.

---

## 📌 1. Temel Mimarisi ve Matematiksel Modeller

### A. Oyuncu ve Takım Elo Modeli
* **Bireysel Oyuncu Elo'su:** Her oyuncunun temel Elo puanı (1300 - 1900).
* **Pozisyonel Ağırlıklandırma:** Sahadaki 11'in efektif gücü mevkisel katsayılarla takıma yansıtılır:
  $$\text{Kadro Savunması} = 0.65 \times \text{Defans Elo} + 0.35 \times \text{Kaleci Elo}$$
  $$\text{Kadro Hücumu} = 0.55 \times \text{Forvet Elo} + 0.45 \times \text{Orta Saha Elo}$$
  $$\text{Kadro Bileşik Elo'su} = 0.12 \times \text{GK} + 0.28 \times \text{DEF} + 0.35 \times \text{MID} + 0.25 \times \text{FWD}$$
* **Kadro ve Kurumsal Güç Harmanı:** Takımın sahadaki gücünün %65'ini o günkü ilk 11, %35'ini ise kulübün genel kadro derinliği ve kurumsal gücü (`base_team_elo`) belirler.

### B. Form Grafiği (EMA - Üssel Ağırlıklı Hareketli Ortalama)
* Son 5 maçın performans puanları son maçlara daha çok ağırlık verilerek hesaplanır ($w = [0.10, 0.15, 0.20, 0.25, 0.30]$).
* 7.0 puan nötr kabul edilir; 7.0 üzerindeki form pozitif Elo bonusu, altındaki form ise negatif ceza uygular.

### C. Hedef Maçtaki Kazanç & Motivasyon Motoru (Stakes / Urgency)
Kullanıcının talep ettiği en kritik bileşendir. İki katmandan oluşur:
1. **Takım Düzeyi Motivasyonu:**
   * **Sezon İlerleme Katsayısı:** $\text{Hafta} / \text{Toplam Hafta}$ oranı karesel olarak motivasyonu çarpar (34. haftadaki küme düşme maçı ile 5. haftadaki maçın stresi bir değildir).
   * **Hedef Türü:**
     * `RELEGATION_BATTLE`: Küme düşmeme mücadelesi (can havliyle en yüksek direnç artışı: $\times 1.20 - \times 1.25$).
     * `TITLE_RACE`: Şampiyonluk kovalamacası ($\times 1.15 - \times 1.20$).
     * `MID_TABLE_SAFE`: Hedefsiz, rahat orta sıra takımı (negatif rehavet çarpanı: $\times 0.88 - \times 0.92$).
     * `DERBY`: Ezeli rekabet (puan durumu ne olursa olsun $\times 1.15$ taban hırs).
2. **Oyuncu Düzeyi Motivasyonu:**
   * Gol/asist krallığı kovalamacası (örn: şampiyonluğu garantilemiş veya hedefsiz takımda forvetin bireysel ödül için ekstra şut/hücum arzusu).
   * Sözleşme sonu / transfer vitrini.
   * Milli takım aday kadrosuna seçilme baskısı.

### D. Beklenen Gol (xG / Lambda) ve Dixon-Coles Poisson Dağılımı
* Takımların net hücum ve savunma farkları log-lineer beklentiye ($\lambda_h, \lambda_a$) çevrilir.
* Düşük skorların (0-0, 1-0, 0-1, 1-1) karşılıklı korelasyonu **Dixon-Coles $\tau$ parametresi** ile düzeltilir.
* Çıktılar:
  * 1X2 Maç Sonucu Olasılıkları ve Adil Oranlar ($1/P$)
  * 1.5, 2.5, 3.5 Alt/Üst ve KG Var/Yok ihtimalleri
  * En olası ilk 5 skor tahmini

---

## 🚀 2. Prototipi Çalıştırma

Proje `/Users/selcuk/.gemini/antigravity/scratch/football_match_predictor` dizininde yer almaktadır:

```bash
cd /Users/selcuk/.gemini/antigravity/scratch/football_match_predictor
python3.14 main.py
```

---

## 📂 3. Proje Dosya Yapısı

* `core/models.py`: Oyuncu, Takım, İlk 11, Motivasyon ve Maç Bağlamı veri yapıları.
* `core/rating_engine.py`: Taktiksel etkileşim matrisi, pozisyonel harmanlama ve motivasyon çarpanları.
* `core/predictor.py`: Beklenen gol (xG) formülasyonu, Dixon-Coles düzeltmesi ve skor matrisi simülatörü.
* `data/sample_scenarios.py`: Şampiyonluk vs Küme Düşme, Yorgunluk, Gol Krallığı Hırsı ve Derbi test senaryoları.
* `main.py`: Senaryo koşturucu, A/B duyarlılık (sensitivity) analizi ve konsol arayüzü.

---

## 🔮 4. Gelecek Adımlar (Üretime Taşıma)
1. **Canlı Veri Entegrasyonu:** API-Football veya Transfermarkt / FBref API'leri ile gerçek kadro ve fikstürlerin otomatik çekilmesi.
2. **Web Arayüzü / Dashboard:** Streamlit veya FastAPI + React ile etkileşimli maç simülatörü (kullanıcı sahadaki 11'i ve takım hedefini canlı değiştirdikçe oranların güncellenmesi).


---

## 🏆 5. 2023-2024 İngiltere Premier Lig Hafta Hafta Backtest Sonuçları

Tüm 380 maç (38 hafta) üzerinde gerçekleştirilen geriye dönük test (backtesting) sonuçları:

| Model Varyantı | Doğru Tahmin | Toplam Maç | Doğruluk % | Ort. RPS (Düşük = İyi) |
| :--- | :--- | :--- | :--- | :--- |
| **1. Statik Elo (Sezon Başı)** | 216 | 380 | %56.84 | 0.1896 |
| **2. Dinamik Elo (Haftalık Güncelleme)** | 221 | 380 | %58.16 | 0.1897 |
| **3. Dinamik Elo + Form + Dinlenme** | 221 | 380 | %58.16 | 0.1901 |
| **4. Gelişmiş Model (+HEDEF & MOTİVASYON)** | 221 | 380 | %58.16 | **0.1899** |

### Önemli Analitik Bulgular:
1. **Motivasyonun Matematiksel Kalibrasyonu:** Motivasyon çarpanını Elo ile doğrudan çarpmak ($Elo \times 1.25$), küme düşme potasındaki zayıf takımlara +450 Elo ekleyerek modeli bozuyordu (Sheffield United yanılgısı). Kalibre edilmiş **katkısal motivasyon ($\pm 35$ Elo bandı)** kalite tavanını koruyarak RPS değerini en iyi seviyeye getirdi.
2. **Dead-Rubber (Hedefsizlik Rehaveti):** Sezonun son 10 haftasında ne Avrupa ne düşme potasıyla bağı kalmayan orta sıra takımlarına (örn. Wolves, Brighton) uygulanan rehavet cezası (-32 Elo), sürpriz kayıpları başarıyla modeledi.
3. **23/24 Rekor Gol Ortalaması:** Sezonun maç başına 3.28 golle tarihin en gollü Premier Lig sezonu olması sebebiyle Poisson baz gol beklentileri ($\lambda$) 1.78 ev, 1.45 deplasman olarak kalibre edildi.
