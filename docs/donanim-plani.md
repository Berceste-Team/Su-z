# Suİz — Donanım Temin ve Hazırlık Planı


> 20 Aralık 2026 · Ekip, yayın döneminin bitişini 17 Ocak 2027 olarak güncelledi. Düşük debiyi artırmak için iki kovanın masa üstünde denenmesi planlandı. En dolu su yüzeyi en alçak damlatma deliğinin altında kalmalı. Hedef her hat için 0,50–0,70 L/dk. YF-S401 için satıcının alt sınırı 5 V olduğundan 3,3 V beslemeden 5 V’a geçilecek. D2/D3 girişleri için 3,3 V sinyal dönüşümü gerekiyor. Önce eldeki 6 × 10 kΩ ve 4 × 20 kΩ dirençle iki bağımsız kanal denenecek. Amaç yeni parça almadan sinyal seviyesini uyarlamak. Pompa paraziti altında doğrulama bekleniyor. [Şema](sema/plan.svg) · [Sensör](https://www.robotistan.com/yfs401-akis-sensoru-3mm) · [UNO Q](https://docs.arduino.cc/tutorials/uno-q/power-specification/)
>
> **W15 deneme devresi** · Her kanalda sarı uçtan sensörün 5 V hattına iki paralel 10 kΩ, sarı uçtan ölçüm noktasına 20 kΩ, oradan UNO_GND’ye seri 20 kΩ + 10 kΩ bağlanır. A ölçüm noktası D2, B ölçüm noktası D3 içindir. İki sarı uç birbirinden ayrı kalır.
>
> 5,00 V ve nominal dirençlerle açık kolektörlü çıkışta yalnızca harici 5 kΩ çekme direnci varsa HIGH ≈ 2,73 V, dahili 10 kΩ da varsa ≈ 2,81 V, etkin 5 V sürüşte ≈ 3,00 V hesaplanır. Bunlar ölçüm değildir. Sensörün çıkış yapısı, toleranslar ve besleme sapması sonucu değiştirir. [UNO Q](https://docs.arduino.cc/tutorials/uno-q/power-specification/) girişleri 3,3 V mantıktadır. 3,6 V mutlak sınırdır. D2/D3 için dahili çekme kapalı olmalıdır.
>
> İki besleme kesikken kablola. D2/D3 ayrıyken sensör beslemesini yükte ve iki çıkışın sabit LOW/HIGH seviyelerini ölç. 5 V sinyali doğrudan karta verme. Multimetre kısa parazitleri göstermez. Seviyeler doğrulanmadan girişleri bağlama. Ardından pompa çalışırken mezür ve pasif kanal sayımıyla doğrula.
>
> Yaklaşık 4 L’de iki kovada da ekler yüzeyin üstünde kaldı. Bu gözlem yalnızca mevcut sabitleme için geçerli.
>
> Deney bütçesini korumak için B’nin yedek dozu da toplam bütçeye ve 72 saatlik sınıra tabi olacak. Biri aşılacaksa istek gönderilmeyecek ve uyarı kaydedilecek. Zorunlu elle sulama deney sapması olarak kaydedilecek. Bu ön kontrol kodda var (PR #85, 21 Aralık 2026).
> **Kaynak:** Projenin güncel bilgisi [proje sitesinde](https://berceste-team.github.io/Su-z/) tutulur; bu belge donanım ve tesisatın ayrıntılı kaydıdır ve siteyle aynı karar ve tarihleri içerir. Görevler [GitHub issue'larında](https://github.com/Berceste-Team/Su-z/issues) tutulur (bkz. [AGENTS.md](../AGENTS.md)).
>
> Hazırlayan: donanım ve tesisat sorumlusu · İlk sürüm: 17 Ekim 2026 · Sadeleştirilmiş sürüm: 20 Ekim 2026
> Fiyatlar 20.10.2026'da robotistan.com ve direnc.net ürün sayfalarında görülen KDV dahil liste fiyatlarıdır. Stok durumu aynı gün ürün sayfalarından tek tek kontrol edildi. Sipariş öncesi sepette tekrar bakılmalıdır.

## 1. Kapsam ve varsayımlar

| Konu | Karar |
| :--- | :--- |
| **Hazırlık süresi** | Kurulum ve kural tabanlı sulama için 9 Kasım – 18 Aralık 2026; kod ve donanım dondurma **20 Aralık** (14 Aralık 2026 revizyonu: M1+M2+E3 18 Aralık, M4 20 Aralık, E5 A/B **21 Aralık – 5 Ocak, 16 gün**). Tek ekim (23 Kasım 2026 kararı); A/B dahil toplam süre 17 Ocak 2027'ye kadar; güncel takvim proje sitesinde ve README §11'dedir |
| **Konum** | Adana, balkon |
| **Temin kuralı** | Elektronik kalemlerin tamamı Robotistan'dan alınır. Tek istisna kapasitif toprak nem sensörüdür (Robotistan'da yok, bkz. [Bölüm 3](#3-robotistan-dışı-kalemler)); aynı siparişe header ve kondansatör de eklendi |
| **Bütçe** | 50 USD Robotistan hediye çeki. Çeki aşan kısım ve kargo eşiği ekip tarafından karşılanır |
| **Deneyim** | Ekip ilk kez tesisat ve devre kuruyor. Bu yüzden kritik her kalemden **en az bir yedek** alınır; deneme için breadboard, kalıcı kurulum için pertinaks ve lehim malzemesi listeye eklenmiştir |
| **Sadeleştirme** | İlk plana göre 6 kalem çıkarıldı (bkz. [Bölüm 5](#5-sadeleştirme-ve-gerekçeleri)). Başvurunun çekirdek iddiaları (A/B deneyi, iki derinlikte kapasitif ölçüm, akışla doğrulanan sulama, MCU'da donanımsal emniyet) aynen korunur |

## 2. Robotistan sipariş listesi

Tüm kalemler 20.10.2026'da **stokta**, sipariş **teslim alındı** (Kasım 2026). Fiyatlar KDV dahildir.

### 2.1 Çekirdek elektronik

| # | Ürün (Robotistan adı) | Kullanılan | Alınacak | Birim (TL) | Toplam (TL) | Rolü / not |
| :-: | :--- | :-: | :-: | --: | --: | :--- |
| 1 | [Su Akış Sensörü YF-S401 Debimetre 0.3-6L/Min 3.5mm - Beyaz](https://www.robotistan.com/yfs401-akis-sensoru-3mm) | 2 | **3** | 226,33 | 678,99 | Yatak başına akış ve hacim. Depo hacmi de bundan hesaplanır. Üç tel 3'lü dişi JST konnektörle biter (sarı sinyal, siyah GND, kırmızı VCC); erkek jumper doğrudan girer. *10 Aralık 2026: UNO Q 3,3 V'tan doğrudan beslenir (dirençsiz, bkz. §6.2)* |
| 2 | [Mini Dalgıç Su Pompası 6V 120 Litre/Saat](https://www.robotistan.com/mini-dalgic-pompa-6v-120-litresaat) | 2 | **4** | 50,09 | 200,36 | 2,5–6 V, 130–220 mA. Giriş 4,7 mm, çıkış 7,5 mm. 5 V ile doğrudan çalışır. Tek siyah kılıfta ince kırmızı ve siyah tel; uçlar soyulup klemense sıkılır |
| 3 | [LR7843 MOSFET Sürücü Kartı](https://www.robotistan.com/lr7843-mosfet-kontrol-modulu) | 2 | **3** | 48,89 | 146,67 | Optokuplörlü, 3,3–5 V sinyalle tetiklenir *(7 Aralık 2026: 3,3 V ile yük altında doğrulandı, bkz. §6.2)*. Lehimsiz gelir; üç klemensli: −, LOAD, + (bkz. §6.1) |
| 4 | Şamandıra, dik tip (Robotistan ürün kodu 18584) | 2 | **3** | 145,45 | 436,35 | Şamandıra: MCU yazılımıyla düşük seviye denetimi. Dik tip, iki sarı tel, polarite yok; kovanın iç duvarına sarkıtılan şeride takılır (bkz. §6.1). Fiyat ilk plandaki üründen (ZP7510) kalmadır; 18584 için doğrulanmadı |
| 5 | [DHT22 Dijital Sıcaklık ve Nem Sensörü Modülü](https://www.robotistan.com/dht22-sicaklik-nem-sensoru-modulu) | 1 | **2** | 105,62 | 211,24 | Modül tipi (3,3–5 V). Ortam sıcaklık/nem ve ET₀ hesabı; VPD yalnızca bilgi (#103) |
| 6 | [5V 2A DC Adaptör 5.5mm x 2.1mm - 1 Metre Kablo](https://www.robotistan.com/5v-2a-dc-adaptor-55mm-x-21mm-1-metre-kablo) | 1 | **1** | 142,44 | 142,44 | Yalnızca pompa hattı *(10 Aralık 2026: YF-S401 UNO Q 3,3 V'tan beslenir)*. UNO Q ayrı beslenir (bkz. §6) |
| 7 | [Klemens Girişli DC Barrel Jack](https://www.robotistan.com/klemens-girisli-dc-barrel-jack-dc-barrel-to-wire-jack) | 1 | **2** | 9,66 | 19,32 | Adaptör girişi olarak alındı, ama gelen parça erkek fişli çıktı ve adaptöre takılamıyor. 21 Kasım 2026: adaptörün fişi kesildi, iki tel klemensle bağlandı; bu parça kullanılmıyor (fişi geri takmak için saklanıyor) |
| 8 | [1N5819 Diyot](https://www.robotistan.com/1n5819-diyot) | 2 | **10** | 2,96 | 29,60 | Pompa flyback koruması. *7 Aralık 2026: elde bulunan 1N4007 aksiyel diyotlar kullanıldı (5 V ~220 mA pompa için yeterli).* |
| 9 | [1/4 W 10K Direnç Paketi](https://www.robotistan.com/14w-10k-direnc-paketi-10-adet) | 0 | **20** | 0,24 | 4,80 | İlk planda akış bölücüsü içindi; *10 Aralık 2026 3,3 V doğrudan besleme kararıyla kullanılmıyor* |
| 10 | [1/4 W 20K Direnç Paketi](https://www.robotistan.com/14w-20k-direnc-paketi-10-adet) | 0 | **20** | 0,24 | 4,80 | İlk planda bölücü alt direnciydi; *10 Aralık 2026 kararıyla kullanılmıyor* |
| | **Çekirdek toplam** | | | | **≈ 1.874,57** | |

### 2.2 Bağlantı ve montaj

| # | Ürün | Alınacak | Birim (TL) | Toplam (TL) | Not |
| :-: | :--- | :-: | --: | --: | :--- |
| 11 | [30 cm 40 Pin Dişi-Erkek Jumper Kablo](https://www.robotistan.com/30cm-40-pin-ayrilabilen-disi-erkek-m-f-jumper-kablo-300-mm) | 1 | 59,75 | 59,75 | Modül → breadboard |
| 12 | [30 cm 40 Pin Erkek-Erkek Jumper Kablo](https://www.robotistan.com/30cm-40-pin-ayrilabilen-erkek-erkek-m-m-jumper-kablo-300-mm) | 1 | 63,98 | 63,98 | Breadboard içi |
| 13 | [30 cm 40 Pin Dişi-Dişi Jumper Kablo](https://www.robotistan.com/30cm-40-pin-ayrilabilen-disi-disi-f-f-jumper-kablo-300-mm) | 1 | 56,73 | 56,73 | Modül → modül |
| 14 | [Orta Boy Breadboard](https://www.robotistan.com/orta-boy-breadboard) | 2 | 36,09 | 72,18 | Lehimsiz deneme; her yatak için bir tane |
| 15 | [10x10 cm Delikli Pertinaks (Bakır) Tek Yüzlü](https://www.robotistan.com/10x10-cm-delikli-pertinaks-tek-yuzlu) | 3 | 42,85 | 128,55 | Kalıcı kurulum (1 ana kart + 2 deneme/yedek) |
| 16 | [KF2EDGR-5.08-2P Geçmeli Klemens](https://www.robotistan.com/kf2edgr-508-2p) | 10 | 7,91 | 79,10 | Güç, pompa, şamandıra bağlantıları (pertinaksa lehimlenir) |
| 17 | [KF2EDGR-5.08-3P Geçmeli Klemens](https://www.robotistan.com/kf2edgr-508-3p) | 10 | 11,29 | 112,90 | Sensör bağlantıları (VCC–GND–sinyal) |
| 18 | [Tek Damar Montaj Kablosu 24AWG 20m - Kırmızı](https://www.robotistan.com/tek-damar-montaj-kablosu-24awg-20m-kirmizi) | 1 | 133,38 | 133,38 | Kalıcı kablolama (+) |
| 19 | [Tek Damar Montaj Kablosu 24AWG 20m - Siyah](https://www.robotistan.com/tek-damar-montaj-kablosu-24awg-20m-siyah) | 1 | 133,38 | 133,38 | Kalıcı kablolama (GND) |
| 20 | [Renkli Makaron Seti - 328 Adet](https://www.robotistan.com/328-adet-renkli-makaron) | 1 | 123,73 | 123,73 | Lehim noktalarının ve sensör kablolarının yalıtımı. *Stok az (4 adet)* |
| 21 | [Küçük Kablo Bağı Paketi - 100 Adet (150 mm)](https://www.robotistan.com/kucuk-kablo-bagi-paketi-100-adet-150mm) | 1 | 55,53 | 55,53 | Kablo düzeni, hortum sabitleme |
| 22 | [8 mm Çift Uçlu Timsah Ağızlı Krokodil Kablo - 10 Adet](https://www.robotistan.com/8-mm-cift-uclu-orta-boy-timsah-agizli-krokodil-kablo-35-27-mm-45-cm-10-adet) | 1 | 77,86 | 77,86 | Pompa ve şamandırayı lehimlemeden denemek için |
| | **Bağlantı ve montaj toplamı** | | | **≈ 1.097,07** | |

### 2.3 Alet (evde yoksa)

| # | Ürün | Alınacak | Birim (TL) | Not |
| :-: | :--- | :-: | --: | :--- |
| 23 | [DT830D Dijital Multimetre](https://www.robotistan.com/dt830d-dijital-multimetre-siyah-1) | 1 | 298,76 | **İlk kez kuran biri için en önemli alet:** gerilim, süreklilik ve sensör çıkışı (≤ 3,3 V) kontrolü |
| 24 | [Marxlow ZD-30C 30 W Havya](https://www.robotistan.com/havya) | 1 | 325,01 | Pertinaks ve pompa kablosu lehimi |
| 25 | [ZD-10A Kalem Havya Standı](https://www.robotistan.com/havya-standi) | 1 | 155,53 | |
| 26 | [Kurtel Sn60/Pb40 Lehim Teli (100 gr) 1 mm](https://www.robotistan.com/kurtel-sn60-pb40-lehim-teli-100-gr-makara-1-mm) | 1 | 434,55 | Hırdavatta daha küçük makara daha ucuza bulunabilir |
| | **Alet toplamı** | | | **≈ 1.213,85** |

### 2.4 Özet

| Grup | Tutar (TL) |
| :--- | --: |
| Çekirdek elektronik | 1.874,57 |
| Bağlantı ve montaj | 1.097,07 |
| **Robotistan ara toplam** | **≈ 2.971,64** |
| Alet (evde yoksa; multimetre, havya ve lehim teli elde) | 1.213,85 |
| **Alet dahil** | **≈ 4.185,49** |

Ara toplam 1.500 TL'nin üstünde olduğu için kargo ücretsizdir.

**Robotistan'da tükenmiş veya bulunmayanlar (20.10.2026):** kapasitif toprak nem sensörü, su geçirmez DS18B20, 8×5 mm hortum, 22AWG montaj kablosu, 2600'lük direnç seti.

## 3. Robotistan dışı kalemler

| Kalem | Kaynak | Alınacak | Birim (TL) | Toplam (TL) | Not |
| :--- | :--- | :-: | --: | --: | :--- |
| [Kapasitif Toprak Nem Sensörü - Higrometre](https://robocombo.com/kapasitif-toprak-nem-sensoru-higrometre-3237) | Robocombo (sipariş no. 3767, 11 Kasım 2026) | **6** *(elendi / yedek)* | 42,50 | 255,00 | Gelen kart v2.0 (HW-390). 11–12 Aralık testinde 4'ü kararsız çıktığı için elendi; 2 sağlam v2.0 donanım tutarlılığı için deney dışı bırakıldı (bkz. §6.2) |
| Kapasitif Toprak Nem Sensörü (v1.2) | Ek sipariş (12 Aralık 2026) | **8** (4 + 4 yedek) | — | — | 16 Aralık'ta teslim alındı ve `3,3 V` testi 8/8 geçti (`0,87–2,15 V ≤ 3,3 V`); seçilen 4 özdeş sensör: `S2 (A0)`, `S3 (A1)`, `S7 (A2)`, `S8 (A3)` (bkz. §6.2) |
| 40 pin erkek header (altın kaplı) | Robocombo (aynı sipariş) | 3 | 5,00 | 15,00 | Modülleri pertinaksa sökülebilir bağlamak |
| 40 pin dişi header | Robocombo (aynı sipariş) | 3 | 6,50 | 19,50 | Aynı amaç |
| 1000 µF 16 V elektrolitik kondansatör | Robocombo (aynı sipariş) | 2 | 5,00 | 10,00 | 5 V pompa hattında, MOSFET kartlarının yanında (şemada C1, C2); pompa açılışındaki gerilim düşüşünün analog nem okumalarını bozmasını önler |
| | **Toplam** (150,00 TL HepsiJet kargo dahil) | | | **449,50** | |

**Durum (16 Aralık 2026): 8× yeni v1.2 teslim alındı ve `3,3 V` testi 8/8 geçti.** İlk alınan 6 adet Robocombo v2.0 (HW-390) sensör 11–12 Aralık'ta test edilip elenmiş/deney dışı bırakılmıştı (bkz. §6.2). 12 Aralık'ta sipariş edilen **8 adet v1.2** sensör 16 Aralık'ta elimize ulaştı ve doğrudan UNO Q **`3,3 V`** beslemeyle multimetrede ölçüldü: **8/8 sağlam** (hava `2,13–2,15 V`, su `0,87–0,95 V`; `max 2,15 V ≤ 3,3 V`). En sıkı eşleşen **4 özdeş sensör** seçildi (`S2=A0`, `S3=A1`, `S7=A2`, `S8=A3`; 4 sağlam yedek: `S1, S4, S5, S6`). Üst elektroniğe kesinlikle hiçbir şey sürülmez. Elde ayrıca dirençli tip sensörler var; toprakta paslandıkları için deneyde kullanılmaz.

**Neden dışarıdan:** Robotistan'da yalnızca rezistif toprak sensörleri var. Rezistif problar 2,5 ayda korozyona uğrar ve README'deki "korozyona dayanıklı kapasitif sensör" iddiasını bozar. Kart kenarları ve üstteki elektronik oje veya makaronla kaplanır.

## 4. Yerel temin

| Kalem | Adet | Nereden | Not |
| :--- | :-: | :--- | :--- |
| Kasa | 2 (özdeş) | Balıkçı (strafor), pazar, ambalajcı, Trendyol | 28 Kasım 2026: alındı, iç ölçü yaklaşık 47 × 36 cm, derinlik 25 cm (≈ 0,17 m²; plan ~60 × 40 × 20 cm idi). Alan ayar dosyasına bu değerle girilir. Bkz. §7 |
| Drenaj tepsisi | — | — | 29 Kasım 2026: bulunamadı, kullanılmıyor. Kasalar masada takozların üstünde durur; süzülen su (D) ölçülmez (yalnızca ek veriydi, bkz. §7). Masada akan su buata ve prize ulaşmamalı |
| Kasa astarı: siyah dokuma PP zemin örtüsü | 2 kasa | Ziraat bayi | 29 Kasım 2026: plandaki dokusuz jeotekstil keçe (100–150 g/m²) bulunamadı; yerine dokuma polipropilen zemin örtüsü tabana ve yanlara serildi. Toprağı tutar, suyu geçirir: ilk sulamada iki kasanın dibinden su geldi. Alındı |
| Kova (su kabı), 12 L, kapaklı ve ışık geçirmeyen | 2 | — | 17 Kasım 2026: 20 L bidon yerine kova seçildi (geniş ağız; pompa ve şamandıra yerleşimi kolay). 28 Kasım 2026: alındı, hacim tam 12 L. Şamandıra iç duvara sarkıtılan şeride takılır; delik açılmaz (bkz. §6.1) |
| Hortum 4/6 mm + T-parça + çekvalf | ~5 m + birkaç adet | Akvaryumcu | YF-S401 girişi ve damlatıcı hattı. Çekvalf pompa durunca hortumdaki suyun geri kaçmasını önler. Redüksiyon gerekmedi (17 Kasım 2026: 4×6 mm hortum pompaya doğrudan uyuyor). 12 Kasım 2026: 2 × 3 m silikon 4×6 mm hortum, T-parça ve çekvalf alındı |
| Damlatıcı veya kılcal boru | 2 set | Akvaryumcu / ziraat bayi | |
| Perlitli toprak | 100 L (60 + 40), aynı marka ve tür | Fidancı / ziraat bayi | 28 Kasım 2026'da ≈ 15 cm için 60 L seçildi. 29 Kasım 2026: kasa başına 30 L toprak ıslanıp çöktükten sonra 9–10 cm kaldı (torbadaki litre gevşek hacimdir; 30 L ≈ 16 L'ye çöktü). 40 L daha alındı; kasa başına 20 L, kovada 2400 mL suyla ıslatılıp üste eklendi. Kasa başına 50 L, derinlik iki kasada 16 cm. Alındı |
| Roka tohumu | Tek ekime yetecek kadar (yedek ekim olmadığı için fazla ekilip seyreltilir) | Trendyol | 23 Kasım 2026: alındı (83 TL). Turp seçeneği düştü |
| Şeffaf kapaklı termoplastik buat (280 × 210 × 74 mm) | 1 | Trendyol (12 Kasım 2026'da sipariş edildi) | Elektronik kutusu. İlk plandaki kapaklı saklama kabının yerine alındı |
| Yağmur örtüsü: yarı saydam sera naylonu | 1 | Ziraat bayi | Yağmur koruması, bkz. §8. 17 Kasım 2026: mini sera yerine örtü seçildi. 29 Kasım 2026: kullanılmış, yarı saydam sera naylonu alındı (şeffaf PE yerine). Yıkanıp delik kontrolü yapılır; iki kasanın üstüne tek parça gerilir, yanlar açık, naylon yapraklara değmez. Alındı |
| Sensör uzatma kablosu | — | Evde | Cat6 kablo evde var; yetmezse kırmızı ve siyah montaj kablosu (§2.2) uzatma olarak kullanılır, teller etiketlenir |
| Radyasyon kalkanı için beyaz, havalandırmalı küçük kap | 1 | Market | DHT22 doğrudan güneşte yanlış okur |
| Şeffaf oje | 1 | Evde var | Kapasitif sensör kart kenarları |
| Soğuk silikon (şeffaf, nötr), 1 tüp | 1 | Hırdavat | Elektronik kutusunun kablo girişleri. Asetik (sirke kokulu) tip bakır uçları karartabilir; sıcak silikon dışarıda tutmaz. Alınacak |
| Mezür / ölçü kabı (1 L, ml işaretli) | 1 | Ödünç | Elle sulama ve akış sensörü kalibrasyonu. 29 Kasım 2026: Aysima'dan ödünç alındı, deney bitene kadar kullanılır; masrafa yazılmaz |
| Mutfak terazisi (1 g hassasiyet) | 1 | Evde var | Gravimetrik kalibrasyon (E1), hasatta taze ağırlık |
| USB-C şarj aleti (5 V 3 A / en az 15 W) ve kablo | 1 | Evde | UNO Q beslemesi |

## 5. Sadeleştirme ve gerekçeleri

| Çıkan | Yerine | Başvuruya etkisi |
| :--- | :--- | :--- |
| **HC-SR04 ×2** ve 2 gerilim bölücüsü | Depo hacmi **akış sensörünün saydığı hacimden** hesaplanır (başlangıç hacmi − toplam akış). Her dolumda kova işaretinden veya mezürle elle sıfırlanır. Alt sınır kilidi şamandırada kalır | Plan zaten "akış birincil, seviye kaba kontrol" diyordu. Doğrulama zincirinde akış ve toprak tepkisi korunur |
| **TEMT6000** | MPU, **Open-Meteo**'dan güneş radyasyonu ve ET₀ alır. İnternet yoksa DHT22 sıcaklığıyla **Hargreaves** (FAO-56) yöntemine düşer | Buharlaşma tahmini FAO'nun kendi girdisine dayanır; yerel ölçüm DHT22 ile sürer |
| **12 V 2 A adaptör + LM2596** | UNO Q evdeki USB-C şarj aletinden, yalnızca pompalar 5 V 2 A adaptörden beslenir *(10 Aralık 2026 kararı)* | Ayar gerektiren voltaj düşürücü kalkar; VIN pini belirsizliği ortadan kalkar |
| **Proje kutusu** | Kapaklı plastik saklama kabı; 12 Kasım 2026'da onun yerine şeffaf kapaklı termoplastik buat alındı (§4) | Daha ucuz, sudan daha iyi korur |
| **AJ-SR04M** (yedek) | — | Ultrasonik sensör kullanılmıyor |

**Dokunulmayanlar:** 4 kapasitif sensör (iki derinlik, çapraz doğrulama), iki ayrı kova (A/B su bütçesinin fiziksel olarak gösterilmesi), akış sensörü ve şamandıra (doğrulanmış aktüasyon ve donanımsal emniyet).

## 6. Bağlantı ve güç planı

```text
USB-C şarj aleti (5 V 3 A) ──> UNO Q USB-C

5 V 2 A adaptör ─> klemens (fiş kesildi) ─┬─> LR7843 A "+" ─> Pompa A ─> LR7843 A "LOAD"   [1N4007: + ile LOAD arasında, çizgili uç +'da]
                                          └─> LR7843 B "+" ─> Pompa B ─> LR7843 B "LOAD"
Adaptör GND ──> LR7843 A/B "−" (kart pompanın eksi tarafını anahtarlar; opto-izoleli olduğundan UNO Q GND'siyle birleştirilmez — 10 Aralık 2026 kararı)
UNO Q 3,3 V ──> 4× v1.2 kapasitif sensör (S2, S3, S7, S8), DHT22, YF-S401 A/B VCC (tümü 3,3 V, dirençsiz; pompa hattından galvanik yalıtımlı — 10 & 16 Aralık doğrulamaları)
```

| UNO Q pini | Bağlantı | Not |
| :--- | :--- | :--- |
| A0, A1 | Yatak A toprak nemi (5 cm / 10 cm) | 4 özdeş v1.2 sensör (`A0: S2`, `A1: S3`, `A2: S7`, `A3: S8`); UNO Q `3,3 V` besleme, çıkış `0,91–2,15 V` (16 Aralık'ta doğrulandı) |
| A2, A3 | Yatak B toprak nemi (5 cm / 10 cm) | |
| A4, A5 | Boş (yedek / 3. yatak) | |
| D2, D3 | YF-S401 A / B darbe çıkışı | Kesme (interrupt) pinleri. 10 Aralık 2026: UNO Q 3,3 V'tan doğrudan beslenir (dirençsiz, 2 ms ISR filtresi); bkz. §6.2 |
| D4, D5 | Şamandıra A / B | INPUT_PULLUP; şamandıra GND'ye kapatır |
| D10, D11 | LR7843 A / B PWM girişi | Açılışta LOW (pompa kapalı) |
| D12 | DHT22 veri | Modül tipi; pull-up kartın üzerinde |

> **UNO Q gerilim uyarısı:** MCU tarafı 3,3 V mantıktadır. Analog ve dijital girişlere 3,3 V'tan yüksek gerilim uygulanmamalı. 10 Aralık 2026'da YF-S401'lerin doğrudan UNO Q 3,3 V hattından çalıştığı doğrulandığı için başlangıçta planlanan 10k/20k gerilim bölücülere gerek kalmadı (bkz. §6.2).

### 6.1 Parçalar masada: doğrulananlar (16 Kasım 2026)

Parçalar açılıp şemayla karşılaştırıldı. İlk şemadaki dört klemensli MOSFET çizimi (POWER +, POWER −, LOAD +, LOAD −) yanlıştı; şema ve kablo listesi düzeltildi ([tools/baglanti-semasi/](../tools/baglanti-semasi/), sitede `docs/sema/`).

**MOSFET kartı (LR7843)**

- Lehimsiz gelir: kartla birlikte 3'lü mavi vidalı klemens, 2'li yeşil vidalı klemens ve 2'li pin çıkar. Yazılar kartın arka yüzündedir; klemensler ön yüze takılıp arkadan lehimlenir.
- Bir kısa kenarda üç ped: −, LOAD, + (bu sırayla). Karşı kenarda iki ped: GND, PWM. PWM/GND tarafına da yeşil vidalı klemens takıldı.
- `+` adaptörün 5 V'u, `−` adaptörün GND'si. Pompa `+` ile `LOAD` arasına bağlanır (pompa kırmızı → `+`, pompa siyah → `LOAD`). Kart pompanın eksi tarafını anahtarlar.
- Flyback diyodu (1N5819) `+` ile `LOAD` arasında, çizgili ucu `+`'da.
- Her kartın `+` klemensine üç şey girer (güç teli, pompa kırmızısı, diyot bacağı). Sığmazsa pompanın kırmızı teli doğrudan 5 V hattına takılabilir.
- MOSFET B gücünü A'nın klemensinden değil doğrudan breadboard'dan alır. B'nin `−` ucu alt GND hattına gider; pompa B'nin dönüş akımı iki GND hattını birleştiren K3 kablosundan adaptöre döner, yani K3 kritiktir.
- Şemada klemens sırası +, −, LOAD çizildi (kablolar kesişmesin diye); gerçek kartta sıra −, LOAD, +. Bağlarken karttaki yazı esastır.

**Akış sensörü (YF-S401)**

- Üç tel 3'lü dişi JST konnektörle biter; konnektördeki sıra sarı, siyah, kırmızı (siyah ortada). Kırmızı 5 V, siyah GND, sarı sinyal.
- Erkek jumper konnektöre doğrudan girer; lehim ya da ek gerekmez, yalnızca bantla sabitlenir.
- Gövdedeki akış yönü oku henüz kontrol edilmedi.

**Pompa (mini dalgıç)**

- Tek siyah kılıf içinde ince kırmızı ve siyah tel; uçlar neredeyse soyulmamış gelir. Dış kılıf yaklaşık 3 cm, iç teller 6–7 mm soyulup katlanarak klemense sıkılır.

**Şamandıra (dik tip)**

- Vidalı gövde, somun ve turuncu conta; iki sarı tel, polarite yok.
- Dik çalışır: vidalı uç ve teller yukarıda, şamandıra gövdesi aşağıda. Çubuk kısa olduğu için kovanın kapağına değil, kovanın iç duvarına sarkıtılan bir şeride monte edilir; kova delinmez.
- Hedef mantık: su varken kontak kapalı, su bitince açık. Böylece tel koparsa "su yok" okunur ve pompa kilitlenir. Hangi konumda kapandığı multimetreyle henüz ölçülmedi; tersse gövde çubukta ters çevrilir.

**Sırada bekleyen testler**

1. MOSFET kartı, pompasız: yalnızca adaptör bağlıyken `+` ile `LOAD` arası yaklaşık 0 V; PWM'e 3,3 V ve karttaki GND'ye UNO Q GND verilince yaklaşık 5 V olmalı ve kart LED'i yanmalı. Bu test kartın 3,3 V sinyalle açılıp açılmadığını da gösterir.
2. Lehim kontrolü: komşu pedler arasında süreklilik olmamalı; klemens vidasından pede süreklilik olmalı.
3. Pompa tek başına: suyun içinde, doğrudan adaptöre 2–3 saniye.
4. Şamandıra: hangi konumda kontak kapanıyor.
5. Akış sensörü: bölücünün orta noktası ile GND arası 0–3,3 V arasında gidip gelmeli, 3,4 V'u geçmemeli; ancak ondan sonra D2/D3'e bağlanır.

Durum (7 Aralık 2026): Yukarıdaki 5 tezgâh testi ve UNO Q / Tailscale / Bridge PoC kurulumu tamamlandı; ayrıntılı ölçüm ve kalıcı konfigürasyon kaydı aşağıda (§6.2).

**İlk kez kuranlar için sıra:** her modül önce breadboard üzerinde tek başına denenir (önce multimetreyle gerilim kontrolü, sonra kod). Pompa ve şamandıra timsah kabloyla denenir. Hepsi çalıştıktan sonra pertinaksa lehimlenir ve klemenslerle kutuya taşınır.

### 6.2 Kart, ağ ve tezgâh konfigürasyon kaydı (7 Aralık 2026)

Bu bölüm, kartta ve tezgâhta yapılan kalıcı ayarların kaydıdır *(parola ve özel IP adresi depoda tutulmaz)*.

**UNO Q, SSH, Tailscale ve App Lab**

- **Kart adı (hostname):** `berceste` (ilk kurulumdan kalma; yazılım planındaki `suiz-unoq` yerine bu ad kullanılır).
- **Şifre:** Varsayılan `arduino` şifresi App Lab ayarlarından değiştirildi.
- **SSH / Network Mode:** App Lab ayarlarından etkinleştirildi. *(`Connection refused` alınırsa kart USB-C data kablosuyla bağlıyken `adb shell` içinden `arduino-app-cli system network-mode enable` veya `sudo systemctl enable --now ssh` çalıştırılır.)*
- **Tailscale:** Kartta `curl -fsSL https://tailscale.com/install.sh | sh` ve `sudo tailscale up` ile kişisel Google hesabında kuruldu; yönetim panelinde **Disable key expiry** açıldı. Kişisel hesapta Users/Invite yerine **Share** (cihaz paylaşımı) kullanılarak Aysima ve Hilal'e yalnızca `berceste` cihazına erişim verildi. Windows geliştirme bilgisayarında Tailscale kurulu; Tailscale IP üzerinden `ssh arduino@<tailscale-ip>` doğrulandı.
- **App Lab uygulaması ve Python sürümü:** Uygulama adı `suiz`. Karttaki Python yorumlayıcısı **CPython 3.13.18** (`/usr/local/bin/python`, `.cache/.venv`).
- **Bridge PoC (7 Aralık):** `Arduino_RouterBridge.h` (`Bridge.begin()`, `Bridge.provide_safe()`, `Monitor.begin()`) ve `arduino.app_utils` (`App.run(user_loop=...)`, `Bridge.provide()`, `Bridge.notify()`, `Bridge.call()`) ile 11 alanlı `suiz_reading`, 15 sn `suiz_heartbeat`, `suiz_irrigate → "OK"` ve 60 sn `suiz_safety` (`HEARTBEAT_LOST`) doğrulandı. *(Not: App Lab'de Stop'a basınca tüm App durduğundan `HEARTBEAT_LOST` testi Python'da heartbeat gönderimi kesilerek yapıldı.)*

**Tezgâh donanım testleri ve kalıcı konfigürasyon**

- **Adaptör ve lehim:** 5 V adaptör `+5 V` ve `GND` uçları multimetreyle doğrulandı ve işaretlendi; iki MOSFET kartındaki lehim sürekliliği kontrol edildi.
- **Flyback diyot:** Planlanan `1N5819` yerine eldeki **`1N4007`** aksiyel diyotlar takıldı (gri çizgili katot → `+`, çizgisiz anot → `LOAD`).
- **MOSFET (LR7843 ×2):** İki kart da `1N4007` ve su içindeki pompayla yük altında **3,3 V** tetikle tam açıldı, tetik kesilince anında kapandı, 5–10 sn çalışmada ısınma yok. *(Not: Fırçalı DC pompa çalışırken ürettiği yüksek frekanslı gürültü DT830D ekranını zıplatır; bu normaldir, kalıcı kurulumda C1/C2 1000 µF kondansatörler gürültüyü bastırır.)*
- **Pompalar (×2):** İki pompa kablosu 24 AWG tek damar montaj kablosuyla uzatılıp makaronlandı *(kalan: makaron uçlarının silikonla mühürlenmesi; 12 L kovayı 5–6 L doldurmak ek yerini su seviyesinin üstünde tutar)*. İki pompa da 1–1,5 m yükseklikte performans kaybı olmadan çalıştı.
- **Şamandıralar (×2):** Alttaki C-segman çıkarılarak iki şamandıranın yüzer gövdesi ters çevrildi; dik konumda (vidalı/telli uç yukarıda) su varken kapalı (bip), su yokken açık doğrulandı.
- **Akış sensörleri (YF-S401 ×2) + 10k/20k bölücü:** Sarı sinyal → `10kΩ` → orta nokta → `20kΩ` → `GND` (orta nokta `D2`/`D3`'e bağlanır). Sensörün dahili `10kΩ` pull-up direnci nedeniyle çıkış **0 V / 2,50 V** (üflerken ortalama `~1,30 V`, en çok **2,50 V** — 3,3 V UNO Q girişleri için güvenli ve STM32 `V_IH ≈ 2,31 V` üstünde).

**UNO Q çekirdek doğrulaması (9 Aralık 2026)**

- **Akış darbesi kesmeleri (`D2`/`D3`):** `attachInterrupt(digitalPinToInterrupt(...), ..., RISING)` `arduino:zephyr 1.1.0` üzerinde kümülatif ve kararlı çalıştı (`2,50 V` bölücü çıkışı temiz tetikliyor; `yazilim-plani.md §4.7 madde 4` kesinleşti, 1 ms döngü yoklamasına gerek kalmadı).
- **DHT22 (`D12`):** `3,3 V` beslemeyle **`DHT sensor library 1.4.7`** kararlı okudu (`T=24,4 °C`, `RH=40,6 %`).

**Akış sensörü ve debi kalibrasyonu (10 Aralık 2026)**

- **Parazit ve besleme değişikliği:** 5 V ortak hatta ve `10k/20k` bölücüde (`2,50 V` HIGH, STM32 `V_IH ≈ 2,31 V` ile yalnızca `0,19 V` pay) fırçalı pompa çalışırken yüksek frekanslı (`minGapUs = 3 µs`) sahte darbeler görüldü. YF-S401'in doğrudan **UNO Q `3,3 V` ve `GND`** hattından (dirençsiz) beslenebildiği doğrulandı: çıkış tam `3,30 V` (gürültü payı ~5 kat arttı, `3,3 V` aşma riski kalmadı). Pompalar opto-izoleli LR7843 MOSFET'lerle ayrı 5 V adaptörden sürüldüğü için **pompa devresi ile UNO Q arasında ortak `GND` gerekmez (tam galvanik yalıtım)**. ISR'de `2 ms` (`2000 µs`) minimum darbe aralığı filtresi başlangıç/bitiş sıçramalarını temizler.
- **Tesisat notu:** 4×6 mm silikon hortumun genişleyen ucu çekvalf ağzına gevşek geldi; çekvalf ağzı **teflon bant** ile kalınlaştırılarak sızdırmaz bağlantı sağlandı. Tüm ölçümler çekvalf takılıyken 1 L mezürle yapıldı.
- **Kesin kalibrasyon sonuçları:**
  - **Sensör A:** `500 mL` ×2 (`1020` darbe / `75,55 sn`; `949` darbe / `72,45 sn`) + `200 mL` (`395` darbe / `30,39 sn`) → ortalama **`1971 darbe/L`** (±%3,5), debi **`0,40 L/dk`**.
  - **Sensör B:** `500 mL` (`936` darbe / `71,03 sn`) + `200 mL` (`384` darbe / `29,52 sn`) → ortalama **`1896 darbe/L`** (±%1,3), debi **`0,41 L/dk`**.
- **Sisteme etkisi:** Gerçek debi (`0,40–0,41 L/dk`) sensör alt sınırı `0,30 L/dk`'nın üstündedir. İnternet varsayımı (`5880 darbe/L`) yerine ölçülen katsayılar yaklaşık 3 kat düşüktür: **1 mm (`170 mL`)** zamanlayıcı dozu `~335` (A) / `~322` (B) darbe ve **≈ 25 sn** sürer; **50 sn** parça boyu **≈ 335 mL (`≈ 2,0 mm`)**; MCU günlük tavanı (`DAILY_LIMIT`, ≈ 1,5 L) geçici `9000` yerine **`~3000 darbe`** olarak güncellenir.

**Kapasitif nem sensörü testi ve v1.2 kararı (11–14 Aralık 2026)**

- **v2.0 (HW-390) besleme bulgusu:** Eldeki 6 adet Robocombo v2.0 (HW-390) kart, üzerindeki `662K` (3,3 V LDO) regülatör gerilimi ~2,9 V'a düşürüp osilatörü susturduğu için `3,3 V` beslemede çalışmadı; `5 V` besleme (UNO Q `5V` pini) gerekti. Sağlam kartların çıkışı `≤ 2,20 V` olduğu için UNO Q `A0–A3` pinleri açısından güvenlidir.
- **Eleme ve tek tip donanım kararı:** Üst elektroniğine oje sürülmüş 4 sensör temizlendikten sonra dahi ısınınca geçici çalışıp soğuyunca `0 V`'a düştüğü için deneyden elendi. Dokunulmamış 2 sağlam sensör (U1: hava `2,20 V` / su `1,20 V`; U2: hava `1,74 V` / su `0,40 V`) ise A/B deneyinde iki yatak arasında v2.0 vs v1.2 donanım farkı oluşturmamak amacıyla deney dışı bırakıldı (kenarda yedek/tezgâh).
- **16 Aralık 2026 — 8× v1.2 teslimatı ve `3,3 V` testi (8/8 geçti):** 12 Aralık'ta sipariş edilen 8 adet **v1.2** sensör 1 gün erken teslim alındı ve UNO Q `3,3 V` ile ölçüldü:
  - `S1`: `2,15 / 0,94 V` · **`S2`**: `2,14 / 0,91 V` · **`S3`**: `2,13 / 0,92 V` · `S4`: `2,14 / 0,87 V` · `S5`: `2,14 / 0,95 V` · `S6`: `2,14 / 0,94 V` · **`S7`**: `2,15 / 0,91 V` · **`S8`**: `2,13 / 0,91 V`.
  - **Seçilen 4 özdeş sensör:** `A0` (`Yatak A 5 cm`) = **`S2`**, `A1` (`Yatak A 10 cm`) = **`S3`**, `A2` (`Yatak B 5 cm`) = **`S7`**, `A3` (`Yatak B 10 cm`) = **`S8`** (havada ±0,01 V, suda ±0,005 V yayılım; `S1, S4, S5, S6` sağlam yedek). Tüm sensör beslemesi kesin olarak **`3,3 V`** (`max 2,15 V ≤ 3,3 V`).
- **14–15 Aralık 2026 — Kalıcı elektrik kutusu, buat ve MCU sketch'i:** İki GND fiziksel olarak iki ayrı pertinaks kartına bölündü (**Ada 1:** 3×7 cm çift yüzlü kartta 5 V adaptör, `2× 1000 µF` C1/C2 ve 24 AWG MOSFET çıkışları; **Ada 2:** 10×10 cm tek yüzlü kartta `3,3 V`, `UNO_GND` ve `NEM_VCC` dişi header baraları). Buat içi montaj, 7 kablo grubu ve 6 enerjisiz multimetre kontrolü (galvanik yalıtım dâhil) sorunsuz geçti. Pompa makaron uçları sıcak silikonla mühürlendi; balkon prizinde **Schneider Electric Easy9 `EZ9R05440` (`40 A / 30 mA`)** kaçak akım rölesi doğrulandı; sera naylonu gerildi (alt kenarlarda 5 cm havalandırma aralığı). Tam MCU güvenlik sketch'i (`uno-q-app/sketch/sketch.ino`) derlenip (%12 flash, %16 RAM) STM32U585'e yüklendi (PR #61).

**Adım 5A, E1 nem kalibrasyonu ve buat dış kablolaması (19 Aralık 2026)**

- **Kovalar ve su hatları:** İki 12 L kova masanın altında yerde duruyor (sifon engeli). Şamandıralar ~2–3 cm yüksekliğe uzun kablo bağıyla sabitlenip 24 AWG + yeşil klemensle uzatıldı; pompalar tabanda (ek yerleri ~10 cm yükseklikte, su seviyesi en çok 7–8 cm tutulacak). Teflon bantlı çekvalf + YF-S401 akış sensörleri + iki kasada özdeş tam ortadan damlatma hortumları kuruldu *(hortum delikleri henüz açılmadı)*.
- **E1 gravimetrik nem kalibrasyonu (12-bit ADC `0–4095`, `3,3 V`, 9 örneklik medyan; boş kap `118 g`, havada kurutulmuş toprak `43 g` + `39 g` su = `82 g`, `θ_g ≈ %90,7` tarla kapasitesi):** **`S2 (A0)`** kuru `2760` / doygun `1860`, **`S3 (A1)`** `2750` / `1830`, **`S7 (A2)`** `2750` / `1850`, **`S8 (A3)`** `2750` / `1850`. Yatak B başlangıç eşiği: `%40` (PR #70 ile `app/settings.toml`'a işlendi).
- **Sera ve buat bağlantıları:** 4 özdeş v1.2 sensörün kart kenarları 18 Aralık'ta şeffaf oje ile yalıtıldı ve iki kasaya simetrik yerleştirildi; fide yoğunlukları dengeli olduğu için agresif seyreltme yapılmadı. Ada 2 (soldan sağa `Sol 6'lı = NEM_VCC`, `Orta 12'li = UNO_GND`, `Sağ 6'lı = UNO 3,3 V`; **`3,3 V` jumper köprüsü takıldı ✓**) ve Ada 1 (MOSFET A/B pompa çıkışları) kablolandı. İki sekmeli as-built bağlantı ve balkon yerleşim şeması: [buat-gercek-yerlesim.html](../tools/baglanti-semasi/buat-gercek-yerlesim.html) (sitede [docs/sema/buat.html](sema/buat.html)) *(20 Aralık öğleden sonra yapılan DHT22, hortum delikleri ve kova yükseltme değişiklikleri şemaya henüz işlenmedi)*.

**M1 canlı doğrulama, EMI teşhisi ve hidrolik testler (20 Aralık 2026, öğleden sonra)**

- **Fiziksel tamamlama ve kurulum:** DHT22 bantlı karton gölgeliğiyle sera tavanına yapıştırılıp bağlandı (`D12`, `Sağ 6'lı 3,3 V`, `Orta 12'li UNO_GND`; öğle güneşinde naylon altı ısısı `~27,7 °C`, akşamüstü `~17,5 °C` — bitki seviyesinden sıcak okuyabileceği not edildi). İki kasada damlatma hortumu delikleri açıldı. `berceste` şifresi App Lab USB modundan değiştirilip SSH anahtarı eklendi (parola depoda tutulmaz). `https://github.com/Berceste-Team/Su-z.git` kartta `~/Su-z` altına klonlandı; `~/ArduinoApps/suiz/sketch/sketch.ino` ile repo kopyası `diff -uw` ile birebir eşleşti ve `bash scripts/deploy.sh` çalıştırıldı (`arduino-app-cli app start` sketch'i de derleyip yükledi: `%12` flash, `%16` RAM; `suiz-main-1` konteyneri ve `/app/data/suiz.sqlite` = `~/ArduinoApps/suiz/data/suiz.sqlite` + `export/2026-12-19.csv` oluştu).
- **2 arızalı jumper ve M1 geçişi:** İlk açılışta tüm nem sensörleri `ADC 0–8 (st=1)`, DHT22 `dht_st=1` ve boşta sahte akış darbeleri (`A=57, B=129`) görüldü. Multimetreyle iki bozuk DuPont jumper tespit edilip değiştirildi (`Sağ 6'lı ↔ Sol 6'lı` köprüde `~0,25 V` düşüş; ardından `UNO Q 3V3 → Sağ 6'lı` istikrarsızlığı). Değişim sonrası okumalar kararlılaştı: `A` `s5≈2145–2149 (0)` / `s10≈1314–1317 (0)` *(E1 ıslak referansı `1830`'dan daha ıslak/sıkı; `%100`'e kırpılıyor)*, `B` `s5≈1732–1734 (0)` / `s10≈1980–1981 (0)`, `ENV ≈ 17,5 °C / %38–39 (dht_st=0)`, boşta akış darbesi `0` artış. *(Ara sıra tekil `dht_st=1` gözlemlendi.)*
- **Şamandıra ve `TANK_LOW` doğrulaması:** `3 L` su `A`'da `tank=1` verirken `B`'de sınırda kaldı (`B` hortumu önce şamandıranın üstüne binmişti; kaldırınca ve halkayı tutunca `tank=1`, bırakınca 2 sn sonra `suiz_safety: TANK_LOW` `14:00:58`, `14:05:06`, `14:05:57`, `14:10:59 UTC` kayıtlarıyla doğrulandı). İki kovada su **`4 L`** yapılınca pompa ek yerlerine ulaşmadı (tam cm cetvelle ölçülmedi) ve iki hatta da kalıcı `tank=1` alındı.
- **Canlı pompa EMI teşhisi (repoya henüz işlenmedi):** İlk `2 ms` ISR canlı testinde (`14:16 UTC`) Pompa A `335` darbeyi `2,98 sn`'de (`112 Hz`), Pompa B `645` darbeyi `1,46 sn`'de (`442 Hz`) bitirdi; Pompa B çalışırken pasif `A` hattına bile `+660` sahte darbe (`452 Hz`) sıçradı ve kasaya su ulaşmadı. Tüm kablolar tek buat deliğinden geçtiği için sökmeden geçici dalga şekli teşhisi (`v1`/`v2`, `2000 ms` sabit çalışma) çalıştırıldı:
  - Pompa B (`INPUT` ve `INPUT_PULLUP`): `D2(A)`'da `245/242` LOW iğnesi, `D3(B)`'de `40/38` HIGH iğnesi — **%100'ü `3–6 µs` genişliğinde**; `BASE(200 ms)` ve `TAIL(500 ms)` `0` kenar. Şamandıra pinlerinde de EMI görüldü (`FA=114–138`, `FB=222–226`; `v1` testinde `D5` `10,5 ms`'de kesti; üretimdeki `2000 ms` debounce gerekliliği canlı doğrulandı).
  - Pompa A: çok daha sessiz (`1` iğne `4 µs`, `FA=4–10`, `FB=12–16`).
  - Geçici **1 kHz / N=8** doygun entegratör ve `INPUT_PULLUP` testinde sahte darbe gözlenmedi. Tam sketch ile doğrulama bekleniyor.
- **Hidrolik bulgular ve 1 L mezür ölçümleri:**
  - `Kova B`'de **çekvalf ters** takılmıştı; düzeltildi. **Kova A** **`88 cm`**'deyken toplam **`68,8 sn`** çalıştı (`14:16`: `3,0 sn`, `14:26`: `1,8 sn`, `14:28`: `4,0 sn`, `14:30`: `3,0 sn`, `14:33`: `15,0 sn`, `14:36`: `10,0 sn`, `14:46`: `12,0 sn`, `14:53`: `20,0 sn` mezürde `~10 mL` + damlalar; `15:00`'teki `20 sn / 100 mL` geri döküldüğü için toplam motor çalışma `88,8 sn`). Kova A başlangıçta yaklaşık 4 L, son ölçümde 4 L çizgisinin biraz altındaydı. İlk 10 mL de kovaya geri döndü. Kova çizgilerinden Kasa A’ya giden test suyu hesaplanamıyor. Kasa B’ye su ulaşmadı. **Kova B** toplam **`~68,5 sn`** çalıştı (`14:16`: `1,5 sn`, `v1`: `0,03 sn`, `v2`: `4,0 sn`, `14:30`: `3,0 sn`, `14:33`: `15,0 sn`, `14:37`: `10,0 sn`, `14:46`: `15,0 sn` çekvalf düz, `15:05`: `20,0 sn` `~40 cm` mezür); **Kasa B'ye hiç su ulaşmadı**, `~45 mL` mezürde kaldı *(geri dökülüp dökülmediği bildirilmedi)*.
  - Kovalar yerdeyken (**`88 cm`** dikey yükseklik): `A` `20 sn`'de mezürde yalnızca **`~10 mL`** (+ deliklerden az) verdi (`YF-S401 A` `0` darbe).
  - Kovalar **`47–48 cm`** yükseltildi (**`≈ 40 cm`** dikey yükseklik; sifon engeli korunur):
    - **`A` (`20 sn`, delikler dahil mezürde):** **`100 mL`** (`0,30 L/dk`; `10×` artış; su kovaya geri döküldü), ancak `YF-S401 A` yalnızca **`3` darbe** (`RAW=6`, `WIDE=(3H, 3L)`) üretti (`8–18 sn` arası durdu; beklenen `~197`). **Kova A suyuna hafif toprak kaçtığı fark edildi** — `YF-S401 A` pervanesi sıkışmış/kirlenmiş olabilir (1 yedek elde).
    - **`B` (`20 sn`, mezürde):** **`~45 mL`** (`≈ 0,135 L/dk` — `1,0 mm` için `~76 sn`, `2,0 mm` için `~151 sn`, **`MCU_MAX_RUN_S = 60 sn` sınırını aşar!**). **`1 kHz / N=8`** entegratör her 2 sn'de saat gibi `9–10` gerçek darbe saydı (**`97` darbe**, ilk 2 sn `13` darbe başlangıç darbesi → `97/1896 ≈ 51 mL`, `+1s post: 99`, pasif `A`: `14` ham EMI iğnesine rağmen **`FILT_A = 0`**).
- **Diğer gözlemler & ara sırasındaki kart durumu:** Bugün 2 DuPont jumper arızalı çıktığı için E5 öncesi kalan jumper'lar (`UNO Q GND → Orta 12'li`, `D2/D3/D4/D5`, `D12`, `A0–A3`) hafifçe yoklanmalıdır. `A s10 (S3) ≈ 1314–1371` ve `B s5 (S7) ≈ 1731–1841` E1 ıslak referanslarının (`1830 / 1850`) altında (`%100`'e kırpılıyor); `13:59→14:07` arasında `~50–60` puanlık ısıl/oturma kayması gözlendi (`17,9→17,6 °C`, sonra `±4` sabit). Tüm geçici testlerin ardından orijinal `sketch.ino` geri yüklenip doğrulandı (`SKETCH_RESTORE_VERIFIED`). `18:00 TR` zamanlayıcısı (`grace_min=120`) **`20:00 TR`'ye kadar** tetiklenmesin diye **`suiz-main-1` durduruldu**. Repoda `sketch.ino` ve `settings.toml` henüz değiştirilmedi.

**21–25 Aralık 2026 — Ara planlar, saha testleri, 9,8 saat gece izlemesi ve B2 sadeleştirme kararı**

- **21–23 Aralık ara kararları (25 Aralık'ta iptal edildi):** 21 Aralık'ta E5 hedefi 13 güne (`24 Aralık – 5 Ocak`) çekilip `1 kHz / N=4` akış filtresi adayı ve 23 Aralık'ta 24 saatlik kararlılık testi planlandı. 23 Aralık'ta bunun yerine `200 µs` seviye süresi filtresi (`#88`, PR `#93`) uygulanıp akış sensörlerinin 3,3 V'ta kalarak 5 kısa kontrolle M2/E3'ten geçirilmesi hedeflendi (eski PR `#96`). 23–24 Aralık saha testlerinde iki YF-S401 de tutarsız kalınca bu ara planlar 25 Aralık B2 kararıyla iptal edildi.
- **23 Aralık 2026 (saha testleri, `0786b66`, `measurement-only` modu):** İki kova masa üstüne alındı (`~4 L`). Kova A, Pompa A ve YF-S401 A temizlendi; yedek akış sensörü bulunamadı.
  - **B hattı:** `60,0 sn`'de `210–220 mL` (`≈ 0,21 L/dk`) verdi ve `MAX_RUNTIME` ile durdu (`60 sn` sınırı ✅). Parazit süzgeci (200 µs seviye süresi, PR #93) geçti: B 60 sn çalışırken A sayacı artmadı ✅. Ancak B yalnızca `150 darbe` saydı (`≈ 700 darbe/L`, 10 Aralık'taki `1896 darbe/L`'nin altında).
  - **A hattı:** İki denemede de su gelmedi, `0 darbe`, `3,0 sn` sonra `NO_FLOW` ✅. İkinci denemede MOSFET A LED'i ve pompa yalnızca `~0,5 sn` çalıştı.
- **24 Aralık 2026 (21:33–22:25 TR — `b3aadd0` yükleme, MOSFET/pompa teşhisi ve B tekrarı):**
  - `D10 → MOSFET A PWM` jumper'ı yenilendi, klemensler sıkıldı. Karta `b3aadd0` (`#91`, `#92`, `#101`, `#102`) yüklendi, `keepalive` kuruldu, `data/backup/suiz-2026-12-24.sqlite` (`221 KB`, ~7 ms) indirilip `PRAGMA integrity_check → ok` doğrulandı.
  - **MOSFET A multimetre teşhisi:** Giriş (`+` – `−`) **`5,10 V`**, tetik sırasında LED yandı ve çıkış (`+` – `LOAD`) **`4,82 V`** ölçüldü → MOSFET A sağlam, arıza Pompa A'da kesinleşti.
  - **Pompa A yedeğiyle değiştirildi:** Yedek pompa takılıp havası alındıktan sonra A hattından tekrar su geldi (`5,5 sn` / `4 darbe` ve `5,1 sn` / `1 darbe`), ancak akış cılız kaldı ve YF-S401 A yalnızca 1–4 darbe sayıp `NO_FLOW` ile durdu.
  - **Orta 12'li (`UNO_GND`) temassızlığı giderildi:** Geçici olarak `ENV = 0,0 °C / %0` ve nem ADC düşüşü görüldü; `Orta 12'li`'deki kablo sökülüp geri takılınca tüm sensörler anında kararlılaştı (`ENV = 18,1 °C / %33,2`, `B` 5 cm artık `%100`'e kırpılmıyor).
  - **B hattı tekrarı (22:19 TR):** **`26,3 sn`**, mezürde **`~60 mL`** (`≈ 0,14 L/dk`), yalnızca **`30 darbe`** (`≈ 500 darbe/L`) ve `NO_FLOW`. Bir önceki gün `~700 darbe/L` sayan sensörün tutarsızlığı kesinleşti: iki YF-S401 de `3,3 V` besleme (satıcı alt sınırı `5 V`) ve `0,14–0,21 L/dk` debide (alt sınır `0,30 L/dk`) güvenilir çalışmıyor.
- **24→25 Aralık 2026 (22:20 – 08:05 TR, 9,8 saat gece izlemesi — 5 V adaptör çekili, `measurement-only`):**
  - **0 reset, 0 kopma** (`max_gap = 60,1 sn`, toplam **`1784` ölçüm**; `up_h = 9,80`).
  - **Yatak A (598 kayıt):** `5 cm = 2337–2368` (`%43,6–47,0`), `10 cm = 1395–1416` (`%100`), `soil_st != 0: 0`.
  - **Yatak B (600 kayıt):** `5 cm = 1953–1993` (`%84,1–88,6`), `10 cm = 2089–2124` (`%69,6–73,4`), `soil_st != 0: 0` (kırpılma yok).
  - **ENV (586 kayıt):** `16,6–18,2 °C` (son `16,9 °C`), `%31,3–40,2` (son `%38,1`); yalnızca `2` tekil `dht_st != 0`.
  - **Gece yarısı otomasyonu (`00:00 UTC`):** `export/2026-12-24.csv` (`144 KB`) ve `backup/suiz-2026-12-25.sqlite` (`668 KB`) otomatik oluştu.
- **25 Aralık 2026 — B2 sadeleştirme kararı:** YF-S401'leri 5 V + 10k/20k gerilim bölücüye alıp debiyi artırmak için takvimde yeterli zaman kalmadığından, sensör/yazılım hattının 9,8 saatlik 0 hatalı başarısı üzerine **B2 kurulumuna** geçildi: **5 V adaptör, Ada 1 (MOSFET'ler), kovalar, pompalar, şamandıralar, hortumlar ve YF-S401 akış sensörleri tamamen sökülüp deney dışı bırakılır.** Sahada yalnızca **UNO Q (USB-C) + Ada 2 (4× v1.2 nem sensörü + DHT22)** kalır. Karar-destek modu ve mezürle elle ölçülü sulama kaydı [#103](https://github.com/Berceste-Team/Su-z/issues/103)'te; 3/3 ekip onayıyla kesinleşen 11 günlük bütçe (`23,4 mm ≈ 4,0 L`, [#104](https://github.com/Berceste-Team/Su-z/issues/104)) ve B nem eşiği (`%40`, [#105](https://github.com/Berceste-Team/Su-z/issues/105)) ayarlara işlendi ([#108](https://github.com/Berceste-Team/Su-z/issues/108), PR #109). E5 hedefi: **26 Aralık – 5 Ocak (11 gün)**.
- **26 Aralık 2026 — ilk hafta sonunun sulaması:** Yatak A cumartesi 07:00 ve pazar 18:00'de 340'ar mL alır, aradaki iki doz bunlara katılmıştır (toplam 680 mL aynı); 28 Aralık'ta 07:00 ve 18:00'de 170 mL düzenine dönülür. Sabah saati E5 başlamadan 08:00'den 07:00'ye alındı. Ayrıntı: [yazılım planı §3.6](yazilim-plani.md).
- **30 Aralık 2026 — Yatak A'da günde tek doz:** 340 mL tek seferde, 18:00 ile gece yarısı arasında dökülür (son doz 5 Ocak); günlük miktar aynıdır. Gerekçe: README §9.2.
- **29–30 Aralık 2026 — nem sensörlerinde ortak sapma:** dört sensör birlikte daha ıslak okudu; 30 Aralık 17:15 civarında başlayan sapma saatlerce sürdü. Neden bilinmiyor; buattaki ortak `NEM_VCC` (3,3 V) ve `UNO_GND` bağlantıları gerilim ölçülerek kontrol edilecek.
- **31 Aralık 2026 — seranın önü açıldı:** yaklaşık 20:10'da açıldı ve sürekli açık kalacak (yağmur ya da don beklentisinde kapatılır). Gerekçe: öğlen sera içi iki gün üst üste 33,9 °C'ye çıktı (README §9.2). Aynı akşam buatın içine bakıldı, kuruydu; ortak nem sensörü sapması 31 Aralık'ta da görüldü, gerilim ölçümü henüz yapılmadı.

## 7. Kasa (test yatağı) temini

**28 Kasım 2026: kasalar alındı** (iç ölçü yaklaşık 47 × 36 cm, derinlik 25 cm; ≈ 0,17 m²). Aşağıdaki kaynak tablosu temin dönemine aittir.

60 × 40 cm Avrupa standart kasa ölçüsüdür. **Ölçünün tam tutması şart değil:** karar katmanı mm biriminde çalıştığı için önemli olan iki yatağın **özdeş** olması ve iç alanın ölçülüp koda girilmesidir.

| Kaynak | Not |
| :--- | :--- |
| Balıkçı (strafor balık kasası) | Genelde ~60 × 40, ücretsiz veya çok ucuz. Yalıtımlı, kök bölgesi sıcaklığını dengeler. Naylon astar + drenaj deliği gerekir; yıkanmalı |
| Pazar / hal (plastik sebze kasası) | Delikliyse naylon astarla kullanılır |
| Trendyol "60x40 plastik kasa" | Ör. 60×40×20 katlanır kasa ~1.150 TL; 40×60×30 kapalı kasa ~840 TL (17.10.2026) |
| Hırdavat / ambalaj toptancısı ("Euro kasa", "stok kasası") | Kapalı plastik kasa, adet bazında |

- Tabana 6–8 adet drenaj deliği açılır. Altına tepsi konursa **süzülen su (D)** ölçülebilir; su dengesi için ek veri olur. 29 Kasım 2026: tepsi bulunamadı; kasalar masada takozların üstünde durur (dipleri kendi suyunda kalmaz), D ölçülmez.
- Astar: toprağı tutan, suyu geçiren bir örtü tabana ve yanlara serilir. Plandaki dokusuz jeotekstil keçe (100–150 g/m²) bulunamadığı için siyah dokuma polipropilen zemin örtüsü kullanıldı (29 Kasım 2026). Naylon kullanılmaz: suyu tutar.
- Toprak: iki yatağa aynı torbadan, aynı karışım (ör. bahçe toprağı + torf + perlit), aynı sıkılıkta konur.
- Toprak derinliği ≈ 15 cm (en az 12 cm): alt sensör 10 cm'de durur ve kasanın dibindeki 2–3 cm'lik doygun tabakanın üstünde kalmalıdır; karar modelinde kök bölgesi 100 mm alınır. İki kasa aynı yüksekliğe doldurulur ve derinlik not edilir. Toprak çökmeye devam ettiği için derinlik sensörler girmeden önce yeniden ölçülür.
- Tabana çakıl, strafor ya da benzeri dolgu konmaz: doygun tabakayı yukarı, sensör seviyesine taşır ve ölçümü bozar.

**Hazırlık ve ekim kaydı (29 Kasım 2026)**

| | Kasa 1 (Özçiçek) | Kasa 2 (Can Ticaret) |
| :--- | :--- | :--- |
| Toprak | 30 L + 20 L = 50 L | 30 L + 20 L = 50 L |
| İlk sulama | 4000 mL (biraz bekledikten sonra dipten su geldi) | 4000 mL (aralıklı verildi; 4000 mL'de dipten su geldi) |
| Ek toprağa karıştırılan su | 2400 mL | 2400 mL |
| Ekimden önce toplam su | 6400 mL (≈ 38 mm) | 6400 mL (≈ 38 mm) |
| Toprak derinliği (2 saat süzülmeden sonra) | 16 cm | 16 cm |
| Ekim | 17.00, 4 sıra, serpilerek | 17.00, 4 sıra, serpilerek |
| Ekimden sonra su | 170 mL | 170 mL |

- İki kasa özdeştir (iç ölçü ≈ 47 × 36 × 25 cm). **16 Aralık 2026 (Adım 4A):** **Yatak A (Kontrol) = Kasa 1 (Özçiçek)**, **Yatak B (Suİz) = Kasa 2 (Can Ticaret)** olarak kesinleştirilip etiketlendi; her iki kasada güncel toprak derinliği **`15 cm`** ölçüldü (29 Kasım'dan bu yana 1 cm doğal çökme; 10 cm alt sensör için ideal). İki kasanın ortası için koli bandıyla nem geçirmez kaplanmış karton **DHT22** gölgeliği hazırlandı.
- Tohumlar sayılmadan serpildi; tohum sayısı yaklaşıktır, bu yüzden çimlenme oranı yalnızca yaklaşık verilir. Fideler iki aşamada seyreltilir; son seyreltmede iki kasada eşit sayıda bitki bırakılır (≈ 4 cm arayla), en geç A/B başlamadan (18 Aralık; A/B 21 Aralık'ta başlar). *(Son seyreltme yapılmadan E5 26 Aralık'ta başladı; aynı gün seyreltme yapılmamasına karar verildi, README §9.2.)*
- **26 Aralık 2026, E5 ilk gün sayımı (elle, soldan sağa):** Yatak A `18 + 30 + 23 + 40 = 111`, Yatak B `32 + 43 + 31 + 23 = 129`. Aynı sabah Yatak B'nin sensörleri yeniden konumlandırıldı (`S7` 5 cm, `S8` 10 cm; 08:05–08:20 TR).
- Sistem kurulana kadar iki kasa ölçü kabıyla eşit miktarda elle sulanır: üstteki 1 cm kuruyunca kasa başına ≈ 170 mL (≈ 1 mm). Her sulamanın tarihi, saati ve kasa başına mL'si kaydedilir.

## 8. Balkon kurulumu — Adana

- **Yağmur deneyi bozar.** Yağmur ölçülmeyen bir su girdisidir (P); su bütçesini ve A/B karşılaştırmasını geçersiz kılar. Adana'da yağışlı dönem Kasım–Şubat'tır ve A/B dönemi (21 Aralık – 5 Ocak) tam bu döneme denk gelir. Yataklar yağmur almamalı:
  - saçak / kapalı balkon bölümü, **veya**
  - şeffaf PE / polikarbonat örtü (yanları havalandırmalı; seçilen, 29 Kasım 2026: yarı saydam sera naylonu), **veya**
  - raflı mini balkon serası (~2.000 TL; ılık havada kapağı açık tutulmalı, aşırı ısınmaya dikkat).
- **Elektronik:** elektronik kutusu (buat) yağmur ve doğrudan güneş almayan yere konur; kablo girişleri silikonla kapatılır, kablolar kaba aşağıdan girer (damla döngüsü). Priz kaçak akım korumalı olmalı.
- **Depolar:** ışık geçirmeyen ve kapaklı 12 L kova (yosun, sivrisinek, yağmur suyu girişi). Şamandıra kovaya monte edilir; her dolumda kovanın yanına çizilen litre işaretleriyle depo hacmi elle kaydedilir.
- **Sıcaklık ve ışık:** Adana'da don riski düşük; roka sonbaharda iyi gelişir. Ekim'de öğle güneşi yatakları hızla kurutabilir: güneye bakan balkonda README'deki iç mekân varsayımı (1–3 mm/gün) aşılabilir, Aralık'ta ise ~1 mm/gün civarına düşmesi beklenir (tahmin). E2 kuruma deneyiyle kalibre edilmeli; kontrol yatağının zamanlayıcı dozu buna göre ayarlanır.
- **Sensör yerleşimi:** DHT22 iki yatağın ortasına, gölgelikli bir radyasyon kalkanı içine (beyaz, havalandırmalı küçük kap) yerleştirilir; doğrudan güneşte yanlış yüksek sıcaklık okur.

## 9. Hazırlık takvimi (güncel)

> Önceki takvimler (17 Ekim – 7 Kasım; 9 Kasım planı; 16 Kasım'daki iki turlu plan) geçerliliğini yitirdi. 23 Kasım 2026'da tek ekime geçildi (gerekçe README §9.2). Güncel takvim proje sitesindedir, görevler GitHub issue'larında tutulur; özeti aşağıdadır.

| Dönem | Donanım ve tesisat | Yazılım |
| :--- | :--- | :--- |
| **23 – 30 Kasım** | Yataklar hazırlandı (kasa, astar, toprak); **ekim 29 Kasım'da yapıldı** (sistem kurulana kadar ölçü kabıyla eşit elle sulama ve kayıt; bkz. §7); sensörlere oje | Sözleşme v1, test hattı, Bridge PoC (yazılım planı Faz 0) |
| **1 – 16 Aralık** | Tezgâh testleri ve Bridge PoC (7 Aralık), çekirdek doğrulaması (9 Aralık), akış kalibrasyonu (10 Aralık, §6.2), v2.0 testi ve 8× v1.2 siparişi (11–12 Aralık); **14–16 Aralık:** kalıcı tesisat/buat, sızdırmazlık testi, kasa derinlik/etiket, DHT22 yerleşimi ve tam MCU güvenlik sketch'i | Gerçek veri hattı (SQLite), kural tabanlı sulama modülleri (Faz 1–2) ve gölge modda model/pano (Faz 3) |
| **17 Aralık** | 8× yeni **v1.2** teslimatı: multimetreyle besleme/çıkış (`≤ 3,3 V`) ve kararlılık testi, 4 özdeş sensör seçimi, **E1** gravimetrik kalibrasyon | `config/calibration.yaml` değerlerinin işlenmesi |
| **18 Aralık** | **M1 + M2:** 4× v1.2 sensör toprakta, SQLite gerçek veri (`is_synthetic=false`); iki yatakta kural tabanlı sulama + **E3** güvenlik testleri; seyreltme ve donanım sabitleme *(14 Aralık revizyonu)* | Uçtan uca doğrulama, **E2** kuruma eğrileri |
| **19 – 20 Aralık** | 24 saatlik kararlılık testi; **20 Aralık kod ve donanım dondurma (M4)** | Son kontroller; `v1.0-freeze` etiketi |
| **21 Aralık – 5 Ocak** | **E5** A/B tam veri (16 gün); **6 Ocak hasat** | Dokümantasyon, video |
| **7 – 17 Ocak** | Analiz ve sonuçların yayını (7–10 Ocak); yayın dönemi 17 Ocak'ta biter | **E6**, grafikler, yayın |

Sorumlular ekip içinde belirlenir; atama GitHub issue'larında yapılır.

## 10. Açık noktalar

- [x] **Kenar yalıtımı (v1.2):** Seçilen 4 sensörün kart kenarları 18 Aralık 2026'da şeffaf oje ile yalıtıldı (üst elektroniğe sürülmedi)
- [x] Yeni **v1.2** kapasitif sensörlerin testi ve **E1** gravimetrik kalibrasyonu (`S2/S3/S7/S8`, 16–19 Aralık 2026, bkz. §6.2; `app/settings.toml`'a işlendi)
- [x] **DHT22 + hortum delikleri + M1 canlı doğrulama (20 Aralık 2026):** DHT22 gölgelikle sera tavanına bağlandı (`D12`, `3,3 V`, `UNO_GND`), damlatma delikleri açıldı, 2 bozuk jumper değiştirildi, `deploy.sh` çalıştırılıp gerçek SQLite + `TANK_LOW` + `4 L` `tank=1` doğrulandı (bkz. §6.2)
- [ ] **Kalan akış & hidrolik düzeltmeleri (20 Aralık akşam/sonrası):** Kova A suyunu yenileme (toprak kaçtı) ve `YF-S401 A` temizlik/değişim (`100 mL`'de `3` darbe); B hattı debisini düzeltme (`≈ 0,135 L/dk`); ardından geçici olarak doğrulanan `1 kHz / N=8` filtrenin `uno-q-app/sketch/sketch.ino`'ya ve güncel `settings.toml` + `docs/sema/buat.html`'e işlenmesi (bkz. §6.2)
- [x] MOSFET kartının 3,3 V sinyalle tam açılıp açılmadığı, şamandıranın hangi konumda kapandığı, akış sensörünün yön oku (7 Aralık 2026: doğrulandı, bkz. §6.2)
- [x] 30 mA kaçak akım koruması doğrulandı (15 Aralık 2026: ev sigorta panosunda Schneider Electric Easy9 `EZ9R05440`, 40 A / 30 mA)
- [ ] UNO Q USB-C güç gereksiniminin resmi datasheet'ten doğrulanması *(D2/D3 ve A0–A3 pinlerinin tümü 3,3 V'ta doğrulandı)*
- [x] 4×6 mm hortumun YF-S401 ağızlarına uyumu doğrulandı (10 Aralık 2026; çekvalf ağzı teflon bantla kalınlaştırılarak sızdırmazlık sağlandı)
- [x] YF-S401'in 3,5 mm girişiyle gerçek pompa debisi ölçüldü (10 Aralık 2026): çekvalfle **0,40–0,41 L/dk** (> 0,30 L/dk alt sınır, bkz. §6.2)
- [ ] Balkonun yönü ve yağmurdan korunan alanın boyutu
- [ ] Yayın lisansı: GitHub deposu açıldı (`github.com/Berceste-Team/Su-z`); yalnızca `LICENSE` dosyası eklenecek (kaynak kod MIT, dokümantasyon ve veri CC BY 4.0 önerildi)

## Kaynaklar

- Robotistan ürün sayfaları (20.10.2026): tablolardaki bağlantılar
- Kapasitif sensör: [Robocombo](https://robocombo.com/kapasitif-toprak-nem-sensoru-higrometre-3237) (ilk planda [direnc.net](https://www.direnc.net/kapasitif-toprak-nem-sensoru))
- YF-S401 teknik bilgi: [DFRobot wiki](https://wiki.dfrobot.com/sen0216/)
- UNO Q pin gerilimleri (üçüncü taraf, doğrulanmalı): [etechnophiles](https://www.etechnophiles.com/?p=22458) · [52Pi](https://docs.52pi.com/md/kz-0092/kz-0092/)
- Hava verisi: [Open-Meteo](https://open-meteo.com/) (radyasyon, ET₀) · Hargreaves yöntemi: FAO-56, Bölüm 3
- Kasa: [Trendyol 40×60](https://www.trendyol.com/40-x-60-sepet-x-c104221-a92-v23999) · Mini sera: [Idefix](https://www.idefix.com/missidea-portatif-balkon-ve-bahce-bitki-yetistirme-serasi-p-20704716)
