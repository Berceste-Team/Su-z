<div align="center">

# 🌱 Suİz

### Su Bütçesi Kısıtlı, Edge AI Destekli, Kapalı Döngülü Akıllı Sulama Karar Sistemi

**Arduino® UNO™ Q** üzerinde çalışan; sulama kararını üreten, fiziksel olarak uygulayan ve sonucunu sensörlerle doğrulayan tarımsal karar destek prototipi

`Arduino UNO Q Türkiye İnovasyon Proje Yarışması` · `Kategori: Yapay Zekâ` · `İkincil odak: Sosyal ve Çevresel Etki`

</div>

> **Kaynak notu:** Projenin güncel bilgisi (durum, takvim, kurulum, bağlantı şeması) tek yerde tutulur: [proje sitesi](https://berceste-team.github.io/Su-z/) (kaynağı bu depodaki `docs/`). Bu README ve [docs/donanim-plani.md](docs/donanim-plani.md) ayrıntılı teknik kayıttır ve siteyle aynı karar ve tarihleri içerir. Görevler [GitHub issue'larında](https://github.com/Berceste-Team/Su-z/issues) tutulur (kurallar için [AGENTS.md](AGENTS.md)).

---

## 📋 Proje Kartı

| | |
| :--- | :--- |
| **Platform** | Arduino® UNO™ Q (STM32U585 MCU + Qualcomm® Dragonwing™ QRB2210 MPU) |
| **Kategori** | Yapay Zekâ *(ikincil: Sosyal ve Çevresel Etki)* |
| **Fiziksel prototip ölçeği** | 2 adet ≈ 0,17 m² test yatağı (iç ölçü 47 × 36 cm), toplam ≈ 0,34 m² |
| **Örnek tarla ölçeği** | 1 dekar (1000 m²), mm tabanlı dijital ikiz / senaryo motoru ile |
| **Geliştirme dönemi** | 15 Ekim – 30 Aralık 2026 |
| **Doğrulama** | A/B deneyi: Suİz ve zamanlayıcı tabanlı geleneksel sulama; hızlı döngülü model bitki: roka (3–4 hafta; bu deneyde 29 Kasım – 6 Ocak, 38 gün, kış koşulları) |
| **Yayın** | GitHub, Arduino Project Hub ve maker.robotistan.com (ekip takvimi: 30 Aralık 2026 – 17 Ocak 2027) |
| **Durum** | 25 Aralık 2026: **B2 sadeleştirme kararı alındı.** 21–24 Aralık'ta güvenlik/yedekleme/`keepalive` PR'ları (`#82–#102`) main'e alınıp karta yüklendi (`b3aadd0`). 23–24 Aralık saha testlerinde MOSFET A sağlam doğrulandı (`4,82 V`) ve arızalı Pompa A yedeğiyle değiştirildi, ancak iki YF-S401 akış sensörü de düşük debide (`~0,14–0,21 L/dk`) ve `3,3 V`'ta tutarsız darbe saydı (`NO_FLOW`). 24→25 Aralık **9,8 saatlik gece izlemesinde** (`measurement-only`, 5 V çekili) 4 nem sensörü, DHT22 ve UNO Q **1784 ölçüm, 0 kopma, 0 reset** ile kusursuz çalıştı; gece yarısı otomatik CSV ve SQLite yedeği doğrulandı. Bu nedenle kovalar, pompalar, MOSFET'ler, 5 V adaptör ve akış sensörleri deney dışı bırakıldı; kart 7/24 ölçüm ve karar motorunu çalıştıracak, sulama mezürle elle yapılıp sisteme kaydedilecek ([#103](https://github.com/Berceste-Team/Su-z/issues/103)). **26 Aralık 2026 00:50'de öneri modlu yazılım kartta `normal` moda alındı ve E5 başladı: 26 Aralık – 5 Ocak (11 gün)** (§9.2, §11) |
| **Güncel takip** | [Proje sitesi](https://berceste-team.github.io/Su-z/) tek veri kaynağıdır; görevler GitHub issue'larında tutulur, bkz. yukarıdaki not ve [AGENTS.md](AGENTS.md) |

> **25 Aralık 2026 · B2 sadeleştirme kararı:** 23–24 Aralık saha testlerinde YF-S401 A (`5,1–5,5 sn`'de `1–4` darbe → `NO_FLOW`) ve YF-S401 B (23 Aralık `~700 darbe/L`, 24 Aralık `26,3 sn / 60 mL / 30 darbe ≈ 500 darbe/L` → `NO_FLOW`) düşük debide ve `3,3 V`'ta tutarsız kaldı. 5 V + gerilim bölücü ve hidrolik yenileme için takvimde yeterli süre kalmadığından, 9,8 saatlik 0 hatalı gece izlemesinin ardından **B2 kurulumuna** geçildi: kovalar, pompalar, MOSFET'ler, 5 V adaptör ve akış sensörleri kaldırılır; yalnızca UNO Q + 4× v1.2 nem sensörü + DHT22 aktif kalır. Karar-destek modu ve elle ölçülü sulama kaydı [#103](https://github.com/Berceste-Team/Su-z/issues/103)'te (ilk parça PR #107 merge edildi) takip edilir. 11 günlük B bütçesi **`23,4 mm` (`≈ 4,0 L`)** ([#104](https://github.com/Berceste-Team/Su-z/issues/104)) ve B nem eşiği **`%40`** (72 saat yalnızca üst sınır, yedek doz yalnızca iki sensör >24 saat şüpheliyse; [#105](https://github.com/Berceste-Team/Su-z/issues/105)) 3/3 ekip onayıyla kesinleşti; `app/settings.toml` buna göre güncellendi ([#108](https://github.com/Berceste-Team/Su-z/issues/108), PR #109). Yatak A’nın dozu en geç 2 saat gecikmeyle dökülür (25 Aralık 2026). Günlük kullanım: [yazılım planı §3.6](docs/yazilim-plani.md).
>
> *Önceki not (20 Aralık 2026):* Ekip, yayın döneminin bitişini 17 Ocak 2027 olarak güncelledi. 20 Aralık'ta planlanan kova yükseltme ve YF-S401 5 V dönüşümü 25 Aralık B2 kararıyla rafa kaldırıldı.


## 📑 İçindekiler

1. [Özet](#1-özet)
2. [Problem Tanımı ve Odak Alanı](#2-problem-tanımı-ve-odak-alanı)
3. [Çözüm Yaklaşımı ve Temel Katkılar](#3-çözüm-yaklaşımı-ve-temel-katkılar)
4. [Ölçek ve Test Düzeni](#4-ölçek-ve-test-düzeni)
5. [Sistem Mimarisi](#5-sistem-mimarisi)
6. [Donanım](#6-donanım)
7. [Yazılım, Yapay Zekâ ve Karar Mekanizması](#7-yazılım-yapay-zekâ-ve-karar-mekanizması)
8. [Güvenlik ve Hata Yönetimi](#8-güvenlik-ve-hata-yönetimi)
9. [Doğrulama Metodolojisi ve Deney Tasarımı](#9-doğrulama-metodolojisi-ve-deney-tasarımı)
10. [Beklenen Çıktılar](#10-beklenen-çıktılar)
11. [Proje Geliştirme Takvimi ve Kilometre Taşları](#11-proje-geliştirme-takvimi-ve-kilometre-taşları)
12. [Riskler ve Yedek Planlar](#12-riskler-ve-yedek-planlar)
13. [Sosyal ve Çevresel Etki](#13-sosyal-ve-çevresel-etki)
14. [Depo Yapısı, Durum ve Lisans](#14-depo-yapısı-durum-ve-lisans)
15. [Kaynaklar](#15-kaynaklar)

---

## 1. Özet

Sulamada klasik yaklaşım, toprak nemi bir eşiğin altına düştüğünde pompayı çalıştırmaktır. Su kaynağı kısıtlı olduğunda bu yaklaşım yetersiz kalır: sulama kararı yalnızca "toprak şu an ne kadar kuru?" sorusuna değil, **"eldeki su sezonun kalanına nasıl yetecek?"** sorusuna da bağlı olmalıdır.

**Suİz**, bu soruyu cihaz üzerinde yanıtlayan fiziksel bir karar destek sistemidir. Arduino UNO Q'nun iki işlemcisini birlikte kullanır: gerçek zamanlı ve güvenlik açısından kritik işler MCU'da, yapay zekâ çıkarımı ve karar mantığı Linux tarafında (MPU) çalışır. Sistem şu döngüyü sürekli işletir:

```text
Ölç → Doğrula → Tahmin Et → Karar Ver → Uygula → Sonucu Doğrula
```

- **Ölç:** Toprak nemi (iki derinlik), ortam sıcaklığı (opsiyonel toprak sıcaklığı), hava nemi, güneş radyasyonu (hava durumu servisinden), depo hacmi (akış sensöründen hesaplanır).
- **Doğrula:** Sensör verisi, karar sürecine girmeden önce fiziksel ve istatistiksel tutarlılık kontrolünden geçer.
- **Tahmin Et:** Model, toprak neminin önümüzdeki saatlerdeki seyrini tahmin eder.
- **Karar Ver:** Politika; tahmini, ürünün su ihtiyacını ve **kalan su bütçesini** birlikte değerlendirir.
- **Uygula:** MCU pompayı, güvenlik sınırları içinde çalıştırır.
- **Sonucu Doğrula:** Su akışı, depo hacmi ve sulama sonrası toprak tepkisi ile kararın gerçekten uygulanıp uygulanmadığı kontrol edilir.

Sistem; kuru çalışmayı, tıkanıklığı, sensör arızasını ve bağlantı kaybını fiziksel olarak tespit eder ve güvenli duruma geçer. Ek olarak, FAO yöntemlerine dayanan bir **ürün uygunluk ve senaryo (what-if) motoru**, kullanıcıya "su bütçem %20 azalırsa hangi kararlar değişir?" sorusunun yanıtını sunar.

Doğrulama, tohumdan hasada 3–4 hafta süren (bu deneyde 29 Kasım – 6 Ocak, 38 gün; kış koşulları) hızlı döngülü bir model bitkiyle (roka), ≈ 0,17 m²'lik iki kontrollü test yatağında **zamanlayıcı tabanlı geleneksel sulamaya karşı** A/B testiyle yapılır. Karar katmanı bütçeyi **mm (L/m²)** biriminde tuttuğu için ölçekten bağımsızdır; aynı motor 1 dekarlık örnek bir tarla için de çalıştırılabilir.

### English Summary

**Suİz** is a closed-loop, water-budget-aware irrigation decision system running on the **Arduino UNO Q**. The real-time **STM32 MCU** handles sensing, pump control and hardware-level safety interlocks; the **Linux MPU** runs a lightweight on-device ML model that forecasts root-zone soil moisture, a residual-based anomaly detector for sensor trust, and a budget-aware decision policy. Every irrigation decision is verified physically through flow measurement, tank level and post-irrigation soil response. A FAO-based crop-suitability and what-if engine works in millimetres of water, so it is scale-independent. The prototype is validated on two controlled ≈ 0.17 m² test beds with a fast-cycle model crop (rocket) in an A/B test (Suİz vs. a tuned timer baseline) and evaluated with a 1-decare virtual field. All results, including negative ones, will be reported transparently on Arduino Project Hub.

---

## 2. Problem Tanımı ve Odak Alanı

Tarımsal üretimde kullanılan tatlı su kaynaklarının hızla tükenmesi, üreticileri sınırlı su bütçeleriyle en yüksek verimi almaya zorlamaktadır. Küresel ölçekte tatlı su çekimlerinin yaklaşık %70'i tarımsal sulamada kullanılmaktadır (FAO AQUASTAT); Türkiye'de de sulama, toplam su kullanımının en büyük kalemidir.

Mevcut otomatik sulama sistemleri çoğunlukla tek derinlikli sabit eşik değerlerine ya da kör zamanlayıcılara dayanmaktadır. Bu yaklaşım sahada dört temel aksaklık yaratır:

1. **Sensör sapmaları ve hatalı tetikleme:** Bozulan veya kayan sensör verisi gereksiz sulamaya ya da bitkinin susuz kalmasına yol açar.
2. **Doğrulamasız aktüasyon:** Pompa arızası, boru tıkanması veya hat patlaması durumunda sistem sulama yapıldığını varsayar.
3. **Bütçe ve tahmin eksikliği:** Gelecek saatlerdeki buharlaşma/terleme (ET) eğilimi ve depoda kalan toplam su hacmi karar anında hesaba katılmaz.
4. **Bulut bağımlılığı:** Kırsal alanlarda internet kesintisi yaşandığında bulut tabanlı sistemler işlevini yitirir.

Suİz, tüm bu süreçleri internet bağlantısı gerektirmeyen, kendi içinde doğrulamalı yerel bir Edge AI mimarisiyle ele alır.

---

## 3. Çözüm Yaklaşımı ve Temel Katkılar

Suİz'in yenilik iddiası tek bir özellikte değil, üç ilkenin **tek bir fiziksel döngüde** birleşmesindedir:

### 💧 Katkı 1 — Su bütçesi kısıtlı karar
Sulama politikası, kalan su bütçesini ve kalan gün sayısını kullanarak **bütçe hızı** hesaplar. Yalnızca "toprak kuru mu?" değil, "bu sulamayı şimdi yapmak sezonun kalanını riske atar mı?" sorusuna göre karar verir. Su azaldığında sistem kademeli olarak **Kritik Su** moduna geçer ve yalnızca öncelikli sulama yapar.

### 🔐 Katkı 2 — Güvenilir veri ve doğrulanmış uygulama
Karar üç yerde doğrulanır: **girdi** (sensör sağlığı ve anomali kontrolü), **eylem** (pompa açıldıktan sonra su akışı ve depo düşüşü), **etki** (sulama sonrası toprak neminin beklenen tepkisi). Kritik güvenlik kuralları (kuru çalışma kilidi, azami çalışma süresi) MCU üzerinde, yapay zekâdan bağımsız çalışır.

### 🧠 Katkı 3 — Açıklanabilir, yerel Edge AI
Model çıkarımı, karar politikası ve pano cihazın kendi Linux ortamında çalışır; temel işlevler internet gerektirmez. Her karar; girdileri, tahmini, bütçe durumu ve güven skoruyla birlikte gösterilir.

### 🌾 Karar destek katmanı — Ürün uygunluğu ve senaryolar
Bu üç çekirdek katkının üzerine, aynı bütçe mantığını kullanan bir **ürün uygunluk ve what-if motoru** eklenir (bkz. [7.7](#77-ürün-uygunluk-ve-senaryo-motoru)). Bu katman kesin bir "şu ürünü ek" emri vermez; FAO yöntemine dayalı **karşılaştırmalı göreli verim tahminleri** üretir.

### Kapsam sınırları

Suİz'in ne olmadığını açıkça belirtmek, iddiaların doğrulanabilir kalması için önemlidir:

- Gerçek bir tarlada denenmiş bir ürün **değildir**; prototip ≈ 0,17 m²'lik test yataklarında doğrulanır (bkz. [Bölüm 4](#4-ölçek-ve-test-düzeni)).
- Ürün uygunluk skoru **verim garantisi** değildir; sezonluk, yaklaşık bir su-verim ilişkisine dayanır.
- Kamera tabanlı bitki analizi, uydu verisi ve çok tarlalı yönetim çekirdek kapsamın dışındadır (bkz. [Bölüm 13](#13-sosyal-ve-çevresel-etki)).

---

## 4. Ölçek ve Test Düzeni

Gerçek bir tarlada test yapmak bu yarışmanın süresi ve mevsimi içinde mümkün değildir. Suİz bu nedenle **iki katmanlı bir ölçek stratejisi** kullanır: kapalı döngü fiziksel donanımla küçük ölçekte doğrulanır, karar katmanı ise ölçekten bağımsız bir birimle tasarlanır.

### 4.1 Neden milimetre?

Tarımsal su bütçesi litre yerine **mm** cinsinden ifade edilir:

```text
1 mm su = 1 L/m²
```

Kök bölgesindeki su dengesi birim alan başına belirlenir. Bu yüzden 0,17 m²'lik bir yatakla 1000 m²'lik bir tarlanın bütçesi aynı birimde karşılaştırılabilir. Litre karşılığı yalnızca alan çarpılarak bulunur.

| | Fiziksel prototip (yatak başına) | Örnek tarla (dijital ikiz) |
| :--- | :--- | :--- |
| **Alan** | ≈ 0,17 m² (iç ölçü 47 × 36 cm) | 1 dekar = 1000 m² |
| **1 mm su** | ≈ 0,17 L | 1000 L |
| **Rolü** | Kapalı döngüyü fiziksel olarak doğrulamak | Karar ve senaryo motorunu tarla ölçeğinde göstermek |
| **Ölçek oranı** | Örnek tarlanın yaklaşık 1/6000'i | — |

### 4.2 Fiziksel test yatakları

| Özellik | Değer |
| :--- | :--- |
| **Yatak sayısı** | 2 (Yatak A: kontrol, Yatak B: Suİz). Bütçe ve zaman elverirse 3. yatak: Yatak C (kısıtlı bütçe) |
| **Kasa boyutu** | İç ölçü yaklaşık 47 × 36 cm, derinlik 25 cm, toprak derinliği 15 cm (kasa başına 50 L toprak; 29 Kasım'da 16 cm idi, 16 Aralık'ta 1 cm çökmüş ölçüldü; kasalar 28 Kasım 2026'da alındı; ilk plan 60 × 40 cm, 0,24 m² idi) |
| **Bitki** | Roka (*Eruca vesicaria*): tohumdan hasada 3–4 hafta süren hızlı döngülü model bitki (bu deneyde 29 Kasım – 6 Ocak, 38 gün; kış koşulları). İki yatakta aynı ekim yoğunluğu |
| **Sulama hattı** | Yatak başına bir gözenekli / damlatıcılı sulama hattı, ayrı pompa ve ayrı depo |
| **Depo** | Yatak başına bir 12 L kova (kapaklı, ışık geçirmeyen; bütçe hesabı ve kuru çalışma testleri için) |
| **Sensörler (yatak başına)** | 2 korozyona dayanıklı kapasitif toprak nem sensörü (kök bölgesi ≈ 5 cm, süzülme bölgesi ≈ 10 cm), akış sensörü, şamandıra (depo hacmi akış sensöründen hesaplanır) |
| **Ortam** | Kapalı alan, balkon veya cam önü; ışık yetersizse LED bitki lambası. Ortam sıcaklık/nem sensörü iki yatak için ortaktır; güneş radyasyonu Open-Meteo'dan alınır |

İki derinlikte sensör bulunması yalnızca ölçüm zenginliği değil, aynı zamanda **çapraz doğrulama** sağlar: sulamadan sonra üst sensör alttan önce tepki vermelidir; bu ilişki bozulursa sensör şüpheli işaretlenir.

### 4.3 Prototip su bütçesi

Prototipte bütçe **A/B tam veri döneminin (E5) 16 günü** için tanımlanır (21 Aralık – 5 Ocak). İç mekânda bitki su tüketiminin yaklaşık 1–3 mm/gün aralığında olacağı varsayılmıştır; bu değer E2 (kuruma eğrisi) deneyleriyle kalibre edilecektir. Tutarlar önceki 20 günlük plandaki günlük ortalamalar korunarak 16 güne ölçeklendi (14 Aralık 2026); kesin değer E2 verisiyle belirlenir.

| Senaryo | Bütçe (16 gün) | Litre (0,17 m² yatak) | Günlük ortalama |
| :--- | :--- | :--- | :--- |
| Normal | 34 mm | 5,8 L | ≈ 2,1 mm/gün |
| %20 kısıtlı | 27 mm | 4,6 L | ≈ 1,7 mm/gün |
| %40 kısıtlı | 21 mm | 3,6 L | ≈ 1,3 mm/gün |

Yaklaşık 0,17 m²'lik yatakta 1 mm su yaklaşık 170 mL'dir. 10 Aralık 2026'da çekvalf, hortum ve akış sensörü takılıyken ölçülen gerçek pompa debisi **0,40–0,41 L/dk**'dır; bu nedenle 1 mm'lik zamanlayıcı dozu yaklaşık **25 saniye** (~322–335 darbe) sürer. Yatak A'nın günlük yaklaşık 2 mm'lik suyu (29 Aralık'a kadar 2 × 1 mm, 30 Aralık'tan itibaren tek seferde), bitkiyi strese sokmayacak şekilde **normal bütçeye yakın** ayarlanır.

Suİz, gerçek tüketime göre daha seyrek ve daha büyük dozlarla sulama yapabilir. MCU her pompa çalışmasını en çok 60 saniye ile sınırlar. Python büyük dozları, ölçülen debiyle yaklaşık 50 saniyeye sığacak parçalara (**≈ 335 mL**, **≈ 2,0 mm**) böler. Aynı yatakta parçalar arasında en az 20 dakika bekler ve parçaları tek karar olarak kaydeder. [Yazılım planı §4.7](docs/yazilim-plani.md#47-donanım-tarafının-kararını-bekleyenler)

### 4.4 Deney grupları

| Grup | Sulama yöntemi | Amaç |
| :--- | :--- | :--- |
| **Yatak A (kontrol)** | Ayarlanmış sabit takvim: günde 340 mL (29 Aralık'a kadar iki doz, 30 Aralık'tan itibaren tek doz) | Yaygın uygulamayı temsil eder |
| **Yatak B (Suİz)** | Bütçe tavanı 34 mm; kararlar model + politika ile | Suİz'in su kullanımı ve bitki gelişimi üzerindeki etkisi |
| **Yatak C (opsiyonel)** | Suİz, bütçe tavanı 27 mm | Kısıtlı bütçede karar davranışı |

### 4.5 Ölçeğin sınırlılıkları

Küçük ölçek dürüstçe raporlanması gereken sınırlar getirir:

- Bir yatak, tarladaki **mekânsal değişkenliği** (toprak heterojenliği, damla hattı boyunca basınç kaybı) temsil etmez.
- Her grupta tek yatak bulunduğundan sonuçlar **istatistiksel anlamlılık iddiası taşımaz**; prototip düzeyinde karşılaştırmalı gösterimdir.
- Kısa süreli bir deneme, sezon boyu su stresi etkilerini kapsamaz.

**Ölçek büyütme yolu:** Gerçek bir tarlada her sulama vanası bir **bölgedir** ve Suİz'in karar birimi bölgedir. Prototipteki yatak, bir bölgenin küçük ölçekli karşılığıdır. Karar katmanı mm biriminde çalıştığı için bölge büyüdüğünde yalnızca hidrolik donanım (pompa, vana, boru çapı) değişir; politika ve model mantığı aynı kalır.

---

## 5. Sistem Mimarisi

UNO Q, tek kart üzerinde iki işlemci barındırır: Linux çalıştıran **Qualcomm Dragonwing QRB2210 (MPU)** ve gerçek zamanlı **STM32U585 (MCU)**. İkisi Arduino'nun **Bridge (RPC)** kütüphanesiyle haberleşir. Suİz bu ayrımı bilinçli olarak kullanır: **güvenlik ve gerçek zaman MCU'da, zekâ ve arayüz MPU'da** çalışır.

```mermaid
flowchart LR
    subgraph SAHA["Saha Katmanı"]
        SOIL["Toprak nem sensörleri x4"]
        ENV["Sıcaklık, hava nemi"]
        LVL["Şamandıra (depo alt sınırı)"]
        FLOW["Akış sensörleri x2"]
        PUMP["Mini dalgıç pompalar x2"]
    end

    subgraph MCU["UNO Q - MCU (STM32U585) - Gerçek zaman ve güvenlik"]
        READ["Örnekleme ve medyan filtre"]
        SAFE["Güvenlik denetçisi"]
        DRIVE["Pompa sürücü"]
        BACKUP["Güvenli bekleme: pompa kapalı"]
    end

    subgraph MPU["UNO Q - MPU (Linux) - Zekâ ve arayüz"]
        LOG["Veri kaydı"]
        ANOM["Anomali tespiti"]
        FORE["Toprak nemi tahmini"]
        POLICY["Karar politikası ve su bütçesi"]
        CROP["Ürün uygunluk ve senaryo motoru"]
        DASH["Yerel web panosu"]
    end

    SOIL --> READ
    ENV --> READ
    LVL --> READ
    LVL --> SAFE
    FLOW --> SAFE
    READ -->|"Bridge / RPC"| LOG
    LOG --> ANOM
    ANOM --> FORE
    FORE --> POLICY
    POLICY --> CROP
    POLICY -->|"Sulama izni ve doz"| SAFE
    SAFE --> DRIVE
    DRIVE --> PUMP
    PUMP --> FLOW
    SAFE -->|"Sonuç ve alarmlar"| LOG
    BACKUP -.->|"MPU yanıt vermezse"| SAFE
    LOG --> DASH
    CROP --> DASH
```

### 5.1 Sorumluluk dağılımı

| Katman | Görev | Neden burada? |
| :--- | :--- | :--- |
| **MCU (STM32U585)** | Sensör örnekleme ve filtreleme; pompa sürme; azami çalışma süresi; şamandıra ile donanımsal düşük seviye kilidi; akış doğrulama zamanlayıcısı; MPU heartbeat izleme; heartbeat kaybında güvenli bekleme | Deterministik zamanlama ve **Linux çökse bile pompanın güvenli kalması** |
| **MPU (Linux)** | Veri kaydı (SQLite/CSV); özellik çıkarımı; anomali tespiti; toprak nemi tahmini; karar politikası; su bütçesi; ürün uygunluk ve senaryo motoru; yerel web panosu | Python ekosistemi, yeterli bellek ve işlem gücü |
| **Bridge (RPC)** | MCU → MPU: ham ölçümler, olaylar, alarmlar. MPU → MCU: sulama izni ve doz | Arduino'nun resmi MCU–MPU haberleşme yolu |

**Kritik tasarım kararı:** Yapay zekâ pompayı doğrudan sürmez; yalnızca MCU'daki güvenlik denetçisine **istek** iletir. Denetçi isteği; depo seviyesi, azami süre, asgari bekleme aralığı ve günlük hacim tavanı kurallarına göre onaylar veya reddeder.

### 5.2 Karar akışı

```mermaid
flowchart TD
    A["Ölçüm - 60 sn'de bir, medyan filtreli"] --> B["Sensör sağlığı ve anomali kontrolü"]
    B -->|"İki sensör de sağlıklı"| C["Toprak nemi tahmini - 1, 3, 6 saat"]
    B -->|"Tek sensör şüpheli: karar sağlam sensöre göre"| C
    B -->|"İki sensör de şüpheli: sulama yok"| G["Güvenli Bekleme: model askıda, uyarı"]
    G -->|"İki sensör de 24 saatten uzun şüpheli"| Y["Yedek doz (Python isteği): 170 mL (1 mm), kayıtta işaretli"]
    C --> D["Politika: tahmin, ürün eşiği, bütçe hızı"]
    D -->|"Eşiğe uzak"| N["Normal / İzleme"]
    D -->|"Sulama gerekli"| E["Doz hesabı - bütçe tavanı içinde"]
    D -->|"Bütçe kritik"| K["Kritik Su: yalnızca öncelikli sulama"]
    E --> F["MCU güvenlik denetçisi"]
    K --> F
    Y --> F
    F -->|"Depo boş veya limit aşıldı"| L["Kilit ve alarm"]
    F -->|"Onay"| P["Pompa ON"]
    P --> Q["Akış ve depo düşüşü doğrulaması"]
    Q -->|"Akış yok / hacim tutarsız"| L
    Q -->|"Doğrulandı"| R["Sulama sonrası toprak tepkisi - 15 dk"]
    R -->|"Tepki yok"| G
    R -->|"Beklenen tepki"| S["Kayıt ve pano güncellemesi"]
    N --> S
```

---

## 6. Donanım

Aşağıdaki liste, iki yataklı çekirdek prototip içindir. Elektronik kalemler yarışmanın sağladığı 50 USD'lik çekle **Robotistan'dan** alınır. Kasa, toprak, tohum, depo ve hortum gibi kalemler yerel olarak karşılanır. Ürün adları, fiyatlar, pin planı ve hazırlık takvimi için bkz. **[docs/donanim-plani.md](docs/donanim-plani.md)**.

| Bileşen | Adet | Teknik rolü |
| :--- | :---: | :--- |
| **Arduino® UNO™ Q** (2 GB veya 4 GB) | 1 | MCU + MPU: sensör okuma, pompa kontrolü, Edge AI, pano |
| **Korozyona dayanıklı kapasitif toprak nem sensörü** (analog, v1.2) | 4 (+4 yedek) | Yatak başına iki derinlikte (kök bölgesi ≈ 5 cm, süzülme bölgesi ≈ 10 cm) toprak nemi. *İlk alınan 6 adet v2.0 (HW-390) sensörden 4'ü kararsız çıktığı için elendi, 2 sağlam v2.0 donanım tutarlılığı için deney dışı bırakıldı; 12 Aralık'ta 8 adet v1.2 sipariş edildi (4 özdeş sensör A/B deneyinde kullanılacak)* |
| **Sıcaklık / nem sensörü** (DHT22 modülü) | 1 (+1 yedek) | Ortam koşulları ve ET₀ hesabı; VPD (durum ekranında yalnızca bilgi, sulama kararına girmez; #103) |
| **Düşük debili akış sensörü** (YF-S401, 0,3–6 L/dk, Hall etkili) | 2 (+1 yedek) | Sulama sırasında gerçek su akışının ve hacminin ölçümü; depo hacmi de bundan hesaplanır |
| **Mini DC dalgıç pompa** (6 V, 120 L/sa) | 2 (+2 yedek) | Depoya daldırılmış, yatak başına sulama; 5 V hattan beslenir |
| **Opto-izoleli MOSFET sürücü** (LR7843) + flyback diyot (1N5819; *uygulamada eldeki 1N4007 kullanıldı, 7 Aralık 2026*) | 2 (+1 yedek) | Pompaların güvenli sürülmesi; kontrol tarafının güç hattından yalıtılması. Kart üç klemenslidir (−, LOAD, +): pompa + ile LOAD arasına bağlanır, kart pompanın eksi tarafını anahtarlar |
| **Şamandıra (float) anahtarı** (dik tip, Robotistan ürün kodu 18584) | 2 (+1 yedek) | Yazılımdan bağımsız, donanımsal düşük seviye kilidi. Su varken kontak kapalı olacak şekilde takılır: tel koparsa "su yok" okunur ve pompa kilitlenir |
| **5 V 2 A DC adaptör** | 1 | Yalnızca pompa hattı (10 Aralık 2026 kararı: akış sensörleri UNO Q 3,3 V'tan beslenir). UNO Q, USB-C şarj aletinden ayrı beslenir |
| **1000 µF 16 V elektrolitik kondansatör** | 2 | 5 V pompa hattında, MOSFET kartlarının yanında; pompa açılışındaki gerilim düşüşünün analog nem okumalarını bozmasını önler |
| **Kova, 12 L** (ışık geçirmeyen, kapaklı, litre işaretli) | 2 | Bütçeli su kaynağı |
| **Bitki yatağı kasası** (alınan: iç ölçü ≈ 47 × 36 cm, derinlik 25 cm, drenaj delikli), toprak (100 L perlitli, kasa başına 50 L), tohum | 2 | Test yatakları |
| **Sulama hattı** (4×6 mm silikon hortum, çekvalf, T-parça, delikli hortum) | 2 set | Kontrollü su uygulaması |
| Breadboard, pertinaks, klemens, jumper ve montaj kablosu, makaron | — | Deneme, kalıcı kurulum ve bağlantı *(10k/20k gerilim bölücü dirençler 10 Aralık 3,3 V YF-S401 kararıyla gerekmez oldu)* |
| Şeffaf kapaklı termoplastik buat (280 × 210 × 74 mm) | 1 | Elektronik kutusu (ilk plandaki saklama kabının yerine) |
| Toprak sıcaklık sensörü (DS18B20, su geçirmez) *(opsiyonel)* | 2 | Kapasitif sensörlerin sıcaklık düzeltmesi |
| Yük hücresi + HX711 *(opsiyonel)* | 2 | Depo ağırlığından bağımsız hacim çapraz doğrulaması |

**Sadeleştirme notu (20 Ekim 2026):** İlk plandaki ultrasonik seviye sensörleri (HC-SR04), ışık sensörü (TEMT6000), 12 V adaptör + LM2596 ve proje kutusu çıkarıldı. Depo hacmi zaten birincil ölçüm olan akış sensöründen hesaplanır, alt sınırı şamandıra korur. Güneş radyasyonu ve ET₀ Open-Meteo'dan alınır; internet yoksa sıcaklığa dayalı Hargreaves yöntemi kullanılır. Gerekçeler: [docs/donanim-plani.md §5](docs/donanim-plani.md#5-sadeleştirme-ve-gerekçeleri).

**Donanım tasarım notları**

- Islak ortamda çalışıldığı için tüm güç hatları **düşük gerilimli DC** (UNO Q ve sensörler için 5 V USB-C, yalnızca pompalar için ayrı 5 V adaptör) olarak tasarlanır. Şebeke gerilimi su hattından ayrı tutulur ve topraklı, kaçak akım korumalı priz kullanılır.
- Pompa motor yükü için flyback diyot (kartın + ve LOAD klemensleri arasında, çizgili ucu +'da) ve ayrı besleme hattı kullanılır. LR7843 MOSFET kartları opto-izoleli olduğundan ve YF-S401'ler UNO Q 3,3 V hattından beslendiğinden iki besleme arasında ortak GND gerekmez (tam galvanik yalıtım, 10 Aralık 2026 kararı; bkz. [docs/donanim-plani.md §6.2](docs/donanim-plani.md#62-kart-ağ-ve-tezgâh-konfigürasyon-kaydı-7-aralık-2026)).
- UNO Q'nun MCU tarafı 3,3 V mantıktadır ve A0–A5 ile dijital girişlere 3,3 V üstü uygulanmaz. 10 Aralık 2026 kalibrasyonunda YF-S401'lerin, 16 Aralık 2026 testinde ise yeni 8× v1.2 kapasitif nem sensörlerinin doğrudan UNO Q 3,3 V hattından çalıştığı doğrulandı (v1.2 çıkışı `0,91–2,15 V ≤ 3,3 V`); başlangıçta planlanan 10k/20k gerilim bölücülere gerek kalmadı.
- Kapasitif sensörler her yatak toprağı için **iki noktalı kalibrasyon** (kuru/doygun) ve gravimetrik kontrol ile kalibre edilir. Kart kenarları ve elektroniği nemden korunur.
- Kurulu hattın gerçek pompa debisi 10 Aralık 2026'da çekvalf takılıyken **0,40–0,41 L/dk** olarak ölçüldü (YF-S401'in 0,30–6 L/dk aralığının içinde); litre başına darbe katsayıları Sensör A için `1971 darbe/L`, Sensör B için `1896 darbe/L` bulundu. Akış doğruluğu E3 deneyinde tekrar kontrol edilecek.
- **Hacim doğrulamasında akış sensörü birincildir.** Depo hacmi akıştan hesaplanır, her dolumda kova işaretleriyle elle sıfırlanır; alt sınır kilidi şamandıradadır.
- Prototip balkonda (Adana) çalışır. Yağmur ölçülmeyen bir su girdisi olduğundan yataklar ve depolar yağmurdan korunur (saçak, şeffaf örtü veya mini sera; seçilen: iki kasanın üstüne gerilen yarı saydam sera naylonu); elektronik kutusu (şeffaf kapaklı buat) yağmur ve doğrudan güneş almayan yere konur.

---

## 7. Yazılım, Yapay Zekâ ve Karar Mekanizması

**Teknoloji yığını:** MCU tarafında Arduino C/C++ (Zephyr üzerinde Arduino çekirdeği); MPU tarafında Python 3.x (veri işleme, model, karar, pano); geliştirme ve dağıtım için Arduino App Lab; model tarafında scikit-learn tabanlı hafif modeller (gerekirse ONNX Runtime); yerel kayıt için SQLite/CSV; pano için hafif bir Python web çerçevesi.

### 7.1 Veri hattı

| Aşama | Ayrıntı |
| :--- | :--- |
| **Örnekleme (MCU)** | Her 60 saniyede bir; her sensör için 9 örneğin medyanı. Sulama sonrası 15 dakika boyunca 30 saniyede bir |
| **Aktarım** | Bridge (RPC) üzerinden MPU'ya ölçüm, olay ve alarm paketleri |
| **Özellik çıkarımı (MPU)** | 10 dakikalık pencereler; model ve politika her 10 dakikada bir çalışır |
| **Kayıt** | Her karar için: girdiler, tahmin, güven skoru, durum, doz, doğrulama sonucu ve gerekçe |

**Model girdileri**

| Grup | Özellikler |
| :--- | :--- |
| Toprak | Hacimsel nem (kök bölgesi ve süzülme bölgesi), 1 ve 3 saatlik değişim hızı, toprak sıcaklığı *(opsiyonel, DS18B20; v1'de yok)* |
| Ortam | Hava sıcaklığı, bağıl nem, VPD (türetilmiş), güneş radyasyonu ve ET₀ (Open-Meteo) |
| Sulama geçmişi | Son sulamadan geçen süre, son doz (mm), son 24 saatte toplam su |
| Zaman ve ürün | Günün saati (sin/cos), ekimden geçen gün, ürün profili |

### 7.2 Toprak nemi tahmin modeli

Model, yakın gelecekte toprak neminin nasıl seyredeceğini tahmin eder:

```text
Girdi  : son ölçümler + ortam + sulama geçmişi + zaman/ürün
Çıktı  : θ(t+1 sa), θ(t+3 sa), θ(t+6 sa)  →  "sulama olmazsa kuruma eğrisi"
Türev  : sulama eşiğine kalan süre (τ)
```

- **Aday modeller:** (1) kalıcılık / doğrusal ekstrapolasyon baz çizgisi, (2) Ridge / ARX, (3) gradyan artırma (ör. HistGradientBoosting), (4) küçük MLP.
- **Seçim ölçütü:** Zaman bazlı çapraz doğrulama (veri sızıntısını önlemek için rastgele değil, kronolojik ayırma). Ölçütler: 1/3/6 saat ufkunda MAE ve RMSE; karar açısından "eşiğe kalan süre" hatası.
- **Doz hesabı** yapay zekâya bırakılmaz; kök bölgesi su dengesi ile şeffaf biçimde yapılır:

```text
Doz (mm) = (θ_hedef − θ_şimdi) × Z_r        Z_r: etkin kök bölgesi derinliği (mm)
```

Sulama sonrası gözlenen toprak tepkisi, bu formüldeki etkinlik katsayısını (sızma/dağılım kayıplarını) çevrimiçi olarak kalibre eder.

### 7.3 Eğitim verisi ve dürüst raporlama

Kısa geliştirme süresi nedeniyle veri iki kaynaktan oluşur:

1. **Gerçek veri:** E2 (kuruma eğrisi) deneyleri ve deneme dönemi boyunca yataklardan toplanan ölçümler.
2. **Sentetik veri:** Kök bölgesi su dengesi simülatöründen üretilen veri; farklı hava koşulları, gürültü ve sensör arızaları içerir. Ön eğitim, veri artırma ve anomali enjeksiyonu için kullanılır.

```text
θ(t+1) = θ(t) + [ I(t) + P(t) − ETc(t) − D(t) ] / Z_r
I: sulama · P: yağış · ETc: bitki su tüketimi · D: derin sızma
```

**Kural:** Model performansı **yalnızca gerçek veriden ayrılmış test setinde** raporlanır. Sentetik verinin rolü ve sınırı Project Hub sayfasında açıkça belirtilir.

### 7.4 Sensör güvenilirliği ve anomali tespiti

Tek bir sensör değerine körü körüne güvenilmez. Sistem, klasik ve öğrenilmiş kontrolleri katmanlı kullanır:

| Kontrol | Yöntem | Yakalanan durum |
| :--- | :--- | :--- |
| Aralık | Kalibrasyon aralığı dışındaki değerler | Kopuk kablo, kısa devre |
| Değişim hızı | Saatlik en büyük fiziksel değişim sınırı | `%21 → %22 → %23 → %91 → %24` gibi sıçramalar |
| Donma (flatline) | Uzun süre birebir aynı değer | Takılı kalmış sensör |
| Çapraz tutarlılık | Kök bölgesi ve süzülme bölgesi sensörlerinin tepki sırası ve ilişkisi | Tek sensörün kayması |
| **Tahmin artığı** | Ölçüm ile model tahmini arasındaki fark, sağlam (robust) z-skor ile | Model beklentisine uymayan ölçümler |
| Sulama sonrası tepki | Sulamadan sonra 15 dakika içinde beklenen artış | Tıkanık hat, sensör temassızlığı |

Her sensör için **sağlık skoru** (0–1) üretilir. Skoru düşük olan sensörün verisi karar sürecine alınmaz. Yatak B'de tek nem sensörü şüpheliyse karar sağlam sensöre göre verilir; ikisi birden şüpheliyse sistem **Güvenli Bekleme** durumuna geçer (bkz. 7.5). Bu katmanların bir kısmı bilinçli olarak klasik sinyal işlemedir: basit, denetlenebilir kurallar ile öğrenilmiş artık analizi birlikte kullanılır. Tahmin artığı temelli kontrol, karşılaştırma amacıyla Isolation Forest ile de denenecektir.

### 7.5 Karar politikası ve su bütçesi

Politika, tahmini, ürün profilindeki eşikleri ve kalan bütçeyi birleştirir:

```text
bütçe_hızı (mm/gün) = kalan_bütçe (mm) / kalan_gün
```

Sulama; şu koşulların **tümü** sağlandığında istenir:

1. Tahmine göre toprak nemi, sulama eşiğine 3 saat içinde ulaşacaktır (veya ulaşmıştır).
2. Sensör sağlığı ve güven skoru yeterlidir.
3. Son 72 saatte verilen su + planlanan doz ≤ 1,5 × 3 × bütçe_hızı (72 saatlik kayan pencere).
4. Depo seviyesi güvenli aralıktadır.

> **20 Aralık 2026 kararı.** Deney bütçesini korumak için B’nin yedek dozu da toplam bütçeye ve 72 saatlik sınıra tabi olacak. Biri aşılacaksa istek gönderilmeyecek ve uyarı kaydedilecek. Zorunlu elle sulama deney sapması olarak kaydedilecek. Bu ön kontrol kodda var (PR #85, 21 Aralık 2026).

**Karar durumları**

| Durum | Koşul (özet) | Eylem |
| :--- | :--- | :--- |
| 🟢 **Normal** | Sulama eşiğine ≥ 12 saat var | İzle, kaydet |
| 🟡 **İzleme** | Eşiğe 3–12 saat var | Ölçüm ve tahmin sıklığını artır |
| 🔵 **Sulama** | Eşiğe ≤ 3 saat, güven yeterli, bütçe uygun | Doz hesapla, MCU denetçisine istek gönder |
| 🟠 **Kritik Su** | Bütçe hızı, beklenen su ihtiyacının %70'inin altında veya depo düşük | Yalnızca kritik eşik altında ve azaltılmış hedefle (kıt su sulaması) |
| ⚪ **Güvenli Bekleme** | Yatak B'de iki nem sensörü birden şüpheli veya güven düşük | Model askıya alınır, uyarı verilir. Tek sensör şüpheliyse bu duruma geçilmez, karar diğerine göre verilir. İki sensör birden şüpheliyse sulama yapılmaz; bu 24 saatten uzun sürerse Python, Yatak A'nın zamanlayıcı dozunu Yatak B'ye uygular; doz kayda "yedek doz" olarak girer ve sonuç raporunda işaretlenir. MCU kendi başına sulama yapmaz (28 Kasım 2026 kararı) |
| 🔴 **Kilit** | Depo boş, akış yok veya limit aşıldı | Pompa kapatılır, alarm; kullanıcı müdahalesi gerekir |

Eşikler ve katsayılar başlangıç değerleridir; E1–E3 deneylerinde kalibre edilir.

### 7.6 Karar güveni ve açıklanabilir pano

**Güven skoru** üç bileşenin çarpımıdır:

```text
güven = model_belirsizlik_skoru × min(sensör_sağlığı) × kapsam_skoru
```

- *Model belirsizliği:* Model topluluğunun (ensemble) veya kuantil tahminlerinin aralık genişliğinden.
- *Kapsam skoru:* Girdilerin eğitim dağılımı içinde olup olmadığı.
- Bu skor kalibre edilmiş bir olasılık **değildir**; test setinde güvenilirlik diyagramı ile kontrol edilir ve pano üzerinde "karar güveni" olarak sunulur.

Yerel web panosu, her kararı gerekçesiyle gösterir:

```text
🔵 SULAMA ÖNERİLDİ — Yatak B

Toprak nemi (üst / alt)   : %27 / %31 (ort. %29)   Sulama eşiği : %30
3 saat sonra tahmin      : %25                    Kritik eşik  : %22
Sıcaklık / Hava nemi     : 24 °C / %41            Hedef nem    : %33
Son sulama               : 31 saat önce           VPD          : yüksek
Önerilen doz             : 4,0 mm (0,68 L)   [ (%33 − %29) × Z_r 100 mm ]
Bütçe                    : 21,4 / 34 mm kaldı · bütçe hızı 1,6 mm/gün · hız normal
Depo seviyesi            : %68
Karar güveni             : %88
```

Yukarıdaki örnek hedeflenen panodur. E5'te (B2) bunun yerine kartta `python -m app.plan_status` komutu kullanılır: bekleyen öneri, nem, hava (VPD yalnızca bilgi olarak), son dökülen su ve kalan bütçe ([yazılım planı §3.6](docs/yazilim-plani.md), #103).

### 7.7 Ürün uygunluk ve senaryo motoru

Bu katman, bütçe mantığını "hangi ürün bu su ile ne kadar verim verir?" sorusuna genişletir. Yöntem, FAO'nun yayımlanmış su–verim ilişkisine (FAO Irrigation and Drainage Paper 33) dayanır:

```text
1 − Ya/Ym = Ky × (1 − ETa/ETm)
```

- **ETm:** Ürünün tam su ihtiyacı (referans buharlaşma × ürün katsayısı Kc; FAO-56 yöntemi ile). Referans buharlaşma FAO-56 (Penman-Monteith tabanlı) yaklaşıma dayanır; prototipte yerel sıcaklık/nem ölçümü ile Open-Meteo'nun radyasyon ve ET₀ verisinden hesaplanır. İnternet yoksa yalnızca sıcaklığa dayanan Hargreaves yöntemine (FAO-56) geçilir.
- **ETa:** Bütçenin karşılayabildiği gerçek su tüketimi (ETa ≤ ETm; bütçe fazlaysa ETa = ETm).
- **Ky:** Ürüne özgü verim tepkisi katsayısı.
- **Ya/Ym:** Göreli verim tahmini, uygunluk skoru olarak sunulur.

**Girdiler:** alan (m²), su bütçesi (L veya mm), sezon uzunluğu, ürün profilleri (Kc, Ky, ETm) ve yerel ölçümlerden buharlaşma tahmini. **Çıktı:** ürün başına göreli verim tahmini, kullanılmayan su ve bütçe riski.

**Örnek hesap** (ürün parametreleri varsayımsaldır; gerçek değerler FAO-56 / FAO-33 tablolarından alınacaktır). Örnek tarla: 1 dekar; normal bütçe 450 mm (= 450 m³/dekar):

| Ürün | ETm (mm) | Ky | Normal bütçe (450 mm) | %20 azalma (360 mm) | %40 azalma (270 mm) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Ürün A (yüksek su ihtiyacı) | 600 | 1,25 | %69 | %50 | %31 |
| Ürün B (orta) | 450 | 1,05 | %100 | %79 | %58 |
| Ürün C (düşük) | 300 | 0,90 | %100 | %100 | %91 |

Bütçe azaldıkça hiçbir ürünün göreli verim tahmini artmaz; sıralama ve kararlar ise değişir. Kullanıcı senaryo panelinde yalnızca su bütçesini değiştirerek **"Su miktarım azalırsa hangi kararlar değişir?"** sorusunu yanıtlar. Motor aynı zamanda mm biriminde çalıştığı için hem ≈ 0,17 m²'lik prototip yatağı hem de 1 dekarlık örnek tarla için çalıştırılabilir.

**Sınırlılıklar:** İlişki sezonluk ve yaklaşıktır; büyüme evrelerine göre değişen su duyarlılığı ve toprak/iklim farkları hesaba katılmaz. Skor bir **karar destek göstergesidir**, verim garantisi değildir. Motorun su kullanımı tahmini, E5 deneyinde ölçülen gerçek su kullanımıyla karşılaştırılarak doğrulanır.

---

## 8. Güvenlik ve Hata Yönetimi

Tasarımın amacı yalnızca doğru karar üretmek değil, **yanlış kararların fiziksel sonuçlarını sınırlamaktır.** Kritik kurallar MCU'da, yapay zekâdan bağımsız çalışır.

| Risk | Önlem | Katman |
| :--- | :--- | :---: |
| Sensör hatalı veri üretir | Katmanlı anomali kontrolü + sağlık skoru + Güvenli Bekleme | MPU |
| Sensör bağlantısı kopar | Aralık ve donma kontrolü, alarm; Yatak B'de karar sağlam sensörle sürer, iki sensör de arızalıysa sulama durur ve 24 saatten sonra Python yedek dozu uygular | MCU + MPU |
| Model düşük güvenli | Güven < eşik ise politika askıya alınır, kullanıcı uyarılır | MPU |
| Pompa çalışır ama su akmaz | Açılıştan sonra 3 sn içinde akış darbesi yoksa pompa durdurulur; art arda 2 başarısız denemede kilit | MCU |
| Hortum kaçağı / tıkanıklık | Verilen hacim / hedef hacim oranı 0,8–1,2 dışında ise uyarı; sulama sonrası toprak tepkisi yoksa uyarı | MCU + MPU |
| Depo boşalır | Şamandıra ile **donanımsal** kilit + yazılım eşiği (%10) | MCU (donanım) |
| Aşırı sulama | MCU, her pompa çalışmasında istenen süre sınırı (`max_run_s`) ile 60 sn'den küçük olanı uygular. Aynı yatakta pompa durduktan sonra en az 20 dk bekler. Yatak başına son 24 saatin kayan penceresinde tavan **3000 akış darbesi** (≈ 1,5 L; 10 Aralık 2026 akış kalibrasyonuyla geçici 9000'den güncellendi: Sensör A `1971`, Sensör B `1896 darbe/L`). Tavanı aşacak istek `DAILY_LIMIT` ile reddedilir. [Yazılım planı §4.4](docs/yazilim-plani.md#44-python--mcu) ve [§4.7](docs/yazilim-plani.md#47-donanım-tarafının-kararını-bekleyenler) | MCU |
| Kısa dönem su bütçesi aşılır | Python, son 72 saatte verilen suyu ve planlanan dozu mm cinsinden [su bütçesi kuralına](#75-karar-politikası-ve-su-bütçesi) göre değerlendirir. | MPU (Python) |
| MPU (Linux) donar veya çöker | Heartbeat 60 sn kaybolursa pompa kapanır; MCU güvenli beklemeye geçer ve heartbeat geri gelene kadar sulama yapmaz (26 Kasım 2026 kararı; gerekçe [yazılım planı](docs/yazilim-plani.md) §4.7) | MCU |
| İnternet kesilir | Ölçüm, karar, kayıt ve pano tamamen yerel çalışır | MPU |
| Elektrik kesintisi | Pompa açılışta varsayılan olarak KAPALI; bütçe durumu güç geldiğinde kalıcı kayıttan yüklenir | MCU + MPU |
| Model yetersiz kalır | Model, politikaya girmeden önce baz çizgisine karşı doğrulanır; yetersizse fizik/kural tabanlı politika kullanılır ve bu durum raporlanır | Süreç |
| Su/elektrik güvenliği | Yalnızca 5 V DC, topraklı ve kaçak akım korumalı priz, şebeke gerilimi su hattından ayrı | Donanım |

---

## 9. Doğrulama Metodolojisi ve Deney Tasarımı

Prototipin başarısı yalnızca model doğruluğuyla değil, **kararın fiziksel dünyada doğru uygulanması ve bitki/su sonucuyla** değerlendirilir.

**Model bitki seçimi.** Dar takvim aralığında (3–4 hafta; bu deneyde 29 Kasım – 6 Ocak, 38 gün, kış koşulları) tohumdan hasada tüm vejetatif ve yaprak gelişim evrelerini tamamlayabilen hızlı döngülü bir bitki seçilmiştir: roka (*Eruca vesicaria*). Turp seçeneği 23 Kasım 2026'da düşürüldü; tohum alındı.

**Karşılaştırmalı A/B düzeneği.**
- **Kontrol grubu (Yatak A):** Geleneksel tarımda yaygın kullanılan, sabit zaman aralıklı sulama (günde 340 mL; 29 Aralık'a kadar iki doz, 30 Aralık'tan itibaren tek doz).
- **Deney grubu (Yatak B):** Suİz dinamik bütçe optimizasyonu ve çift derinlikli tahminleme kontrolü.

**Fiziksel doğrulama zinciri.** Her sulama döngüsü üç aşamalı olarak teyit edilir:

```text
Pompa tetikleme → Akış darbesi (hacim) → Δ Toprak nemi tepkisi
```

Depo hacmi akış sensörünün saydığı hacimden hesaplanır ve her dolumda kova üzerindeki litre işaretleriyle elle doğrulanır. Depo alt sınırı şamandırayla donanımsal olarak korunur.

### 9.1 Deney seti

| Kod | Deney | Dönem | Amaç | Çıktı |
| :--- | :--- | :--- | :--- | :--- |
| **E1** | Sensör kalibrasyonu | 19 Aralık (tamamlandı) | İki noktalı (kuru/doygun) ve gravimetrik kalibrasyon | Kalibrasyon eğrileri, ölçüm belirsizliği (`app/settings.toml`, PR #70) |
| **E2** | Kuruma eğrisi (dry-down) | 20–25 Aralık (deneme dönemi) | Aynı yataklarda sulamalar arasında toprak neminin doğal azalışı; ET aralığının kalibrasyonu | Model eğitim verisi, gerçek ET aralığı |
| **E3** | Aktüatör ve güvenlik testleri | 20–24 Aralık (kısmi; B2 ile sonlandırıldı) | Kuru çalışma kilidi (`TANK_LOW`), akış yok (`NO_FLOW`), azami süre (`MAX_RUNTIME` 60 sn), parazit süzgeci doğrulandı; YF-S401 tutarsızlığı nedeniyle B2'ye geçildi | Saha test kaydı (`docs/donanim-plani.md §6.2`) |
| **E4** | Anomali enjeksiyonu | Dondurma öncesi / kartsız testler | Sensör sökme, sıçrama, donma, sentetik bozulma | Yakalama oranı, yanlış alarm sayısı |
| **E5** | A/B sulama deneyi (tam veri, B2) | 26 Aralık – 5 Ocak (11 gün hedefi) | Suİz kural önerisi (Yatak B) ile sabit zamanlayıcı önerisinin (Yatak A) mezürle elle ölçülü sulamayla karşılaştırılması (#103) | Kesin su kullanımı (mL/mm), nem kararlılığı, bitki gelişimi |
| **E6** | Senaryo motoru doğrulama | 7–10 Ocak | Senaryo motorunun tahmin ettiği su kullanımının E5'te ölçülenle karşılaştırılması | MAPE / sapma |

### 9.2 Tek ekim yaklaşımı

Tek ekim yapılır (karar: 23 Kasım 2026, [yazılım planı](docs/yazilim-plani.md) §1). Aynı bitkiler iki dönemden geçer:

- **Deneme dönemi (29 Kasım – 25 Aralık):** Ekim 29 Kasım 2026'da yapıldı. 7–10 Aralık'ta UNO Q ağ/Tailscale/Bridge PoC, tezgâh testleri, çekirdek doğrulaması ve akış kalibrasyonu; 14–16 Aralık'ta kalıcı buat/tesisat, MCU güvenlik sketch'i ve 8× v1.2 sensör testi; 19 Aralık'ta E1 gravimetrik kalibrasyon; 20 Aralık'ta M1 canlı veri doğrulaması tamamlandı. 21–24 Aralık'ta `measurement-only` (#83), pompa sırasında nem elemesi (#84), yedek doz bütçesi (#85), 200 µs akış filtresi (#93), günlük SQLite yedeği (#92) ve `keepalive` (#101) main'e alınıp karta yüklendi (`b3aadd0`). 23–24 Aralık saha testlerinde iki YF-S401 de düşük debide tutarsız kaldığından, 24→25 Aralık 9,8 saatlik 0 hatalı gece izlemesi sonrası **25 Aralık'ta B2 sadeleştirme kararı** alındı: pompalar, kovalar ve akış sensörleri kaldırılır, sulama sistemin önerisine göre mezürle elle yapılıp kaydedilir (#103). Bu dönemin verisi E5 sonuçlarına girmez.
- **Kod ve donanım dondurma (25–26 Aralık):** #103 (karar-destek + elle sulama kaydı) ve #108 (`app/settings.toml`: kesinleşen `23,4 mm` bütçe [#104] ve `%40` eşik [#105]) karta yüklenip 1 tam karar+kayıt provası yapıldıktan sonra kod etiketlenir (`v1.0-freeze`); UNO Q + Ada 2 (4× v1.2 nem + DHT22) sabit kalır.
- **A/B tam veri dönemi (26 Aralık – 5 Ocak, 11 gün hedefi — B2):** aynı bitkiler Yatak A'da sabit zamanlayıcı önerisiyle, Yatak B'de Suİz kural önerisiyle mezürden ölçülerek elle sulanır ve her doz UTC zaman damgasıyla kaydedilir (E5). Yayımlanacak sonuçlar yalnızca bu dönemin verisinden çıkar. Hasat 6 Ocak'ta, iki yatakta aynı gün yapılır; analiz ve yayın 7–10 Ocak'tadır.

> **İlk hafta sonu (26 Aralık 2026 kararı):** 26 Aralık öğleden sonra – 27 Aralık akşamı arasında sulayacak kimse olmadığı için Yatak A'nın bu iki günkü dört dozu (4 × 170 mL) iki doza toplanır: cumartesi 07:00 ve pazar 18:00'de 340'ar mL. Toplam su aynıdır; 28 Aralık'tan itibaren normal düzen sürer. Bu, sabit takvimden önceden planlanmış bir sapmadır ve sonuçlarda belirtilir. Aynı gün, E5 başlamadan Yatak A'nın sabah saati 08:00'den 07:00'ye alındı (akşam 18:00 aynı).

> **E5 başlangıç kaydı (26 Aralık 2026):** Elle sayımda Yatak A'da **111** (sıralar 18, 30, 23, 40), Yatak B'de **129** (32, 43, 31, 23) bitki var; B'de yaklaşık %16 daha fazla. Plandaki son seyreltme (iki yatakta eşit bitki) E5'ten önce yapılmadı. **Karar (26 Aralık 2026):** deney başladığı için seyreltme yapılmaz, yataklar bu sayılarla sürer. Fark sonuçlarda belirtilir; hasat hem yatak toplamı hem bitki başına verilir ve hasatta bitkiler yeniden sayılır. **Sapma:** Yatak B'nin nem sensörleri (`S7` 5 cm, `S8` 10 cm) E5 başladıktan sonra, 08:05–08:20 arasında yeniden konumlandırıldı. Okumalar 5 cm'de ≈ %82'den %100'e (E1 ölçeğinin üst sınırı), 10 cm'de ≈ %71'den %69'a geçti; öncesi ve sonrası doğrudan karşılaştırılmaz.
>
> **Yatak A'da günde tek doz (30 Aralık 2026 kararı):** 30 Aralık'tan itibaren Yatak A'nın günlük 340 mL'si (2 mm) iki doz yerine tek seferde, 18:00 ile gece yarısı arasında dökülür; son doz 5 Ocak akşamıdır. Gerekçe: 30 Aralık'ın 07:00 ve 18:00 dozları 2 saatlik gecikme sınırı içinde dökülemedi. Sınır bitkinin ihtiyacından değil yazılımdaki `grace_min` ayarından geliyordu; günlük toplamı korumak daha önemli görüldü. O günün 340 mL'si tek seferde döküldü ve 22:43'te kaydedildi. Dökülemeyen günün suyu ertesi güne eklenmez. Günlük miktar ve Yatak B'nin kuralı aynıdır. **Sapma:** bu değişiklik deney sürerken yapıldı ve sonuçlarda belirtilir.
>
> **Nem sensörlerinde ortak sapma (29–30 Aralık 2026):** Dört sensör 29 Aralık 11:57–12:30 ve 30 Aralık 10:15–10:30 civarında birlikte daha ıslak yöne saptı; 30 Aralık 17:15 civarında başlayan üçüncü sapma (yaklaşık 150–250 ham birim) saatlerce sürdü. İki yatakta aynı anda görüldüğü için gerçek ıslanma sayılmaz. Neden henüz bilinmiyor; ortak 3,3 V beslemesi ya da GND bağlantısı incelenecek. Bu süredeki nem değerleri ve Yatak B kararları sonuçlarda bu notla birlikte değerlendirilir.
>
> **Seranın önü açıldı (31 Aralık 2026):** Sera naylonunun önü 31 Aralık'ta yaklaşık 20:10'da açıldı ve sürekli açık kalacak; yalnızca yağmur girecekse ya da don bekleniyorsa kapatılır. Gerekçe: 30 ve 31 Aralık'ta öğlen sera içi sıcaklık 33,9 °C'ye çıktı. **Sapma:** bu değişiklik deney sürerken yapıldı; öncesi ve sonrasının sıcaklık ve nem verileri doğrudan karşılaştırılmaz, sonuçlarda belirtilir.

> **Takvim ve kapsam notu (25 Aralık 2026 — B2 sadeleştirmesi):** 23–24 Aralık saha testlerinde YF-S401 akış sensörlerinin düşük debide (`~0,14–0,21 L/dk`, alt sınır `0,30 L/dk`) ve `3,3 V`'ta tutarsız sayması (`NO_FLOW`), 5 V dönüşümü ve hidrolik yeniden kurulum için takvimde yeterli süre kalmaması nedeniyle E5 başlangıcı **26 Aralık – 5 Ocak (11 gün)** olarak güncellendi ve aktüasyon elle ölçülü sulamaya (**B2**) indirildi. 24→25 Aralık 9,8 saatlik gece izlemesi (1784 ölçüm, 0 kopma, 0 reset, otomatik CSV + SQLite yedeği) sensör ve yazılım hattının tam kararlı olduğunu gösterdi. 6 Ocak hasat, 7–10 Ocak sonuç yayını ve 17 Ocak yayın dönemi sonu sabit kaldı. Bu kapsam değişikliği ve nedenleri sonuçlarda açıkça raporlanacaktır.
>
> *Önceki takvim ve ara kararlar (iptal edildi):* 23 Kasım kararı (tek ekim, E5 17 Aralık – 5 Ocak, 20 gün); 14 Aralık revizyonu (v2.0→v1.2 sensör değişimiyle E5 21 Aralık – 5 Ocak, 16 gün); 21 Aralık taslağı (E5 24 Aralık – 5 Ocak, 13 gün, `1 kHz / N=4` akış filtresi adayı ve 23 Aralık 24 saat kararlılık testi); 23 Aralık revizyonu (`200 µs` seviye süresi filtresi `#88 / PR #93` ve 5 kısa kontrolle M2/E3, eski PR `#96`). 21–23 Aralık ara planları 23–24 Aralık saha testlerindeki akış sensörü tutarsızlığı nedeniyle 25 Aralık B2 kararıyla iptal edildi. Ödünleşimler: yedek ekim yoktur, A/B karşılaştırması bitkinin son 11 gününü kapsar ve bu sınırlılık sonuçlarda belirtilir.
>
> **Sensör ve E1 notu (16–19 Aralık 2026):** İlk alınan 6 adet v2.0 (HW-390) sensör 11–12 Aralık'ta elenip/deney dışı bırakıldıktan sonra 12 Aralık'ta sipariş edilen 8 adet **v1.2** kapasitif sensör 16 Aralık'ta teslim alındı ve `3,3 V` beslemeyle test edildi: **8/8 sağlam** (hava `2,13–2,15 V`, su `0,87–0,95 V`; `max 2,15 V ≤ 3,3 V`). En tutarlı 4 özdeş sensör seçilip kenarları 18 Aralık'ta oje ile yalıtıldı (`A0: S2`, `A1: S3`, `A2: S7`, `A3: S8`; 4 yedek kenarda). 19 Aralık'ta E1 gravimetrik kalibrasyonu tamamlandı (`S2: 2760/1860`, `S3: 2750/1830`, `S7: 2750/1850`, `S8: 2750/1850`; başlangıç eşiği `%40`) ve `app/settings.toml`'a işlendi (PR #70). Elde ayrıca dirençli tip sensörler vardır; toprakta paslandığı için deneyde kullanılmaz.

### 9.3 Ölçütler

**Teknik**
- Sensör kararlılığı (tekrarlı ölçüm standart sapması) ve kalibrasyon hatası
- Akış sensörü hacim doğruluğu (ölçülen hacim / mezürle ölçülen hacim)
- Güvenlik kilitlerinin güvenilirliği
- Anomali yakalama oranı ve yanlış alarm sayısı
- İnternet olmadan temel işlevlerin devamı

**Yapay zekâ / karar**
- 1, 3 ve 6 saat ufkunda MAE ve RMSE; baz çizgisine göre iyileşme
- Sulama eşiğine kalan süre (τ) tahmin hatası
- Güven skorunun güvenilirlik diyagramı ile kontrolü
- Gölge modda model kararı ile uygulanan karar arasındaki uyum

**Sistem ve bitki (E5)**
- Toplam uygulanan su (L ve mm) ve sulama olayı sayısı
- Hedef nem aralığında kalma oranı, su stresi süresi (saat)
- Sulama olaylarının fiziksel doğrulanma oranı
- Biyokütle artışı (hasatta taze ağırlık, yatak toplamı ve bitki başına; mümkünse kuru ağırlık), çıkan fide sayısı ve **su kullanım verimliliği (WUE, g biyokütle / L su)**. Tohumlar sayılmadan serpildiği için (29 Kasım 2026) çimlenme oranı yalnızca yaklaşık verilir

### 9.4 Hedef ölçütleri

Aşağıdaki değerler **tasarım hedefleridir**; sonuçlar hedefin altında kalsa da olduğu gibi raporlanacaktır.

| Alan | Hedef |
| :--- | :--- |
| Kuru çalışma kilidi, akış yok alarmı, heartbeat kaybı | Her biri için 10 denemede 10 doğru tepki |
| Anomali enjeksiyonu (sıçrama, donma, kopma) | Yakalama ≥ %90; yanlış alarm ≤ günde 1 |
| 3 saat ufkunda nem tahmini | Baz çizgisine göre MAE'de anlamlı iyileşme (hedef ≥ %15) |
| Sulama olaylarının doğrulanması | Uygulanan olayların ≥ %95'i akış ve tepki ile doğrulanmış |
| **Hipotez H1 (E5)** | Suİz, ayarlanmış zamanlayıcıya kıyasla **daha az su** ile **eşdeğer bitki gelişimi** sağlar (WUE ↑) |

### 9.5 Raporlama ilkeleri

- Ham veri, kod ve deney protokolleri açık paylaşılır.
- Model başarısı yalnızca gerçek veriden ayrılmış test setinde raporlanır; sentetik verinin rolü belirtilir.
- Yatak sayısı sınırlı olduğundan sonuçlar için istatistiksel anlamlılık iddia edilmez (bkz. [4.5](#45-ölçeğin-sınırlılıkları)).
- Beklenmeyen veya olumsuz sonuçlar da nedenleriyle birlikte yayımlanır.

---

## 10. Beklenen Çıktılar

1. **Donanım destekli çalışan prototip:** Yapay zekâ yazılımından bağımsız donanımsal emniyet katmanına (taşma ve kuru çalışma koruması) sahip, kapalı döngü sulama ünitesi.
2. **Deneysel karşılaştırma raporu:** Aynı biyokütle gelişimine ulaşmak için tüketilen su miktarının Suİz ile klasik yöntem arasındaki farkını (tasarruf yüzdesi) gösteren şeffaf veri seti. Sonuçlar olumlu ya da olumsuz olduğu gibi raporlanır.
3. **Yerel karar ve senaryo panosu:** Her sulama veya erteleme kararının gerekçesini, güven skorunu ve olası bütçe kesintisi senaryolarının yansımalarını gösteren, internet gerektirmeyen yerel arayüz.
4. **Açık kaynak proje paketi:** Devre şemaları, malzeme listesi (BOM), kaynak kodlar, sentetik simülatör betiği ve deney video kaydı; GitHub, Arduino Project Hub ve maker.robotistan.com üzerinde yayın.

---

## 11. Proje Geliştirme Takvimi ve Kilometre Taşları

25 Aralık 2026 B2 sadeleştirmesiyle E5 A/B tam veri dönemi **26 Aralık – 5 Ocak (11 gün)** olarak güncellendi. Ekip takvimine göre yayın dönemi **17 Ocak 2027**'ye kadardır ([organizatörün genel sayfasında](https://maker.robotistan.com/uno-q/) 15 Ocak görünür); sonuçlu yayın hedefimiz **7–10 Ocak**. Tek ekim ve B2 kararının gerekçesi için §9.2'ye bakın.

### Fazlar

| Dönem | Faz | Temel görevler ve çıktılar |
| :--- | :--- | :--- |
| **Eylül – 8 Kasım** | **Hazırlık (plan gerisinde kalındı)** | Tasarım, donanım planı ve Robotistan siparişi |
| **9 Kasım – 20 Aralık** | **Kurulum ve gerçek veri hattı (Faz 0–1)** | Lehim, parça testleri, UNO Q ve Bridge PoC (7 Aralık), çekirdek (9 Aralık), akış kalibrasyonu (10 Aralık), ekim (29 Kasım), tesisat/buat ve MCU güvenlik sketch'i (14–15 Aralık), 8× v1.2 teslimi (16 Aralık), E1 (19 Aralık), M1 gerçek veri SQLite'ta (20 Aralık) |
| **20 – 25 Aralık** | **Saha testleri, kararlılık ve B2 geçişi (Faz 2)** | Güvenlik/yedekleme/`keepalive` PR'ları (`#82–#102`), 23–24 Aralık saha testleri, 24→25 Aralık 9,8 saatlik gece izlemesi (1784 ölçüm, 0 hata) ve 25 Aralık **B2 sadeleştirme kararı** (#103, #104, #105) |
| **26 Aralık – 5 Ocak** | **A/B tam veri (Faz 4, E5 — B2)** | Aynı bitkiler; Suİz kural önerisi (B) ile sabit zamanlayıcı önerisinin (A) mezürle elle ölçülü sulamayla karşılaştırılması (**11 gün**); dokümantasyon ve video paralel yürür. Hasat 6 Ocak |
| **7 – 17 Ocak** | **Analiz ve yayın (Faz 5)** | E6, grafikler; 7–10 Ocak'ta GitHub, Arduino Project Hub ve maker.robotistan.com'da sonuçlu yayın; yayın dönemi 17 Ocak'ta biter |

```mermaid
gantt
    title Suİz Geliştirme Takvimi (25 Aralık 2026 revizyonu — B2)
    dateFormat  YYYY-MM-DD
    axisFormat  %d %b

    section Yarışma aşamaları
    Proje geliştirme dönemi                 :a3, 2026-10-15, 2026-12-30
    Ekip yayın dönemi                       :a4, 2026-12-30, 2027-01-17

    section Kurulum ve deneme
    Lehim, parça testleri, Bridge           :d1, 2026-11-09, 2026-12-07
    Ekim (yapıldı: 29 Kasım)                :milestone, m0, 2026-11-29, 0d
    Tesisat, E1, M1 canlı veri              :d2, 2026-12-14, 2026-12-20
    Saha testleri, gece izlemesi, B2 geçişi :d3, 2026-12-21, 2026-12-25
    Kod dondurma (B2)                       :milestone, m3, 2026-12-26, 0d

    section A/B tam veri
    E5 A/B (B2, aynı bitkiler, 11 gün)      :e1, 2026-12-26, 2027-01-05
    Dokümantasyon ve video                  :e2, 2026-12-26, 2027-01-05
    Hasat                                   :milestone, m5, 2027-01-06, 0d

    section Yayın
    Analiz, E6 ve sonuçların yayını         :p1, 2027-01-07, 2027-01-10
    Yayın döneminin sonu                    :milestone, m6, 2027-01-17, 0d
```

### Kilometre taşları

| Kod | Tarih | Çıkış ölçütü |
| :--- | :--- | :--- |
| **M0** | 7 Aralık (tamamlandı) | UNO Q ağda (`berceste`), Tailscale kuruldu, App Lab ve Bridge PoC geçti (CPython 3.13.18) |
| **M1** | 20 Aralık (tamamlandı) | 4× v1.2 nem + DHT22 MCU'dan okunuyor, SQLite + günlük CSV + günlük SQLite yedeği çalışıyor; 24→25 Aralık 9,8 saat gece izlemesi 0 hatayla geçti |
| **M2 (MVP — B2)** | 25–26 Aralık (hedef, #103) | Karar-destek modu (Yatak A zamanlayıcı önerisi, Yatak B Suİz kural önerisi) ve elle ölçülü sulama kaydı (`record_watering`) kartta uçtan uca doğrulanır |
| **M3** | Analiz dönemi / paralel | Model v1 (tahmin + anomali) gerçek test setinde baz çizgisine karşı raporlandı; pano / senaryo motoru |
| **M4** | 26 Aralık (hedef) | B2 kodu ve donanımı (UNO Q + Ada 2) donduruldu; A/B tam veri (E5) 26 Aralık'ta başlar |
| **M5** | 5 Ocak | A/B ölçümleri tamamlandı; hasat 6 Ocak |
| **M6** | 7–10 Ocak | Proje ve sonuçlar GitHub, Arduino Project Hub ve maker.robotistan.com'da yayında |

### Takvim ilkeleri

1. **Dondurma tarihi 20 Aralık'tır** *(14 Aralık 2026 revizyonu; eski hedef 16 Aralık idi)*. Sonrasında yalnızca güvenlik hataları düzeltilir; böylece A/B verisi baştan sona aynı sistemle toplanır. Kurulum gecikirse dondurma kayar ve A/B dönemi kısalır.
2. **Dokümantasyon deneyle paralel yürür.** Proje metni, devre şeması, kod açıklamaları ve video A/B dönemi sürerken hazırlanır; deney bittiğinde (5 Ocak) yalnızca sonuçlar eklenir.
3. **Yayın penceresi etkileşim içindir.** Ekip yayın takvimi 30 Aralık – 17 Ocak arasını kapsar. Deney 5 Ocak'ta bittiği için sonuçlu yayın 7–10 Ocak'ta yapılır; etkileşim için kalan süre kısadır ve bu bilinen bir ödünleşimdir.
4. **Kapsam kesme sırası** (gecikme halinde): Yatak C → yük hücresi → Isolation Forest karşılaştırması → E6. Kapalı döngü (MVP), güvenlik katmanı ve E5 deneyi asla kesilmez.

---

## 12. Riskler ve Yedek Planlar

| Risk | Olasılık / etki | Önlem ve yedek plan |
| :--- | :---: | :--- |
| **Kart geç teslim edilir** | Orta / Yüksek | Hazırlık dönemindeki simülatör ve veri hattı karttan bağımsızdır. Gerekirse sensör ve pompa katmanı eldeki bir Arduino ile prototiplenir, MPU tarafı bilgisayarda çalıştırılır; kart geldiğinde taşınır |
| **Gerçek veri yetersiz kalır** | Orta / Orta | Sentetik veri ile ön eğitim; fizik tabanlı özellikler; model baz çizgisini geçemezse fizik/kural tabanlı politika kullanılır ve bu durum raporlanır |
| **Bitki gelişmez / kış ışığı yetersiz** | Orta / Yüksek | LED bitki lambası; yedek ekim yok: yatak başına fazla tohum ekilip sonra seyreltilir; roka çimlenmezse yedek olarak tere |
| **Sensör kayması ve kalibrasyon hatası** | Yüksek / Orta | İki noktalı + gravimetrik kalibrasyon; haftalık kontrol; iki derinlikte çapraz doğrulama; sıcaklık düzeltmesi |
| **Akış sensörü düşük debide hatalı** | Orta / Orta | Düşük debiye uygun sensör; E3'te debi doğrulaması; her dolumda kova işaretleriyle elle hacim kontrolü ve isteğe bağlı yük hücresi ile çapraz kontrol |
| **Bütçe/zaman aşımı** | Orta / Orta | Kapsam kesme sırası (Bölüm 11); MVP'nin M2'de tamamlanması |
| **Wi-Fi/bağlantı sorunu** | Düşük / Düşük | Tüm işlevler yerel; pano yerel ağ üzerinden erişilir. Open-Meteo'ya ulaşılamazsa ET₀ yerel sıcaklıkla (Hargreaves) hesaplanır |
| **Elektrik/su güvenliği** | Düşük / Yüksek | 5 V DC, kaçak akım korumalı priz, su hattından ayrı kablolama |
| **Sonuçlar hipotezi desteklemez** | Orta / Düşük | Sonuçlar olduğu gibi raporlanır; neden analizi yapılır (gölge mod ve kayıtlar bunu mümkün kılar) |

---

## 13. Sosyal ve Çevresel Etki

Suİz'in hedefi, tarımsal su kullanımının **veriye dayalı ve doğrulanabilir** biçimde yönetilmesine düşük maliyetli, yerel çalışan bir araç sunmaktır.

- **Su kullanım verimliliği:** Sabit takvim veya tek eşik yerine gerçek tüketime göre sulama, gereksiz suyu azaltmayı hedefler. Sağlanan tasarruf miktarı önceden iddia edilmez; **E5 deneyi sonuçlarıyla raporlanır.**
- **Kıtlık dönemlerine hazırlık:** Bütçe hızı ve senaryo motoru, üreticiye "su azalırsa ne olur?" sorusunu ekimden önce sorma imkânı verir.
- **Bağlantıdan bağımsızlık:** Temel işlevlerin cihaz üzerinde çalışması, bağlantının zayıf olduğu kırsal alanlar için uygundur.
- **Erişilebilirlik:** Sensörler ve pompa, yaygın ve düşük maliyetli bileşenlerden oluşur; tasarım ve kod açık paylaşılacağı için küçük üreticiler, seralar, ev bahçeleri, okul ve topluluk bahçeleri tarafından uyarlanabilir.
- **Eğitsel değer:** Açıklanabilir karar ekranı, kullanıcının sulama mantığını öğrenmesini de sağlar.

**Ölçeklenebilirlik yolu:** Çok bölgeli (multi-zone) yapı, uzun menzilli haberleşme (ör. LoRa) ve güneş enerjisi ile beslenen saha düğümleri, çekirdek sistem doğrulandıktan sonra değerlendirilecek geliştirmelerdir.

### Gelecek çalışmalar

Çekirdek döngü doğrulandıktan sonra:

- Büyüme evrelerine duyarlı su-verim modeli
- Bitki görüntülerinden stres analizi (UNO Q'nun kamera desteğiyle)
- Bölgesel iklim/yağış tahmini entegrasyonu (bağlantı olduğunda isteğe bağlı)
- Uzun dönemli su tüketimi tahmini ve çevrimiçi model güncelleme
- Birden fazla bölgenin / tarlanın birlikte yönetimi
- Ekonomik verilerin ürün uygunluk skoruna eklenmesi

---

## 14. Depo Yapısı, Durum ve Lisans

### Depo yapısı (güncel + planlanan)

```text
suiz/
├── uno-q-app/           # kartta çalışan App Lab uygulaması (28 Kasım 2026 kararı)
│   ├── sketch/          #   MCU (STM32U585): sketch.ino (PR #61)
│   └── python/          #   ince giriş: main.py (app.runtime'ı başlatır)
├── app/                 # MPU (Linux, Python)
│   ├── ingest/          #   contract.py, mock_adapter.py, bridge_adapter.py, calibration.py
│   ├── storage/         #   measurement.py, sqlite.py, commands.py, decisions.py, events.py, export_csv.py, backup.py
│   ├── control/         #   commands.py, heartbeat.py
│   ├── quality/         #   checks.py (st=1 ve pump_on=1; ek kontroller #64)
│   ├── policy/          #   budget.py, timer.py, rules.py, loop.py
│   ├── runtime.py       #   Bridge, heartbeat, karar döngüsü ve gece CSV giriş noktası
│   ├── settings.toml    #   yatak, akış/debi, zamanlayıcı, bütçe ve E1 kalibrasyonu
│   ├── settings.py      #   settings.toml okuyucu ve doğrulayıcı
│   ├── models/          #   (planlanan) tahmin ve anomali modelleri
│   ├── crops/           #   (planlanan) ürün profilleri (Kc, Ky, eşikler) - YAML
│   ├── scenario/        #   (planlanan) ürün uygunluk ve what-if motoru
│   └── dashboard/       #   (planlanan) yerel web panosu
├── scripts/deploy.sh    # kartta Python tarafını (app/ + main.py) günceller
├── simulation/          # mock_sensors.py (fizik tabanlı simülatör planlanan)
├── docs/                # proje sitesi (index.html, sema/buat.html + eski sema/index.html arşiv), donanim-plani.md, yazilim-plani.md
├── tools/baglanti-semasi/ # yeni buat-gercek-yerlesim.html (ana as-built) ve eski gen2.py/PDF arşivi
└── tests/               # kartsız pytest testleri (CI: Python 3.13 ve 3.14)
```

### İlerleme

- [x] Proje tasarımı ve kapsam tanımı
- [x] Yarışma başvurusu (son tarih: 1 Ekim 2026)
- [x] M0 – UNO Q kurulumu (7 Aralık 2026: `berceste`, Tailscale, Bridge PoC)
- [x] M1 – Sensörler ve kalibrasyon *(20 Aralık 2026: DHT22 + hortum delikleri + 2 bozuk jumper değişimi + `deploy.sh` + `suiz.sqlite` canlı veri + `TANK_LOW` + `4 L` ile iki hatta `tank=1` doğrulandı; `YF-S401 A` temizlik/değişimi M2 içinde, #27)*
- [ ] M2 – Kural tabanlı MVP *(yazılım PR #60–#70 merge edildi; `1 kHz / N=8` EMI filtresi geçici testte doğrulandı. Kalan: Kova A su değişimi + `YF-S401 A`, B hattı `≈ 0,135 L/dk` debisi, filtre/`settings.toml` PR'ı ve final M2/E3 testi, #27/#34/#71/#72)*
- [ ] M3 – Model v1, pano ve senaryo motoru
- [ ] M4 – Kod dondurma (20 Aralık) ve A/B tam veri başlangıcı
- [ ] M5 – Deney ölçümleri
- [ ] M6 – GitHub / Project Hub / maker.robotistan.com yayını

> Günlük ilerleme ve görev durumu GitHub issue'larında tutulur; bu liste kilometre taşı düzeyindedir.

### Ekip rolleri

| Rol | Sorumluluk |
| :--- | :--- |
| Donanım ve gömülü yazılım | MCU yazılımı, devre, güvenlik denetçisi, kalibrasyon |
| Veri ve yapay zekâ | Simülatör, model eğitimi, anomali tespiti, doğrulama |
| Yazılım ve arayüz | Karar politikası, senaryo motoru, pano |
| Deney ve dokümantasyon | Bitki yatakları, deney protokolü, ölçüm, Project Hub içeriği, video |

*Roller ekip büyüklüğüne göre birleştirilebilir. Ekip üyeleri yarışma başvuru formunda belirtilmiştir.*

### Lisans

Kaynak kod: **MIT** · Dokümantasyon ve veri: **CC BY 4.0** *(ekip onayına göre güncellenebilir).*

---

## 15. Kaynaklar

1. Allen, R. G., Pereira, L. S., Raes, D., Smith, M. (1998). *Crop evapotranspiration – Guidelines for computing crop water requirements.* FAO Irrigation and Drainage Paper No. 56.
2. Doorenbos, J., Kassam, A. H. (1979). *Yield response to water.* FAO Irrigation and Drainage Paper No. 33.
3. FAO AQUASTAT – Tarımda su kullanımı verileri.
4. Arduino® UNO™ Q dokümantasyonu ve Arduino App Lab – docs.arduino.cc
5. Arduino Project Hub – projecthub.arduino.cc

---

<div align="center">

**Suİz: Sadece ne zaman sulayacağını değil, sınırlı suyla nasıl daha bilinçli karar verileceğini de düşünür.**

</div>
