# Suİz — Yazılım Planı ve Durum Raporu

23 Kasım 2026 · @Aysima · Durum bilgisi 25 Aralık 2026 · Plan revizyonu 25 Aralık 2026 (B2 sadeleştirmesi)

## 1. Amaç ve kapsam

Yazılım ekibi, UNO Q'nun **Linux tarafında Python ile çalışan** bölümü yazar: veriyi almak, kaydetmek, kontrol etmek, sulama kararını üretmek ve panoda göstermek. Sensörleri okuyan ve pompayı süren MCU kodu donanım tarafındadır; iki taraf §4'teki veri sözleşmesiyle konuşur.

**Tek ekim yapılır.** İkinci bir tur olmadığı için yanlış kurulmuş bir sistemi düzeltme şansı yoktur. Bu yüzden aynı ekimin ilk dönemi **deneme verisi** için kullanılır (kalibrasyon, kuruma eğrileri, kural tabanlı sulama, modelin gölge modda denenmesi). Sistem doğrulanıp kod dondurulduktan sonra aynı bitkiler üzerinde **tam veri** (Yatak A zamanlayıcı, Yatak B Suİz) toplanır ve yayımlanır.

## 2. Genel mimari ve veri akışı

```mermaid
flowchart LR
    MOCK["Mock üretici<br/>şimdilik veri kaynağı"] --> ADP
    REAL["Gerçek veri<br/>Bridge · suiz_reading"] -.-> ADP
    ADP["Adaptör<br/>→ Measurement"] --> DB["SQLite kayıt<br/>is_synthetic ayrımı"]
    DB --> QC["Kalite kontrolü<br/>aralık, hız, donma"]
    QC --> FC["Nem tahmini<br/>1/3/6 saat"]
    FC --> POL["Politika + bütçe<br/>kural, zamanlayıcı, mm"]
    POL -->|"suiz_irrigate"| MCU["MCU güvenlik kapısı<br/>isteği onaylar, pompayı açar"]
    DB --> PANO["Pano<br/>FastAPI · port 8000"]
 
    classDef done fill:#e7f1fb,stroke:#2f6fb3,stroke-width:2px;
    classDef hw stroke-dasharray: 5 4;
    class MOCK,ADP,DB done;
    class MCU hw;
```

Bir ölçüm soldan sağa ilerler: kaydedilir, kontrol edilir, tahmine girer, karara dönüşür. **Şu an veri kaynağı mock üreticidir.** Gerçek veri geldiğinde yalnızca kaynak değişir; adaptörden sonraki her adım aynı kalır.

| Adım | Ne yapar | Örnek |
| --- | --- | --- |
| 1. Veri kaynağı | Şimdi: mock üretici sahte ölçüm üretir. Sonra: MCU 60 saniyede bir Bridge ile `suiz_reading` gönderir (§3–4). | Yatak B, 5 cm sensör: ADC 2150 |
| 2. Adaptör | Gelen kaydı ortak `Measurement` biçimine çevirir; ham ADC'yi kalibrasyonla % neme dönüştürür. Mock ve gerçek veri için iki ayrı adaptör vardır, çıktıları aynıdır. | `soil_5cm_pct = 28.4` |
| 3. SQLite kayıt | Her ölçümü kartın içindeki veritabanına yazar; mock kayıtlar `is_synthetic=true` ile işaretlidir ve raporlara girmez. | 2 yatak × 1440 kayıt/gün |
| 4. Kalite kontrolü | Ölçümün fiziksel olarak mümkün olup olmadığına bakar: aralık dışı, ani sıçrama, donma, iki derinliğin tutarsızlığı. Her sensöre 0–1 arası sağlık skoru verir; şüpheli veri karara girmez. | %21 → %91 → %24 = sıçrama |
| 5. Nem tahmini | Sulama yapılmazsa toprağın 1, 3 ve 6 saat sonra ne kadar kuruyacağını tahmin eder. | 3 saat sonra %25 |
| 6. Politika + bütçe | Tahmini, roka için sulama eşiğini ve kalan su bütçesini (mm) birlikte değerlendirir; gerekiyorsa doz hesaplayıp sulama isteği oluşturur. Yatak A için yalnızca zamanlayıcı çalışır. | Yatak B'ye 4 mm (0,68 L) |
| 7. MCU güvenlik kapısı | Donanım tarafındadır. Python pompayı doğrudan açamaz; yalnızca istek gönderir. MCU isteği depo seviyesi, azami süre, iki sulama arası bekleme ve günlük tavan kurallarına göre onaylar ya da reddeder, pompayı açar ve sonucu geri bildirir. Python çökse de pompa güvenli kalır. | Depo boş → `TANK_LOW`, ret |
| 8. Pano | SQLite'tan okur; son ölçümleri, kararları ve gerekçelerini, bütçeyi gösterir. FastAPI ile yazılır, port 8000'den açılır. | `http://berceste:8000` |

**Pano neden App Lab'de değil?** App Lab, Arduino'nun sketch'i ve Python kodunu karta yükleyip birlikte çalıştıran aracıdır. Bridge'i kullanan Python kodu (adım 1–7) bir App Lab uygulaması olarak çalışmak zorundadır; bu değişmez. Pano ise yalnızca SQLite dosyasını okuduğu için Bridge'e ihtiyaç duymaz. Bu yüzden FastAPI ile ayrı bir servis olarak yazılır: Windows'ta mock veriyle geliştirilir, kartta kendi başına çalışır ve App yeniden başlasa bile açık kalır.

## 3. Gerçek veri bağlantısı: karttan ekibe

**Karar:** Veri MCU'dan **Bridge** ile kartın Linux tarafındaki Python uygulamamıza gelir ve kartın içinde SQLite'a yazılır. Ekip, kartın bulunduğu yere gitmeden **Tailscale** özel ağı üzerinden karta bağlanır; veriyi oradan çeker ve panoyu açar. Ayrı bir "dosya gönderme" yolu kurulmaz.

```mermaid
flowchart LR
    subgraph KART["UNO Q kartı · ev Wi-Fi'ı, sürekli fişte"]
        SAHA["Saha donanımı<br/>nem, DHT22, akış, pompa"] <--> MCU["MCU · sketch.ino<br/>60 sn'de bir okur"]
        MCU -->|"Bridge: suiz_reading"| PY["Python App<br/>main.py + app/"]
        PY -->|"Bridge: suiz_irrigate"| MCU
        PY --> DB["/app/data<br/>SQLite + günlük CSV"]
        DB --> PANO["Pano servisi<br/>FastAPI · port 8000"]
    end
    KART <--> TS["Tailscale özel ağı<br/>şifreli, port açmadan"]
    TS <--> EKIP["Ekip bilgisayarları (Windows)<br/>SSH · WinSCP · tarayıcı"]
```

Ölçüm, karar ve kayıt kartın içinde kalır; ekip yalnızca okumak ve kodu güncellemek için Tailscale üzerinden bağlanır.

### 3.1 Nerede ne çalışır

- **Kart:** donanımın kurulduğu evde, ev Wi-Fi'ına bağlı ve sürekli fişte. İnternet kesilse de ölçüm, karar ve kayıt devam eder; yalnızca uzaktan erişim ve hava durumu verisi durur.
- **Suİz App'i (App Lab uygulaması):** adı `suiz`, kartta `/home/arduino/ArduinoApps/suiz/` klasöründe durur. İçinde `sketch/` (MCU kodu), `python/` (Bridge'den veriyi alan, kaydeden ve karar veren kodumuz) ve `app.yaml` vardır. "Run at startup" açıktır; elektrik gidip gelince kendiliğinden başlar.
- **Veri dosyaları:** App'in Python kodu kartta bir konteyner içinde çalışır ve yalnızca `/app` altına yazılanlar kalıcıdır ([Arduino forum](https://forum.arduino.cc/t/does-arduino-uno-q-provide-an-api-for-reading-and-writing-flash/1459430)). Bu yüzden veritabanı `/app/data/suiz.sqlite`, günlük CSV'ler `/app/data/export/` altındadır. Kartın dosya sisteminde karşılığı `~/ArduinoApps/suiz/data/`.
- **Pano servisi:** FastAPI, kartta App'ten ayrı bir servis olarak çalışır, aynı SQLite dosyasını yalnızca okur ve **port 8000**'den yayın yapar. Kart açıldığında kendiliğinden başlar.

### 3.2 Uzaktan erişim neden Tailscale?

Ekip farklı şehirlerde olduğu için "aynı Wi-Fi" koşulu sağlanamaz. Tailscale, kartı ve ekibin bilgisayarlarını internet üzerinden şifreli bir özel ağda buluşturur; modemde port açmaya gerek kalmaz, kart internete açılmaz. Kişisel plan ücretsizdir ve 6 kullanıcıya kadar sınırsız cihazı kapsar ([Tailscale fiyatlandırma](https://tailscale.com/pricing)). Ekibimiz için yeterli. Windows'ta da çalışır.

App Lab'in Network Mode'u kartı yerel ağda otomatik bulur (mDNS); farklı evlerden bu keşif çalışmayabilir. Uzaktan işler bu yüzden **SSH** ile yapılır; VS Code'un Remote - SSH eklentisiyle kartın dosyaları doğrudan düzenlenebilir.

### 3.3 Bir kerelik kurulum

1. **Kart hazırlığı (donanım tarafı):** kart App Lab ilk kurulumuyla ev Wi-Fi'ına bağlanır, varsayılan `arduino` şifresi değiştirilir. Kartın adı `berceste`'dir (ilk kurulumdan kalma; plandaki `suiz-unoq` yerine bu ad kullanılır, 7 Aralık 2026; donanım planı §6.2).
2. **Tailscale hesabı:** kart, donanım tarafının kişisel Tailscale hesabındadır. Ekip üyeleri kendi hesaplarıyla girer; kart onlarla **Share** (cihaz paylaşımı) bağlantısıyla paylaşılır ve paylaşılanlar yalnızca bu cihaza erişir (7 Aralık 2026).
3. **Kartı ağa eklemek:** kartta SSH ile Tailscale kurulur ve hesaba bağlanır. Kartın bağlantısı kendiliğinden düşmesin diye yönetim panelinde kart için "Disable key expiry" seçilir.
4. **Bilgisayarları ağa eklemek:** her ekip üyesi kendi bilgisayarına (Windows) Tailscale'i kurar, kendi hesabıyla girer ve paylaşım bağlantısını aynı hesapla kabul eder.
5. **Bağlantı testi:** herkes kendi bilgisayarından `ssh arduino@berceste` ile kartın terminaline girebilmeli. Paylaşılan cihazda kısa ad çözülmeyebilir; o zaman `tailscale status` çıktısındaki tam ad ya da `100.` ile başlayan IP kullanılır.
6. **Uygulamayı kurmak:** `suiz` App'i oluşturulur, Bridge PoC (§4.6) çalıştırılır, "Run at startup" açılır; pano servisi kurulur.

### 3.4 Günlük kullanım: veriye nasıl ulaşırız?

Tüm ekip üyeleri verinin tamamına aynı yollardan erişir.

| İhtiyaç | Yol |
| --- | --- |
| Son durumu görmek | Tarayıcıdan pano: `http://berceste:8000` (kısa ad çözülmezse §3.3 madde 5'teki tam ad ya da IP) |
| Ham veriyi analiz için almak | WinSCP veya `scp` ile `~/ArduinoApps/suiz/data/export/` altındaki günlük CSV'leri indirmek |
| Tüm veritabanını almak | Aynı yoldan `~/ArduinoApps/suiz/data/backup/` altındaki en yeni `suiz-YYYY-MM-DD.sqlite` yedeğini indirmek. Program çalışırken `suiz.sqlite` dosyasının kendisi kopyalanmaz; kopya sırasında gelen bir yazma dosyayı bozabilir (§3.5) |
| Canlı log izlemek | `ssh arduino@berceste` ile girip App loglarına bakmak |
| Python kodunu güncellemek | Main'e merge → kartta `git pull` → `scripts/deploy.sh` kodu App klasörüne kopyalar ve App'i yeniden başlatır |
| Ne döküleceğini görmek (B2, `#103`) | Kartta: `docker exec -w /app/python suiz-main-1 python -m app.plan_status`. Bekleyen öneri, nem, hava (sıcaklık, nem, VPD), son dökülen su ve Yatak B'nin kalan bütçesi. Yalnızca okur. Ayrıntı §3.6. Kartta henüz denenmedi |
| Dökülen suyu kaydetmek (B2, `#103`) | Döktükten hemen sonra: `docker exec -w /app/python suiz-main-1 python -m app.record_watering --bed B --ml 340`. `--ml` önerilen değil, **gerçekten dökülen** miktardır. Yanlış kaydı düzeltmek için `--correct-last`, iptal etmek için `--cancel-last`. Ayrıntı §3.6. Kartta henüz denenmedi |
| Bakımda otomatik sulamayı ve önerileri durdurmak (`#81`) | Kartta `cd ~/ArduinoApps/suiz/python`, sonra `python3 -m app.mode measurement-only --database ~/ArduinoApps/suiz/data/suiz.sqlite`. Ölçüm ve kayıt sürer. Bitince aynı komut `normal`, durumu görmek için `status` ile çalıştırılır. Çalışan pompayı durdurmaz; `data/suiz.sqlite.mode-lock` dosyası App çalışırken silinmez. Kartta henüz denenmedi |
| Gözetimli tek doz (M2/E3) | *B2'de kullanılmaz: öneri modunda komut pompa isteği göndermez.* Yalnızca ölçüm modu açıkken: `docker exec -w /app/python suiz-main-1 python -m app.pump_check --bed A --ml 170`. Süre sınırını denemek için `--max-run-s 10`. MCU güvenlik kuralları geçerlidir, istek ve sonuç kaydedilir. Kartta henüz denenmedi |
| Sketch'i güncellemek | App Lab ile, kartın bulunduğu yerel ağdan |
| Yatak kilidini açmak (`#76`) | *B2'de gerekmez: kilit önerileri engellemez.* Arıza giderildikten sonra: `docker exec -w /app/python suiz-main-1 python -m app.unlock --bed A`. Hem MCU'daki hem Python'daki kilidi açar, pompa çalıştırmaz. Kartta henüz denenmedi |
| Uygulamayı ayakta tutmak | Kartta bir kez: `cd ~/Su-z && bash scripts/install-keepalive.sh`. Kart açılınca uygulama kendiliğinden başlar. 2 dakikada bir denetlenir; 10 dakika yeni gerçek ölçüm gelmezse uygulama kapatılıp açılır (20 dakika arayla 3 kez, sonra 2 saatte bir). **Ölçüm modundayken hiçbir şey yapmaz;** kablo ya da su hattında çalışmadan önce ölçüm moduna geçin. Kayıt: `journalctl --user -u suiz-keepalive.service`. Kartta henüz denenmedi |

### 3.5 Yedekleme ve güvenlik

- Python uygulaması her gece bir önceki günün ölçümlerini `data/export/YYYY-MM-DD.csv` olarak yazar. CSV dosyaları ve klasörü, programdan farklı bir kullanıcının da indirebileceği izinlerle yazılır (#72). Ham veri git'e konmaz; yazılım ekibi haftalık olarak ortak bir klasöre (ör. Google Drive) kopyalar. Bu adım ileride otomatikleştirilebilir.
- **Tam veritabanı yedeği (#72, 22 Aralık 2026).** Python uygulaması açılışta ve her UTC gece yarısından sonra (Türkiye saatiyle 03:00) tüm veritabanının yedeğini `data/backup/suiz-YYYY-MM-DD.sqlite` olarak alır. Yedekte ölçüm, komut, karar, sulama sonucu, güvenlik olayı, mod geçmişi ve elle dökülen su (`manual_waterings`, düzeltme yapıldıysa `manual_watering_cancellations`, #103) tabloları vardır. SQLite'ın yedekleme işlevi program yazarken de tutarlı bir kopya çıkarır. Yedek önce geçici dosyaya yazılır, `integrity_check` ve tablo kontrolünden geçerse adını alır. Günde bir yedek alınır; aynı gün program yeniden açılırsa o günün yedeğine dokunulmaz, böylece sonradan ortaya çıkan bir sorun sağlam kopyanın üzerine yazılmaz. Son 14 günün yedeği tutulur: 11 günlük E5'in tamamı ve üç gün pay kartta kalır, bir hafta önceki duruma da dönülebilir. Yedekler giderek büyür; kaba tahminle veritabanı günde 2 MB büyürse 14 yedek toplam birkaç yüz MB eder (kartta ölçülmedi). Diskte yedek ve 256 MiB pay için yer yoksa yedek alınmaz, eski yedekler silinmez ve hata loga yazılır; yedek bir saat sonra yeniden denenir. Yedek kartın içindedir, kart bozulursa onunla gider: E5 boyunca yazılım ekibi en yeni yedeği en az haftada iki kez (ör. pazartesi ve perşembe) bilgisayara indirir; kart bozulursa en fazla son indirmeden sonraki günler kaybolur. Kartta henüz denenmedi.
- **Neden WAL yok (#72 ölçümü, 21 Aralık 2026).** Bilgisayarda kartın yaklaşık 300 katı sık yazmada da kilit hatası görülmedi. Kayıp yalnızca başka bir program 5 saniyeden uzun kilit tutunca oluştu. WAL bu durumun yalnızca bir kısmını çözüyor; program kapalıyken başka kullanıcının dosyayı okumasını engelliyor ve tek dosya kopyasında son kayıtları dışarıda bırakıyor. Bu yüzden WAL açılmadı. Runtime'ın tüm kayıtları (ölçüm, MCU olayı, komut, karar, mod değişikliği) kilit için 5 yerine 20 saniye bekler; yedek alınırken yazmalar birkaç saniye bekleyebilir ve bir komut yanıtı ya da bakım için ölçüm modu komutu bu yüzden düşmemelidir.
- **Yedekten geri yükleme.** Yedek, alındığı andan sonraki kayıtları ve dozları bilmez: program yeniden açıldığında aynı zaman diliminin dozunu tekrar isteyebilir ve `req_id` değerleri tekrar eder. Bu yüzden:
  1. Programı durdurun: `arduino-app-cli app stop user:suiz`.
  2. `~/ArduinoApps/suiz/data/` içinde `suiz.sqlite` dosyasını silmeyin, adını değiştirin (ör. `suiz.sqlite.eski-2026-12-22`). Yanında `suiz.sqlite-journal` varsa onu da aynı adla saklayın.
  3. Yedeği kopyalayın: `cp backup/suiz-YYYY-MM-DD.sqlite suiz.sqlite`. Sahibi ve izinleri eski dosyayla aynı olmalı (`ls -l` ile karşılaştırın).
  4. Program açılmadan ölçüm modunu açın (#81): `cd ~/ArduinoApps/suiz/python`, sonra `python3 -m app.mode measurement-only --database ~/ArduinoApps/suiz/data/suiz.sqlite`. Yedekteki mod, yedeğin alındığı andaki moddur; bu yüzden geri yüklemeden sonra açılır. `suiz.sqlite.mode-lock` dosyasına dokunmayın.
  5. Programı başlatın, loglarda ölçümlerin kaydedildiğini görün. Bir sonraki sulama saatinin tolerans süresi (07:00–09:00 veya 18:00–20:00) geçince, 6. maddeyi de yaptıktan sonra aynı komutu `normal` ile çalıştırıp normale dönün.
  6. **Elle dökülen suları tamamlayın (B2, #103).** Yedekten sonra dökülen sular yeni dosyada yoktur; girilmezse Yatak B'nin bütçesi olduğundan dolu görünür ve gereksiz öneri çıkabilir. `normal`'e dönmeden önce her birini `record_watering` ile yeniden girin (miktarlar eski dosyadadır; iptal edilmiş kayıtları girmeyin). Komut, kaydı girildiği saatle yazar: toplam bütçe doğru olur, 72 saatlik pencere ve 60 dakikalık bekleme geç başlar. Analizde gerçek saatler için eski dosya kullanılır.
  7. Eski dosyayı analiz için saklayın; yedekten sonraki kayıtlar yalnızca orada vardır.
- Kart internete doğrudan açılmaz (port yönlendirme yok); erişim yalnızca Tailscale'deki ekip üyelerine açıktır.
- **Yedek plan:** Tailscale kurulamazsa donanımcı günlük CSV'leri ortak klasöre elle yükler; pano yalnızca onun evinden görülür.

### 3.6 E5'te günlük sulama: öneri modu (B2, #103)

Pompalar söküldüğü için kart MCU'ya sulama isteği göndermez; ne kadar su döküleceğini **önerir**, su mezürle elle dökülür ve kaydedilir. Mod `app/settings.toml` içindeki `[control] advisory = true` ayarıdır. Ekip `app.mode` komutuna üçüncü bir mod eklemek yerine bu dosyayı seçti (25 Aralık 2026): yeniden başlatma ya da mod değişikliği pompa isteklerini geri açamaz.

> **30 Aralık 2026'dan itibaren aşağıdaki öneri adımları yalnızca Yatak B içindir.** Yatak A'ya, `plan_status` ne yazarsa yazsın, 18:00 ile gece yarısı arasında tek seferde 340 mL dökülür ve `--ml 340` ile kaydedilir. Son doz 5 Ocak akşamıdır.

**Her sulamada:**

1. `app.plan_status` ile bakın. `POUR 340 mL` gibi bir satır varsa dökülecek su odur; `Nothing to pour now` yazıyorsa su dökülmez.
2. Suyu mezürle ölçüp dökün.
3. Hemen `app.record_watering` ile gerçekten dökülen miktarı kaydedin. Kayıt, komutun çalıştığı saatle yazılır.
4. `app.plan_status` ile önerinin kalktığını görün.

**Öneriler ne zaman çıkar?**

| Yatak | Öneri |
| --- | --- |
| A (sabit takvim) | Her gün 07:00 ve 18:00'den sonraki ilk kararda (en geç 10 dakika içinde) 170 mL (1 mm). Nem değerine bakmaz. *30 Aralık'tan itibaren dikkate alınmaz* |
| B (Suİz kuralı) | Nem ortalaması `%40` veya altındaysa 340 mL (2 mm); toplam bütçe ve 72 saatlik üst sınır izin veriyorsa |
| B (yedek doz) | İki nem sensörü de **24 saatten uzun** süre şüpheliyse A'nın saatlerinde 170 mL (1 mm); aynı bütçeye tabi (#105) |

**Kurallar:**

- **Yalnızca en son öneri dökülür.** `plan_status` yatak başına en fazla bir öneri gösterir. Öneri, su kaydedilene kadar bütçeden düşmez.
- Yatak B'de su kaydedildikten sonra 60 dakika (`settle_min`) yeni öneri çıkmaz; yedek doz da bekler (Hilal'in #110 incelemesi).
- *(29 Aralık'a kadar)* Yatak A'da öneri çıkmadan su dökülmez: 06:58'de dökülen su 07:00 önerisini kapatmaz. 07:00 ile önerinin çıkışı arasında kaydedilen su o saatin önerisini kapatır; kayıt 2 saatlik süre içinde iptal edilirse o karar da süre içindeyse öneri sonraki kararda (en geç 10 dakika) çıkar (#113).
- Tek kayıt en fazla 1000 mL olabilir (`[control] max_manual_ml`, #113); fazlası hatalı giriş sayılıp reddedilir.
- Kaydedilen miktar önerilenden az olsa da öneri kapanır. Suyun tamamını döktükten sonra tek kayıt girin.
- **Yanlış kayıt düzeltilir, ikinci bir kayıtla dengelenmez.** Komutlar yalnızca o yatağın **son** kaydını değiştirir:
  - Miktar yanlışsa: `app.record_watering --bed B --ml 340 --correct-last`. Dökme saati aynı kalır.
  - Kayıt iki kez ya da yanlış yatağa girildiyse: `app.record_watering --bed B --cancel-last`; yanlış yataksa sonra doğru yatağa yeniden kaydedin.
  - Komutun yazdığı saate bakın: bugünkü suyu hiç kaydetmediyseniz son kayıt dünküdür ve o değişir.
  - Yanlış kayıt silinmez; veritabanında iptal edilmiş olarak (`manual_watering_cancellations`) durur, bütçeye ve bekleme süresine girmez. Analizde de yalnızca iptal edilmemiş kayıtlar kullanılır.
- **Ölçüm modunda (`measurement-only`) öneri çıkmaz.** Mod 07:00 ya da 18:00'de ölçüm modundaysa, sonradan `normal`'e dönülse bile Yatak A'nın o saatteki dozu önerilmez.
- **Öneri çıktıysa önce suyu döküp kaydedin, sonra bakıma geçin.** Su kaydedilmeden ölçüm moduna geçilirse, kısa süreli de olsa bekleyen öneri iptal olur (Hilal'in #111 incelemesi). Yatak A'nın o dozu yeniden önerilmez; Yatak B hâlâ kuruysa bir sonraki kararda yeni öneri çıkar.
- **İlk hafta sonu (26–27 Aralık 2026) dozlar iki saatte toplanır.** Süleyman cumartesi öğleden sonra yola çıkıp pazar akşamı döndüğü için Yatak A yalnızca **cumartesi 07:00** ve **pazar 18:00**'de sulanır, her birinde 340 mL (2 mm). Cumartesi 18:00 ve pazar 07:00 için öneri çıkmaz. İki günün toplamı değişmez (680 mL = 4 mm); 28 Aralık'tan itibaren normal düzen (2 × 170 mL) sürer. Ayar: `[[timer.slot_doses]]`. Yatak B'nin kuralı ve bütçesi aynıdır; bu arada B için öneri çıkarsa pazar akşamı dökülür. Sonuçlarda "sabit takvimden önceden planlanmış sapma" olarak raporlanır.
- **Deney bitince öneri durur:** Yatak A'nın son önerisi 5 Ocak 18:00'dedir, son dozu o gün gece yarısına kadar dökülür; `[timer] end` (6 Ocak 00:00) sonrasında öneri çıkmaz, hasat sabahı su dökülmez. Yatak B'nin bütçe dönemi de aynı anda biter. Ölçüm ve kayıt sürer.
- Uygulama sulama saatinden sonraki 2 saat (`grace_min`) boyunca kapalı kalırsa A'nın o dozu kaçırılmış sayılır, sonradan önerilmez.
- *(29 Aralık'a kadar)* **Yatak A'nın dozu en geç 2 saat gecikmeyle dökülür (25 Aralık 2026):** 07:00 dozu 09:00'a, 18:00 dozu 20:00'ye kadar. Sonrasında `plan_status` dozu göstermez, atlandığını yazar; o doz dökülmez ve sonraki dozla birleştirilmez. Gerekçe: kaçırılan sulama saatleri için kodda zaten aynı sınır var (`grace_min`, #55). Yatak B'nin önerisinde bu sınır yoktur; ölçülen neme dayanır ve kural değiştirene kadar geçerlidir.
- **Yatak A günde tek seferde 340 mL alır (30 Aralık 2026 kararı; yukarıdaki 2 × 170 mL düzeninin, öneriyi bekleme kuralının ve 2 saatlik gecikme sınırının yerine geçer).** Su 18:00 ile gece yarısı arasında dökülür ve `--ml 340` ile kaydedilir; dökülemeyen günün suyu ertesi güne eklenmez. Karttaki ayarlar değiştirilmedi: `plan_status` 07:00 ve 18:00'de 170 mL önermeyi ya da dozun atlandığını yazmayı sürdürür, bu satırlar Yatak A için dikkate alınmaz. Analizde kart önerileri değil, iptal edilmemiş `manual_waterings` kayıtları kullanılır. Gerekçe: README §9.2.

**Sağlık kontrolü.** Normal modda MCU'ya istek göndermeden önce taze veri ve heartbeat aranır (#68). Öneri modunda istek gönderilmediği için bu kontrol atlanır; yalnızca DHT22'nin susması önerileri durdurmaz. Yatak B'nin kuralı kendi nem verisinin tazeliğine yine bakar: hiç nem verisi gelmezse B için öneri çıkmaz. Karar 30 dakikadan uzun süre gelmezse `plan_status` uyarı yazar.

**VPD (buhar basıncı açığı).** Havanın ne kadar kuru olduğunu gösterir; DHT22'nin sıcaklık ve neminden hesaplanır (`app/climate.py`, FAO-56 denklem 11). Yalnızca bilgi amaçlıdır, Yatak B'nin kararına girmez (#105 kuralında yoktur). Ayrıca kaydedilmez; sıcaklık ve nem kaydından sonradan hesaplanabilir.

## 4. Veri sözleşmesi v1: mesaj adları ve alanlar

Bu bölüm donanımcı ile yazılım ekibinin ortak referansıdır. **Sketch ve Python aynı adları, aynı sırayla kullanır.** Sözleşmenin tek kaynağı bu bölümdür; Python'daki karşılığı `app/ingest/contract.py`'dir. Donanım tarafı onaylayana kadar düzeltmeler `v=1` içinde yapılır; onaydan sonra bir alanın ya da anlamın her değişikliği `v` numarasını artırır.

**24 Kasım 2026 düzeltmeleri** (komutlar yazılmadan önce eksik kalan kurallar; donanım onayı bekliyor): `suiz_irrigate` hacmi mL yerine akış darbesi olarak gönderir (§4.1 madde 4 ile çelişiyordu), `req_id` ve süre sınırı kuralları yazıldı, kilit ve `suiz_reset_lock` tanımlandı, DHT okunamazsa iki değer de `-1` olur (§4.3–4.5). Donanım tarafının kararını bekleyen maddeler ⏳ ile işaretli ve §4.7'de toplandı.

**26 Kasım 2026, donanım incelemesi (PR #10):** §4.7'deki kararlar yazıldı (tek pompa, günlük tavan, yedek modda sulama yok); ADC çözünürlüğü, aralık dışı eşikleri, şamandıra filtresi, pompa çalışırken DHT ve nem kuralları ve açılış durumu eklendi (§4.1, §4.2, §4.3, §4.6). Doz süresi düzeltildi. Yedek kural kararı proje sitesine ve README §5, §8'e de işlendi.

**28 Kasım 2026, donanım kararları (#11):** aralık dışı nem sensöründe ham ADC gönderilir, `-1` yalnızca okunamayan değer içindir (§4.1 madde 6, §4.2); `suiz_irrigation_result` yalnızca kabul edilen istekler için gönderilir, `"rejected"` değeri kalktı (§4.3); 60 sn sınırı kalır, büyük dozları Python böler (§4.7 madde 5).

### 4.1 Genel kurallar

1. Tüm Bridge fonksiyon adları `suiz_` ile başlar.
2. Argümanlar tablodaki **sırayla** gönderilir. İlk argüman her zaman `v` (sözleşme sürümü, şimdilik `1`).
3. Bir Bridge mesajı en fazla 256 bayt olabilir; bu yüzden her yatak ayrı mesajla gönderilir ([mischianti.org](https://mischianti.org/arduino-uno-q-bridge-how-python-and-the-stm32-sketch-talk-call-notify-provide/)).
4. **MCU ham değer gönderir** (ADC sayısı, akış darbesi). Yüzde nem ve litre Python'da kalibrasyon dosyasıyla hesaplanır; kalibrasyon değişince sketch yeniden yüklenmez.
5. **Zaman damgasını Python atar** (UTC). MCU yalnızca `up_ms` (açılıştan beri milisaniye) gönderir; sıra ve kayıp mesaj tespiti `seq` ve `up_ms` ile yapılır.
6. Okunamayan sayısal değer `-1` olarak gönderilir ve ilgili durum alanı `1` olur. Python bunu `None` olarak kaydeder. Değer okunabildiği hâlde aralık dışındaysa (nem sensörleri, §4.2) durum alanı yine `1` olur ama `-1` yerine **ham değer** gönderilir.
7. Örnekleme süresi sketch'te tek bir sabittir: `SAMPLE_PERIOD_S = 60`. Sulamadan sonraki 15 dakika `30` saniyeye iner. Açılıştan ilk heartbeat'e kadar `10` saniyedir; Python heartbeat'i ancak A, B ve ENV ölçümlerini alınca başlattığı için bu, açılıştaki gereksiz `HEARTBEAT_LOST` olayını önler (#75). Değiştirmek sözleşme değişikliği sayılmaz.
8. **Açılış:** sketch `setup()`'ın ilk satırlarında pompa pinlerini (D10, D11) `OUTPUT` ve `LOW` yapar; pompalar kapalı başlar. İlk heartbeat gelene kadar her sulama isteği `BUSY` ile reddedilir (#75).
9. **Döngü beklemez:** sketch'in ana döngüsünde uzun bekleten kod (`delay()` gibi) bulunmaz; süreler `millis()` ile ölçülür. Akış darbeleri kesmeyle sayılamazsa yedek yöntem döngüde yaklaşık 1 ms'de bir yoklamadır (§4.7 madde 4) ve bu yalnızca döngü beklemezse çalışır.
10. **Pompa kontrolü haberleşmeyi beklemez (#74).** Linux tarafı okumazsa Bridge mesajı ana döngüyü bekletebilir. Bu yüzden bütün durdurma koşulları (hedef, akış yok, süre sınırı, şamandıra, heartbeat) ayrı ve öncelikli bir iş parçacığında 5 ms'de bir denetlenir. Pompa orada kapatılır; mesajlar sıraya alınır ve ana döngü tarafından sonra gönderilir. `suiz_safety` ve sonuç mesajları bu yüzden geç gelebilir, ama `up_ms` ve `run_ms` olayın gerçek anını gösterir. Haberleşme çok uzun takılıp sıra dolarsa yeni güvenlik olayları düşebilir, sulama sonucu düşmez. İş parçacığı başlatılamaz ya da 1 saniye susarsa istekler `BUSY` ile reddedilir. Aynı iş parçacığı donanım watchdog'unu besler: yazılım çökerse MCU yaklaşık 8 saniyede sıfırlanır ve pompalar kapanır. Kartın yükleyicisi bundan sonra bekler; ölçüm ve sulama ancak `arduino-app-cli app start` ile yeniden başlar, o zamana kadar `BOOT` da gelmez. Heartbeat kaybı MCU'yu sıfırlamaz, heartbeat gelince kendiliğinden toparlanır. Watchdog kartta henüz denenmedi.
11. **Akış darbesi süzgeci (#88).** Akış pini her kenarda kesme üretir ve bir önceki seviyenin ne kadar sürdüğü ölçülür. Yalnızca en az 200 µs süren seviye geçerlidir; geçerli LOW'dan geçerli HIGH'a geçiş bir darbedir. 20 Aralık'ta ölçülen pompa parazitleri 3–6 µs, beklenen en kısa gerçek seviye yaklaşık 4 ms'dir. 1 kHz örnekleme (N=4) yerine bu yöntem seçildi: ek zamanlayıcı gerektirmez ve seviyenin süresini doğrudan ölçer. Kartta pompa ve mezürle henüz doğrulanmadı.

**Ölçüm sıklıkları doğru mu?** Evet. Toprak nemi saatler içinde değiştiği için 60 saniye gereğinden sıktır ama zararı yoktur: sulamanın toprağa inişini dakika dakika gösterir ve veri hacmi küçüktür (2 yatak × 1440 = 2880 satır/gün). **15 saniye bir ölçüm değildir;** Python'un MCU'ya gönderdiği "çalışıyorum" sinyalidir (heartbeat).

| Ne | Sıklık | Neden uygun |
| --- | --- | --- |
| Toprak nemi, 5 ve 10 cm | 60 sn, 9 okumanın medyanı | 15 cm'lik kasada kuruma günde birkaç puandır. Medyan tekil sıçramaları süzer. Model ve karar 10 dakikalık ortalamalarla çalışır. |
| Sulamadan sonraki 15 dk | 30 sn | Suyun önce 5 cm'ye, sonra 10 cm'ye inişi dakikalar içindedir. Bu sıklık "su gerçekten kök bölgesine ulaştı mı?" sorusunu cevaplar. |
| Hava sıcaklığı ve nemi | 60 sn | Bitki su tüketimi (ET) saatlik ölçekte hesaplanır; dakikalık veri fazlasıyla yeterlidir. |
| Akış sensörü | Darbeler MCU'da kesmeyle sürekli sayılır; toplam 60 sn'de bir ve her sulamanın sonunda gönderilir | Darbe kaçırılırsa hacim eksik çıkar; bu yüzden sayma işi MCU'dadır, Python yalnızca toplamı okur. |
| Şamandıra | MCU'da sürekli izlenir; 60 sn'de bir raporlanır | Depo boşalınca kilit Python'u beklemeden anında devreye girer. |
| Heartbeat (ölçüm değil) | 15 sn; 60 sn gelmezse güvenli mod | Python'un çalıştığını gösterir. Art arda 3 kaçırmayı tolere eder, 4.'de pompa kapanır. |
| Sulama kararı | 10 dk | Bitkinin su ihtiyacı saatlik ölçekte değişir; daha sık karar aynı sonucu tekrarlar. |

**Tarla gözüyle dikkat edilecekler:**

- **Zamanlayıcı dozu.** Yaklaşık 0,17 m²'lik yatakta 1 mm su yaklaşık 170 mL'dir. 10 Aralık 2026'da ölçülen **0,40–0,41 L/dk** debide bu doz yaklaşık **25 saniye** sürer ve **322–335 darbeye** karşılık gelir (bkz. §4.7 madde 5).
- **Kapasitif sensörler sıcaklıktan etkilenir:** balkonda gece-gündüz farkı okumada günlük dalgalanma yaratabilir. Kuruma eğrileri sıcaklıkla birlikte kaydedilir; dalgalanma büyükse sıcaklık düzeltmesi eklenir.
- **Roka eşikleri başlangıçta tahmindir:** sulama eşiği ve hedef nem `crops/roka.yaml`'da tutulur ve deneme verisiyle (kalibrasyon ve kuruma eğrileri) ayarlanır. Tek ekim olduğu için bu ayar tam veri dönemi başlamadan bitmiş olmalıdır.

### 4.2 MCU → Python: `suiz_reading`

`Bridge.notify`, her yatak için ayrı, her örnekleme periyodunda. Python `Bridge.provide("suiz_reading", ...)` ile karşılar.

| # | Alan | Tip | Anlam |
| --- | --- | --- | --- |
| 1 | `v` | int | Sözleşme sürümü: 1 |
| 2 | `bed` | str | `"A"` veya `"B"` |
| 3 | `seq` | int | Yatak başına artan sayı (açılışta 0) |
| 4 | `up_ms` | int | MCU açılışından beri ms |
| 5 | `soil5_adc` | int | 5 cm sensör, 9 okumanın medyanı, 12 bit (0–4095; sketch `analogReadResolution(12)` çağırır). Aralık dışındaysa ham değer, okunamıyorsa `-1` |
| 6 | `soil10_adc` | int | 10 cm sensör, aynı kural |
| 7 | `soil5_st` | int | 0 normal, 1 aralık dışı (kopuk ya da kısa devre): medyan ADC < 50 ya da > 4000. Eşikler sketch'te sabittir |
| 8 | `soil10_st` | int | 10 cm için aynı kod |
| 9 | `flow_pulses` | int | Açılıştan beri toplam akış darbesi; sıfırlanmaz |
| 10 | `tank_ok` | int | Şamandıra: 1 su var, 0 su yok. Yalnızca yaklaşık 2 saniye boyunca aynı kalırsa değişir; mikrosaniyelik parazit süreyi baştan başlatmaz (pompa suyu çalkalarken gereksiz `TANK_LOW` olmasın diye). Kontak su varken kapalıdır; tel koparsa "su yok" okunur |
| 11 | `pump_on` | int | 1 pompa şu an çalışıyor, 0 kapalı |

**Aralık dışı ve kopuk sensör (28 Kasım 2026 kararı, #11):** MCU aralık dışını (ADC < 50 ya da > 4000) yakaladığında `st = 1` ile **ham ADC değerini** gönderir; `-1` yalnızca değer gerçekten okunamadığında kullanılır. Gerekçe: kopuk kablo ya da GND kısası (≈ 0) ile 3,3 V kısası (≈ 4095) kayıtta birbirinden ayrılır ve sketch'te özel durum gerekmez. Python `st = 1` olan değeri nem hesabına ve karara almaz. `st = 0` ise ADC 50–4000 aralığındadır (`contract.py` karşılığı #12). Kopan bir sensör kablosunda analog giriş boşta kalıp aralık içinde rastgele değerler okuyabilir; bunu MCU her zaman yakalayamaz, Python kalite katmanı (`spike`, `freeze`) yakalar.

### 4.3 MCU → Python: `suiz_ambient`, `suiz_irrigation_result`, `suiz_safety`

| Mesaj | Ne zaman | Alanlar (sırayla) |
| --- | --- | --- |
| `suiz_ambient` | Her periyotta bir kez (DHT22 iki yatağa ortak) | `v`, `seq`, `up_ms`, `air_temp_c` (float), `air_rh_pct` (float), `dht_st` (0 normal, 1 okunamadı). `dht_st = 1` ise `air_temp_c` ve `air_rh_pct` **ikisi de** `-1` gönderilir; böylece gerçek −1 °C ile "okunamadı" karışmaz. Pompa çalışırken DHT22 okunmaz (kütüphane okuma sırasında kesmeleri birkaç ms kapatır, akış darbesi kaçabilir); o periyodun okuması pompa durunca yapılıp gönderilir |
| `suiz_irrigation_result` | Kabul edilen (`"OK"` dönülen) her sulama bittiğinde, tam olarak bir kez. Reddedilen istek için gönderilmez; ret, `suiz_irrigate`'in anında döndürdüğü koddur (28 Kasım 2026 kararı, #11) | `v`, `req_id` (int), `bed`, `result` (`"done"` ya da `"aborted"`), `reason` (kod, §4.5), `run_ms` (int; pompanın açık kaldığı süre), `pulses` (bu sulamadaki darbe) |
| `suiz_safety` | Güvenlik olayı anında | `v`, `bed` (`"A"`, `"B"` ya da genel olaylar için `"-"`), `code` (§4.5), `up_ms` |

### 4.4 Python → MCU

| Fonksiyon | Tür | Alanlar (sırayla) | Dönüş |
| --- | --- | --- | --- |
| `suiz_irrigate` | `Bridge.call`; sketch `provide_safe` ile karşılar | `v`, `req_id` (int), `bed`, `target_pulses` (int), `max_run_s` (int) | Hemen `"OK"` ya da ret kodu (§4.5); MCU sulamanın bitmesini beklemeden cevap verir. Sonuç ayrıca `suiz_irrigation_result` ile gelir |
| `suiz_heartbeat` | `Bridge.notify`, 15 saniyede bir | `v`, `seq` | Yok. MCU 60 saniye heartbeat almazsa pompayı kapatır, güvenli beklemeye geçer ve `HEARTBEAT_LOST` gönderir. Güvenli beklemede pompa hiç çalışmaz; ilk heartbeat'te normal moda dönülür (§4.7 madde 3) |
| `suiz_reset_lock` | `Bridge.call` | `v`, `bed` | `"OK"` (kilit açıldı ya da zaten açıktı) ya da `BAD_ARGS`. Yalnızca kullanıcı isteğiyle çağrılır; Python kendiliğinden çağırmaz |

**`suiz_irrigate` kuralları**

1. **Hacim darbe olarak gönderilir.** Python, istenen hacmi kalibrasyon dosyasındaki "litre başına darbe" değeriyle `target_pulses`'a çevirir. MCU hesap yapmaz: pompayı açar, bu sulamada saydığı darbe `target_pulses`'a ulaşınca kapatır. Böylece kalibrasyon yalnızca Python'da kalır (§4.1 madde 4) ve istek ile sonuç (`pulses`) aynı birimdedir.
2. **Süre sınırı:** MCU, `max_run_s` ile kendi sabit sınırından (60 sn, README §8) **hangisi küçükse** onu uygular. Süre dolduğunda hedefe ulaşılmamışsa sulama `aborted` / `MAX_RUNTIME` ile biter.
3. **`req_id`:** Python üretir; 1'den başlar, her istekte artar, Python yeniden başlasa da tekrar etmez (Python'da kalıcı kayıttan gelir). 32 bit işaretli tam sayıya sığar. MCU bu sayıyı yorumlamaz, yalnızca `suiz_irrigation_result` içinde aynen geri gönderir.
4. **Tekrar deneme yok:** `Bridge.call` hata verir ya da zaman aşımına uğrarsa Python aynı isteği kendiliğinden tekrar göndermez (MCU ilk isteği almış olabilir; tekrar, çift sulama demektir). Bir sonraki karar döneminde politika durumu yeniden değerlendirir. **İstisna:** `BUSY` ile reddedilen istek MCU'ya ulaşmış ama uygulanmamıştır; Python onu bir sonraki karar döneminde yeni bir `req_id` ile yeniden ister. Böylece örneğin Yatak B sulanırken Yatak A'nın zamanlayıcı dozu kaybolmaz.
5. **`BAD_ARGS`:** `v ≠ 1`, `bed` `"A"` ya da `"B"` değil, `target_pulses ≤ 0` ya da `max_run_s ≤ 0` ise istek reddedilir.
6. **`MIN_INTERVAL`:** 20 dakika, o yatakta pompanın en son **durduğu** andan sayılır. Reddedilen istekler sayılmaz. MCU açıldıktan sonraki ilk istek bu kurala takılmaz.
7. **Yarıda kesilen sulama:** Pompa çalışırken depo boşalırsa sulama `aborted` / `TANK_LOW`, heartbeat kaybolursa `aborted` / `HEARTBEAT_LOST` ile biter. Kabul edilen (`"OK"` dönülen) her istek için tam olarak bir `suiz_irrigation_result` gönderilir.
8. **Zaman sayımı:** MCU süreleri `millis()` ile ölçer. `millis()` işaretsiz 32 bittir ve yaklaşık 49,7 günde başa döner; karşılaştırmalar `millis() - baslangic >= sure` biçiminde yazılırsa başa dönüşte de doğru çalışır.

**Kilit kuralları**

1. Bir yatakta art arda **2** sulama `NO_FLOW` ile biterse o yatak kilitlenir (README §8) ve MCU `suiz_safety` ile `LOCKED` gönderir. Akış görülen (en az bir darbe sayılan) her sulama bu sayacı sıfırlar. Kilit elektrik kesintisinden sonra korunmaz; MCU açılışta kilitsiz başlar ve `BOOT` gönderir. Arıza sürüyorsa ilk 2 sulamada (her biri en çok 3 sn kuru çalışma) kilit yeniden devreye girer.
2. Kilitli yatağa gelen her `suiz_irrigate` `LOCKED` ile reddedilir.
3. Kilit yalnızca `suiz_reset_lock` ile açılır. Kullanıcı arızayı (hortum, pompa) giderdikten sonra çağırır; MCU arızanın giderildiğini doğrulayamaz, bu yüzden isteği her zaman uygular. Arıza sürüyorsa sonraki 2 sulamada kilit yeniden devreye girer.
4. Depo boşken (`tank_ok = 0`) pompa çalıştırılmaz (README §8'deki şamandıra kilidi) ama yatak `LOCKED` durumuna geçmez: istekler `TANK_LOW` ile reddedilir, kova doldurulunca `suiz_reset_lock` gerekmeden yeniden kabul edilir.

**Yatak A'nın zamanlayıcısı (15 Aralık 2026, yazılım).** Python, `policy/timer.py` üzerinden her gün **07:00 ve 18:00'de (Türkiye saati, UTC+3; sabah 26 Aralık 2026'ya kadar 08:00'di)** yaklaşık **1 mm** için `suiz_irrigate` isteği gönderir. Saatler gün ortası buharlaşmasından kaçınmak için seçildi ve ayarlardan değiştirilebilir. Gündüz iki doz arasında 11 saat vardır. Yatak B'nin yedek dozu da devreye girdiğinde aynı saatleri kullanır (#34, §4.6). İki yatak aynı MCU güvenlik kurallarına tabidir ve istekler aynı biçimde kaydedilir. [Yazılım kararı](https://github.com/Berceste-Team/Su-z/issues/55#issuecomment-7742920067) *(B2'de istek yerine öneri çıkar, §3.6.)*

### 4.5 Kodlar

| Kod | Nerede | Anlam |
| --- | --- | --- |
| `OK` | dönüş | İstek kabul edildi |
| `TANK_LOW` | ret, aborted, safety | Şamandıra su yok diyor |
| `BUSY` | ret | Pompalardan biri çalışıyor; aynı anda yalnızca bir pompa çalışır (§4.7 madde 1). Güvenli beklemede (ilk heartbeat'ten önce ya da heartbeat kaybında) ve pompa kontrolü çalışmıyorsa da döner |
| `MIN_INTERVAL` | ret | O yatakta pompa durduğundan bu yana 20 dakika geçmedi |
| `DAILY_LIMIT` | ret | Bu istekle yatağın son 24 saatteki darbe toplamı 3000 darbelik tavanı (≈ 1,5 L) aşar (§4.7 madde 2) |
| `LOCKED` | ret, safety | Ret: yatak kilitli, `suiz_reset_lock` gerekir. Safety: yatak şimdi kilitlendi (art arda 2 `NO_FLOW`) |
| `BAD_ARGS` | ret | Argüman eksik ya da hatalı |
| `NO_FLOW` | aborted, safety | Pompa açıldı ama 3 saniyede akış darbesi yok |
| `MAX_RUNTIME` | aborted, safety | Hedef darbeye ulaşılmadan süre sınırı doldu (`max_run_s` ya da 60 sn, hangisi küçükse) |
| `HEARTBEAT_LOST` | aborted, safety | Python'dan 60 saniyedir haber yok |
| `BOOT` | safety | MCU yeniden başladı (`seq` sıfırlanır) |

Süre ve hacim sınırları README §8'deki değerlerdir; MCU'da sabit olarak tutulur.

### 4.6 Python tarafında karşılıklar ve Bridge PoC

**Heartbeat için veri tazeliği (#89, 21 Aralık 2026).** MCU, pompa çalışırken DHT22 ölçümünü erteler. Son ENV kaydından 55 sn sonra başlayan 50 sn sulama, 105 sn kayıt aralığı oluşturabilir. Normal 60 sn örnekleme ve en çok 60 sn pompa süresi birlikte yaklaşık 120 sn aralık oluşturabileceği için Python, ENV akışına 30 sn ek payla **150 sn** tanır. A ve B için mevcut **90 sn** sınırı korunur. Heartbeat gönderim periyodu 15 sn ve MCU'nun 60 sn heartbeat kaybı güvenliği değişmez. Açılışta üç akışın da en az bir başarılı SQLite kaydı gerekir. Kaydın yaşı kendi sınırına ulaştığında heartbeat gönderilmez ve otomatik kararlar bekler. Geçersiz mesaj, yinelenen kayıt veya başarısız SQLite yazımı tazeliği yenilemez. Başarılı yeni kayıtlarla sağlık geri döner.

Toleranslar `app/settings.toml` dosyasında `[telemetry]` tablosunda `bed_stale_after_s = 90` ve `ambient_stale_after_s = 150` olarak tutulur. Tabloyu içermeyen eski ayar dosyaları aynı varsayılanları kullanır. Runtime CLI'daki `--stale-after` A/B, `--ambient-stale-after` ENV için ayrı geçersiz kılma seçeneğidir. Kartta DHT ertelemesi ve heartbeat davranışı doğrulanmayı bekliyor.

**Pompa çalışırken nem:** pompa açılışında ortak GND hattında gerilim oynar. Python, `pump_on = 1` olan `suiz_reading` satırlarını kaydeder ama bu satırlardaki nem değerlerini karara almaz.

**Sensör arızasında Yatak B (28 Kasım 2026 kararı, #14):** MCU hiçbir zaman kendi başına sulama yapmaz; bu kural yalnızca Python'dadır. Yatak B'de iki nem sensöründen yalnızca biri şüpheliyse karar diğer sensöre göre verilir. İkisi birden şüpheliyse sulama yapılmaz ve uyarı verilir. Bu durum **24 saatten uzun** sürerse Python, Yatak A'nın zamanlayıcı dozunu Yatak B'ye uygular; olay kayda "yedek doz" olarak girer ve sonuç raporunda o günler işaretlenir. Gerekçe: bitki susuz kalmaz; yedek dozlar raporda açıkça görünür (README'deki dürüst raporlama ilkesi); donanıma ek iş çıkmaz.

> **20 Aralık 2026 güncellemesi.** Deney bütçesini korumak için B’nin yedek dozu da toplam bütçeye ve 72 saatlik sınıra tabi olacak. Biri aşılacaksa istek gönderilmeyecek ve uyarı kaydedilecek. Zorunlu elle sulama deney sapması olarak kaydedilecek. Bu ön kontrol kodda var (PR #85, 21 Aralık 2026).

**MCU yeniden başlarsa sınırlar (#76).** MCU 20 dakikalık arayı, 24 saatlik 3000 darbelik tavanı ve `NO_FLOW` kilidini RAM'de tutar; yeniden başlatma ya da sketch yükleme bunları siler. Bu yüzden Python aynı sınırları komut ve sonuç kayıtlarından ayrıca denetler (`app/policy/run_limits.py`; A zamanlayıcısı, B kuralı ve yedek doz). Sınır aşılacaksa istek gönderilmez, neden karar kaydına yazılır. Sonucu bilinmeyen istek en kötü durumla sayılır: `max_run_s` kadar sürmüş, hedefin tamamını vermiş ve akış görmemiş olabilir. Art arda iki akışsız ya da sonucu bilinmeyen çalışma, kullanıcı kontrol edip kilidi açana kadar yatağı durdurur. Zamanlayıcıda engellenen zaman dilimi sonradan telafi edilmez.

`bridge_adapter.py` gelen mesajları ortak `Measurement` modeline çevirir: `soil5_adc` → `soil_5cm_adc`, `soil10_adc` → `soil_10cm_adc`, kalibrasyondan sonra `soil_5cm_pct` ve `soil_10cm_pct`; `flow_pulses` → `flow_pulses_total`; `air_temp_c` → `air_temperature_c`; `air_rh_pct` → `relative_humidity_pct`. Ortam ölçümü `bed_id="ENV"` olarak saklanır. Mock üretici de aynı alanları üretecek şekilde güncellenir; böylece mock ve gerçek veri aynı yoldan geçer.

**E1 kalibrasyon aralığı teşhisi (#79, PR #87).** Python, kalibrasyonu tanımlı her prob için `soil_5cm_e1_clip` ve `soil_10cm_e1_clip` alanlarını üretir. Bu alanlar `Measurement` sensör verilerinde, SQLite kaydında ve CSV'de (`sensor.` ön ekiyle) yer alır. MCU mesajının alanları ve sıraları değişmez.

| Değer | Anlamı |
| :--- | :--- |
| `-1` | Ölçülen kuru uçtan daha kuru; bağıl nem %0'a kırpılır. |
| `0` | E1 aralığında, kuru ve doygun uçlar dahil. |
| `1` | Ölçülen doygun uçtan daha ıslak; bağıl nem %100'e kırpılır. |
| `null` | Geçerli ölçüm yok (eksik değer veya hatalı sensör durumu). |

CSV'de `null` ve üretilmeyen alanlar boş hücre olarak görünür. Kalibrasyonu tanımlı olmayan prob için bu alan üretilmez. Ham ADC ve `*_st` korunur. Buradaki `-1` yalnızca E1 kuru sınırının aşılmasıdır; §4.1'deki okunamayan MCU ölçümü için kullanılan `-1` kodundan ayrıdır ve tek başına sensör hatası anlamına gelmez. Aralık aşımıyla E1 uçları veya sulama eşiği otomatik değiştirilmez. `pump_on = 1` satırları da teşhis amacıyla işaretlenebilir; aralık aşımı sayımlarında bu satırlar ayrı değerlendirilir.

Arıza etiketleri: MCU yalnızca donanım düzeyindeki aralık dışı durumunu (`*_st = 1`) bildirir. `spike` ve `freeze` gibi etiketleri Python kalite katmanı üretir; ad `freeze` olarak kalır.

**Bridge PoC: ilk ortak deneme.** PoC (proof of concept), "iki taraf gerçekten konuşabiliyor mu?" sorusunu gerçek sensör beklemeden cevaplayan küçük bir denemedir. Başarılı olursa sözleşmedeki adların ve alan sıralarının iki tarafta da aynı olduğu kanıtlanır.

1. App Lab'de `suiz` adıyla yeni bir App açılır.
2. Sketch, 60 saniyede bir **sabit sayılarla** bir `suiz_reading` gönderir (ör. yatak `"A"`, ADC `2000` ve `2100`).
3. Python bu mesajı karşılar ve 11 alanı ekrana yazar. Beklenen: sayılar sketch'tekilerle aynı, sıra doğru.
4. Python 15 saniyede bir `suiz_heartbeat` gönderir; sketch aldığında karttaki LED'i yakar. Beklenen: LED düzenli yanıp söner.
5. Python kapatılır. Beklenen: 60 saniye sonra sketch `HEARTBEAT_LOST` gönderir (Python kapalı olduğu için loglarda görülür).
6. Python bir `suiz_irrigate` çağrısı yapar; sketch pompayı açmadan yalnızca `"OK"` döner. Beklenen: Python `"OK"` alır.

Altındaki iki parça, aynı mesajın iki taraftaki karşılığıdır:

```cpp
// sketch (donanımcı)
Bridge.notify("suiz_reading", 1, "A", seq, millis(), s5, s10, 0, 0, pulsesA, tankA, pumpA);
Bridge.provide_safe("suiz_irrigate", on_irrigate);
```

```python
# python/main.py (yazılım)
def on_reading(v, bed, seq, up_ms, soil5_adc, soil10_adc,
               soil5_st, soil10_st, flow_pulses, tank_ok, pump_on):
    ...
Bridge.provide("suiz_reading", on_reading)
answer = Bridge.call("suiz_irrigate", 1, req_id, "B", target_pulses, 60)
```

### 4.7 Donanım tarafının kararını bekleyenler

⏳ işaretli maddeler sketch'i yazan donanım tarafının kararını bekler. Her maddede yazılım tarafının önerisi vardır; uygunsa öneri kabul edilir, değilse karar buraya yazılır. Karar verilince madde "Karar:" satırıyla kapatılır ve maddedeki ⏳ işareti kaldırılır. Sözleşme donanım tarafınca onaylanana kadar sürüm `v=1` kalır.

1. **İki pompa aynı anda çalışabilir mi? (`BUSY`)** İki pompa ve akış sensörleri aynı 5 V 2 A adaptörden beslenir; aynı anda çalışmaları gerilim düşüşüne ve nem okumalarında bozulmaya yol açabilir.
   **Karar (26 Kasım 2026, donanım):** aynı anda yalnızca bir pompa çalışır; bir pompa çalışırken iki yataktan gelen her istek `BUSY` ile reddedilir. `BUSY` reddi "tekrar deneme yok" kuralının istisnasıdır (§4.4 madde 4).
2. **`DAILY_LIMIT`: "gün" nedir, tavan kaç darbedir?** MCU'da takvim saati yoktur (zamanı Python atar, §4.1 madde 5), bu yüzden "gece yarısı" bilinemez.
   **Karar (26 Kasım 2026, donanım).** MCU, yatak başına son 24 saatlik kayan pencereyi `millis()` ile izler. MCU yeniden başlarsa pencere sıfırlanır.
   **Kalibrasyon (10 Aralık 2026, donanım).** YF-S401 katsayıları Yatak A için **1971 darbe/L**, Yatak B için **1896 darbe/L** ölçüldü. Bu ölçümlerle yatak başına sabit tavan **3000 darbe** (yaklaşık 1,5 L) olarak güncellendi. [Donanım ölçüm kaydı](https://github.com/Berceste-Team/Su-z/issues/21#issuecomment-7609294466)
3. **Yedek kural modu (heartbeat kaybı).** README §8 eskiden "MCU sınırlı hacimli yedek kural moduna geçer" diyordu ama modun ayrıntısı tanımlı değildi.
   **Karar (26 Kasım 2026, donanım):** heartbeat kaybında güvenli bekleme: pompa hiç çalışmaz, ilk heartbeat'te normal moda dönülür. Gerekçe: Python birkaç dakikada yeniden başlar; olası bir yedek sulama ise kaydı ve bütçeyi karıştırır. Proje sitesi ve README §5, §8 bu karara göre güncellendi.
4. **Akış darbelerinin kesmeyle sayılması.** Sözleşme darbelerin kesmeyle sayıldığını varsayar; kesme pinlerinin UNO Q çekirdeğinde çalıştığı ilk güç verme haftasında denenecekti.
   **Karar (26 Kasım 2026, donanım): test sonrası.** Çalışmazsa yedek yöntem, ana döngüde yaklaşık 1 ms'de bir pini yoklayıp kenar saymaktı (§4.1 madde 9).
   **Sonuç (9 Aralık 2026, donanım, #21):** `attachInterrupt` D2/D3'te (`arduino:zephyr 1.1.0`) kümülatif ve kararlı sayıyor; yoklamaya gerek kalmadı. `target_pulses` değişmedi.
5. **60 sn sınırı ve debi.** 10 Aralık 2026'da pompa debisi Yatak A'da **0,40 L/dk**, Yatak B'de **0,41 L/dk** ölçüldü. Bu debide 60 saniyelik bir pompa çalışması yaklaşık **0,4 L (2,4 mm)** su verir. [README §4.3](../README.md#43-prototip-su-bütçesi)
   **Karar (28 Kasım 2026, donanım, #11).** MCU her pompa çalışmasını en çok 60 saniyeyle sınırlar. Python, ölçülen debiye göre büyük dozları yaklaşık **50 saniyeye (335 mL, 2,0 mm)** sığan parçalara böler. Aynı yatakta parçalar arasında en az 20 dakika (`MIN_INTERVAL`) bekler ve parçaları tek karar olarak kaydeder. Yaklaşık 170 mL'lik zamanlayıcı dozu yaklaşık 25 saniye sürer ve bu sınıra sığar.

## 5. Şu ana kadar yapılanlar

Mock üretici ve SQLite kayıt hattı [PR #4](https://github.com/Berceste-Team/Su-z/pull/4) ile 23 Kasım'da `main` dalına alındı. [PR #8](https://github.com/Berceste-Team/Su-z/pull/8) ile 24 Kasım'da `contract.py` ve v1 mesajlarını `Measurement` modeline dönüştüren `v1_to_measurement` eklendi.

| Dosya | Ne yapıyor | Durum |
| --- | --- | --- |
| `simulation/mock_sensors.py` | A ve B yatakları için dakikada bir sahte kayıt üretir: 5 ve 10 cm nem (ham ADC + %), ortak sıcaklık ve hava nemi. Toprak yavaşça kurur; sulama olayı üst sensörü hemen, altı bir örnek sonra yükseltir. `spike`, `freeze`, `disconnect` arızaları enjekte edilebilir. Aynı seed aynı veriyi verir. | main'de |
| `app/storage/measurement.py` | Uygulamanın ortak ölçüm modeli `Measurement`: yatak, zaman (UTC), kaynak, `is_synthetic`, sensör kanalları (`soil_5cm_adc` gibi). Hatalı değerleri reddeder. | main'de |
| `app/storage/sqlite.py` | Ölçümleri yerel SQLite dosyasına yazar ve okur. Aynı kaydın tekrar gönderilmesini sessizce yutar, farklı değerle çakışırsa hata verir. | main'de |
| `app/ingest/mock_adapter.py` | Mock kayıtlarını ve v1 mesajlarını `Measurement` modeline çevirir. | main'de |
| `app/ingest/contract.py` | Yazılım planı §4'teki mesaj adlarının, alan sıralarının ve ölçüm doğrulamasının Python karşılığı. | main'de |
| `tests/` (4 dosya) | Mock üretici, depolama, mock → SQLite entegrasyonu ve sözleşme v1 testleri. | main'de |

**Hangi aşamada:** README'deki 7 adımlık zincirde (Ölç → Doğrula → Tahmin → Karar → Uygula → Sonucu doğrula → Pano) yalnızca "Ölç" adımının kayıt kısmı, mock veriyle hazır. Temel sağlam; geri kalan her modül bu `Measurement` + SQLite üzerine kurulacak.

[PR #9](https://github.com/Berceste-Team/Su-z/pull/9) ile test altyapısı ve GitHub Actions, [PR #10](https://github.com/Berceste-Team/Su-z/pull/10) ile sözleşme v1 komut kuralları 28 Kasım'da `main` dalına alındı. [PR #40](https://github.com/Berceste-Team/Su-z/pull/40) ile 29 Kasım'da ADC ve DHT doğrulaması güncellendi. 1 Aralık'ta güncel `main` dalında 95 pytest testi geçti. Gerçek veri hattı [Issue #27](https://github.com/Berceste-Team/Su-z/issues/27) üzerinden takip ediliyor.

## 6. Eksikler ve açık kararlar

Tam MCU güvenlik sketch'i (`uno-q-app/sketch/sketch.ino`, PR #61) ve çekirdek Python hattı (`main`'de PR #53, #54, #57, #58, #59, #60, #65, #67, #68, #69, #70) tamamlandı. Gerçek kartta doğrulama (`#27`, DHT22 + hortum delikleri sonrası M1/M2/E3) bekliyor.

**Dondurma öncesi açık / karar bekleyen noktalar**

- `scripts/deploy.sh` ve App Lab'da asıl `sketch.ino` teyidi (`#27`): **20 Aralık canlı doğrulama notları:** `~/Su-z` karta klonlandı, `diff -uw` eşleşti, `deploy.sh` çalıştı. **Önemli bulgu:** `scripts/deploy.sh` içindeki yorumun aksine `arduino-app-cli app start user:suiz` her açılışta `~/ArduinoApps/suiz/sketch/sketch.ino`'yu yeniden derleyip STM32'ye yükledi (`%12` flash, `%16` RAM); yani repo sketch güncellenince karttaki `~/ArduinoApps/suiz/sketch/sketch.ino` da eşitlenmeli. Açılışta ilk 60 sn ölçüm gelmediği için Python heartbeat tuttu ve MCU `up_ms=60426`'da tekil `HEARTBEAT_LOST` üretti (sonrasında kesildi).
- **20 Aralık 2026 · W15 denemesi.** Önce eldeki 6 × 10 kΩ ve 4 × 20 kΩ dirençle iki bağımsız kanal denenecek. Amaç yeni parça almadan sinyal seviyesini uyarlamak. Pompa paraziti altında doğrulama bekleniyor. Harici çekme ve bölücü nedeniyle D2/D3 için `INPUT` kullanılacak. D4/D5 şamandıraları `INPUT_PULLUP` olarak kalır. Aşağıdaki eski test farklı bir elektrik bağlantısıyla yapıldı.
- **Akış EMI'si ve filtre (`#27`, yeni 20 Aralık bulgusu — henüz repoya işlenmedi):** `2 ms` ISR (`FLOW_MIN_GAP_US = 2000`) fırçalı pompa `3–6 µs` EMI iğnelerini `112 / 442 Hz` (pasif A'da `452 Hz`!) sahte akış olarak sayıyor; geçici `1 kHz / N=8` (`0..8`) doygun entegratör + `INPUT_PULLUP` ile testte çapraz darbe gözlenmedi (`97` darbe ≈ `51 mL`, mezür `~45 mL`, pasif `FILT_A=0`). **Test notu:** Standalone testte `30 sn`'lik `sendBedReading()` / `Bridge.notify()` çalışmıyordu; son `sketch.ino` entegrasyonunda `1 kHz` döngü gecikmesi canlı doğrulanmalıdır. Donanım (`YF-S401 A` ve `B` debisi) düzeltildikten sonra `uno-q-app/sketch/sketch.ino` ve ilgili belgelere onaylı PR ile işlenecek.
- **`NO_FLOW_TIMEOUT_MS = 3000`, `suiz.sqlite` test verisi ve `18:00` penceresi (`#27`, `#71`):** Boş hortumda suyun YF-S401'e ulaşması `3 sn`'den uzun sürebiliyor (`88 cm`'de `>15 sn`, `~40 cm`'de `B` `< 2 sn`'de başladı). `suiz-main-1`, `grace_min=120` nedeniyle `20:00 TR`'ye kadar açılırsa kaçırılan `18:00` dozunu eski `2 ms` ISR'yle tetikler. Bugünkü **`~/ArduinoApps/suiz/data/suiz.sqlite`** arızalı jumper, sahte `A=995 / B=667` darbe, `TANK_LOW`, `HEARTBEAT_LOST` ve `2` başlangıç `decisions` satırı içerir — **E5 öncesi tam yedek alınıp geri yükleme doğrulanacak. Deneme kayıtları ayrılacak ve E5 boyunca günlük tam yedek alınacak**. B hattı `~0,135 L/dk` kalırsa `1,0 mm` bile `60 sn` sınırını aşar; fiziksel kontrol sonrası `app/settings.toml` (`flow_l_per_min`, `pulses_per_liter`, gerekirse `dose_mm`) güncellenecek. Kova A başlangıçta yaklaşık 4 L, son ölçümde 4 L çizgisinin biraz altındaydı. İlk 10 mL de kovaya geri döndü. Kova çizgilerinden Kasa A’ya giden test suyu hesaplanamıyor. Kasa B’ye su ulaşmadı.
- Yatak B: 20 Aralık test suyunun 72 saatlik pencereye etkisi ve `dose_mm = 2.0` / `60 sn` marjı (`#71`)
- SQLite eşzamanlılık güvenliği ve tam yedek (`#72`): günlük yedek ve 20 sn kilit bekleme kodda (§3.5); kartta yedek alma ve geri yükleme denemesi bekliyor
- `app/quality/checks.py` şu an yalnızca `st=1` ve `pump_on=1` eliyor; `spike`, `freeze`, çapraz tutarlılık ve 0–1 sağlık skoru E5 sonrasına bırakılsın mı (`#64`)

**Henüz başlanmamış (Faz 3 / E5 sonrası)**

- Open-Meteo istemcisi (ET₀, radyasyon) ve Hargreaves yedeği
- Fizik tabanlı simülatör (`simulation/water_balance.py`), nem tahmin modeli ve gölge mod
- Yerel web panosu (FastAPI, port 8000)
- Ürün uygunluk ve senaryo motoru (`app/scenario/engine.py`)

**Ekip kararı bekleyen noktalar**

- [x] Veri yolu: Bridge; Python kodu kartta çalışır, ekip Tailscale ile bağlanır (§3)
- [x] Arıza adı: `freeze` (§4.6)
- [x] `status` kaynağı: MCU yalnızca aralık dışını bildirir, diğer etiketleri Python üretir (§4.6)
- [x] Zaman damgası: Python atar, UTC (§4.1)
- [x] Sulama isteği, sonucu ve güvenlik olaylarının alanları (§4.3–4.5)
- [x] Yatak A zamanlayıcısı Python'da (§4.4)
- [x] Pano: FastAPI, kartta ayrı servis, port 8000 (§2, §3.1)
- [x] Tek ekim: deneme verisi, dondurma, tam veri (§1, §8)
- [x] Sözleşme v1 komut kuralları [PR #10](https://github.com/Berceste-Team/Su-z/pull/10) ile onaylandı. [Issue #11](https://github.com/Berceste-Team/Su-z/issues/11) kararları §4'e işlendi. Kalan donanım doğrulamaları §4.7 ve §10'da.
- [x] `status` alanının SQLite'ta nerede tutulacağı: `measurements.sensors_json` içinde (`soil_5cm_st`, `soil_10cm_st`, `dht_st`, PR #53)
- [x] README, site ve donanım planındaki iki turlu takvimin tek ekime göre güncellenmesi (23 Kasım)

## 7. Hedef klasör ve dosya yapısı

Yazılım main dalında durur; ayrı bir uzun ömürlü yazılım dalı açılmaz. Aşağıdaki ağaç yazılımın ayrıntılı klasör yapısıdır; deponun genel yapısı README §14'tedir. MCU sketch'i `uno-q-app/sketch/` altında durur (28 Kasım 2026 kararı, #17). ✅ = var, diğerleri oluşturulacak.

```text
su-z/
├── app/                        # bizim Python paketimiz (Windows'ta da çalışır)
│   ├── storage/
│   │   ├── measurement.py      ✅ ortak ölçüm modeli
│   │   ├── sqlite.py           ✅ ölçüm kaydı (sensors_json içinde st alanları)
│   │   ├── commands.py         ✅ komut kaydı (req_id AUTOINCREMENT)
│   │   ├── decisions.py        ✅ karar kaydı ve komut bağlantısı
│   │   ├── events.py           ✅ sulama sonucu ve güvenlik olayı kayıtları
│   │   ├── export_csv.py       ✅ gece günlük measurements CSV dışa aktarım
│   │   ├── manual_watering.py  ✅ elle dökülen suyun kaydı ve düzeltmesi (B2, #103)
│   │   └── backup.py           ✅ günlük tam veritabanı yedeği (#72)
│   ├── ingest/
│   │   ├── mock_adapter.py     ✅ mock ve v1 mesajları → Measurement
│   │   ├── contract.py         ✅ §4'teki mesaj adları, alan sıraları ve kodların Python karşılığı
│   │   ├── bridge_adapter.py   ✅ Bridge ölçüm ve olay mesajları → SQLite
│   │   └── calibration.py      ✅ ham ADC → % nem, darbe → litre
│   ├── control/
│   │   ├── commands.py         ✅ suiz_irrigate, suiz_reset_lock çağrıları
│   │   └── heartbeat.py        ✅ 15 sn'de bir suiz_heartbeat
│   ├── quality/checks.py       ✅ ilk sürüm (st=1 ve pump_on=1; ek kontroller #64)
│   ├── weather/open_meteo.py   ET₀ ve radyasyon; internet yoksa Hargreaves
│   ├── policy/
│   │   ├── timer.py            ✅ Yatak A: günde iki kez ≈ 1 mm (ve Yatak B yedek dozu)
│   │   ├── loop.py             ✅ 10 dakikada bir politikaları çalıştırır (sağlık/stop kontrollü)
│   │   ├── rules.py            ✅ Yatak B MVP: sağlam sensörlerin nem ortalaması ≤ eşik → 2 mm; sensör arızası #14
│   │   └── budget.py           ✅ su bütçesi (mm), 72 saat penceresi
│   ├── models/                 baz çizgisi ve 1/3/6 saat nem tahmini
│   ├── crops/roka.yaml         ürün profili: eşikler, Kc, Ky
│   ├── scenario/engine.py      FAO-33 senaryo motoru
│   ├── dashboard/              FastAPI pano (kartta ayrı servis, SQLite'ı okur, port 8000)
│   ├── climate.py              ✅ sıcaklık ve nemden VPD (yalnızca bilgi, #103)
│   ├── plan_status.py          ✅ durum ekranı: öneri, nem, hava, bütçe (#103)
│   ├── record_watering.py      ✅ elle dökülen suyu kaydetme ve düzeltme komutu (#103)
│   ├── settings.toml           ✅ yatak alanı, darbe/L, debi, zamanlayıcı, Yatak B kuralı ve E1 kalibrasyonu (deploy.sh yalnızca app/'i taşıdığı için burada)
│   ├── settings.py             ✅ settings.toml'u okur ve doğrular
│   └── runtime.py              ✅ ölçüm, MCU sonuç/güvenlik kaydı, heartbeat, karar döngüsü ve gece CSV giriş noktası
├── uno-q-app/                  # kartta ~/ArduinoApps/suiz/ olarak çalışan App Lab uygulaması
│   ├── sketch/sketch.ino       ✅ donanımcının MCU güvenlik ve telemetri kodu (PR #61, §4'e göre)
│   └── python/main.py          ✅ ince giriş: app paketini yükler, runtime'ı bridge kaynağıyla başlatır
├── scripts/deploy.sh           ✅ kartta: HEAD'den app/ ve main.py'yi ~/ArduinoApps/suiz/python/'a taşır ve App'i yeniden başlatır
├── scripts/install-keepalive.sh ✅ kartta: açılışta başlatma ve 2 dakikalık denetim (app/keepalive.py)
├── simulation/
│   ├── mock_sensors.py         ✅ sahte sensör verisi
│   └── water_balance.py        fizik tabanlı simülatör (model ön eğitimi)
├── notebooks/                  E2 analizi, model eğitimi, E5 sonuçları
├── tests/                      ✅ her modülün testi; Bridge testleri sahte Bridge ile
├── CLAUDE.md                   Claude Code çalışma kuralları (AGENTS.md ve bu plana atıf yapar)
├── pyproject.toml              pytest ayarı (düz `pytest` komutu için)
├── requirements.txt            kartta çalışacak paketler
├── requirements-dev.txt        requirements.txt + test araçları
└── .github/workflows/tests.yml CI: her PR'da testler (Python 3.13 ve 3.14)
```

**Bridge erişimi.** `arduino.app_utils` yalnızca `app/ingest/bridge_adapter.py` ve `app/control/` içinde import edilebilir. Ölçüm alımı için `bridge_adapter.py`, MCU komutları ve heartbeat için `app/control/` planlanıyor. Geri kalan her şey Windows'ta mock veriyle çalışır ve test edilir. Dosya adları öneridir; modül başlarken PR'da netleşir.

## 8. Fazlara göre plan ve takvim

```mermaid
flowchart LR
    F0["Faz 0<br/>Sözleşme, altyapı, PoC"] --> F1["Faz 1<br/>Gerçek veri hattı"]
    F1 --> F2["Faz 2<br/>Kural tabanlı sulama (MVP)"]
    F1 --> F3["Faz 3<br/>Model, pano<br/>(Faz 2 ile paralel)"]
    F2 --> FR{{"Kod dondurma"}}
    F3 --> FR
    FR --> F4["Faz 4<br/>Tam veri toplama (A/B)"]
    F4 --> F5["Faz 5<br/>Analiz ve yayın"]
```

Faz 0–2 bağımlılık sırasını izler. Tek ekimde takvime sığmak için **Faz 3, 7–20 Aralık arasında Faz 2 ile paralel yürür** ve öncelik Faz 2'dedir (28 Kasım 2026 kararı, #17). Güncel görevler GitHub Issues üzerinden takip edilir (bkz. §11).

**25 Aralık 2026 — B2 sadeleştirme revizyonu.** 23–24 Aralık saha testlerinde iki YF-S401 akış sensörü de düşük debide (`~0,14–0,21 L/dk`) ve `3,3 V`'ta tutarsız darbe saydı (`NO_FLOW`). 24→25 Aralık 9,8 saatlik gece izlemesinde (`measurement-only`, 5 V adaptör çekili) 4× v1.2 nem sensörü, DHT22 ve UNO Q **1784 ölçüm, 0 kopma, 0 reset** ile çalıştı; otomatik CSV ve SQLite yedeği doğrulandı. Bu nedenle kovalar, pompalar, MOSFET'ler, 5 V adaptör ve akış sensörleri deney dışı bırakıldı; mevcut kararlı `sketch.ino` değiştirilmeden yalnızca ölçüm gönderir. Python tarafında karar-destek modu (otomatik `suiz_irrigate` yerine bekleyen sulama önerisi), durum/öneri ekranı ve mezürle elle sulama kayıt komutu ([#103](https://github.com/Berceste-Team/Su-z/issues/103)) eklendi (PR #107, #109, #110, #111; kullanım §3.6); 11 günlük B bütçesi ([#104](https://github.com/Berceste-Team/Su-z/issues/104)) ve B nem eşiği ([#105](https://github.com/Berceste-Team/Su-z/issues/105)) kararlarıyla **26 Aralık – 5 Ocak (11 gün)** E5 deneyine geçilir.

- **Faz 0–1 — Sözleşme, altyapı, PoC ve gerçek veri hattı (tamamlandı, 7–20 Aralık):** M0 (7 Aralık), E1 gravimetrik kalibrasyon (19 Aralık), M1 canlı veri (20 Aralık), `measurement-only` (#83), `keepalive` (#101), günlük SQLite yedeği (#92) ve 9,8 saat gece kararlılığı (24→25 Aralık) tamamlandı.
- **Faz 2 — Karar-destek modu ve elle ölçülü sulama (B2 MVP, 25–26 Aralık, #103):** Zamanlayıcı (Yatak A) ve bütçe/eşik kuralı (Yatak B) öneri üretir; mezürle yapılan elle sulamalar UTC zaman damgasıyla kaydedilir ve bütçe/72 saat penceresine işlenir.
- **Faz 3 — Model ve pano (paralel / analiz dönemi):** Nem tahmini, anomali kontrolü, senaryo motoru ve analiz çıktıları.
- **Kod ve donanım dondurma (M4, 26 Aralık hedefi):** #103, #104 ve #105 karta yüklenip 1 tam karar+kayıt provası yapıldıktan sonra kod etiketlenir (`v1.0-freeze`); UNO Q + Ada 2 sabit kalır.
- **Faz 4 — A/B tam veri (E5 — B2):** **26 Aralık – 5 Ocak (11 gün)** boyunca Yatak A sabit zamanlayıcı önerisiyle, Yatak B Suİz kural önerisiyle mezürle elle sulanır ve kaydedilir.
- **Faz 5 — Analiz ve yayın:** Hasat 6 Ocak'ta yapılır. Hasat ölçümleri ve su kullanımı karşılaştırması 7–10 Ocak'ta analiz edilip yayımlanır. Yayın dönemi 17 Ocak 2027'de biter.

**Risk:** deneme dönemi uzarsa tam veri dönemi kısalır. Bu yüzden Faz 1–2 önceliklidir; Faz 3 gerekirse kapsam kesme sırasına göre kısaltılır. **Kapsam kesme sırası** (README §11; 28 Kasım 2026 kararı, #17): Yatak C → yük hücresi → Isolation Forest karşılaştırması → E6 (senaryo motoru en son kesilir). Kapalı döngü (MVP), güvenlik katmanı ve E5 asla kesilmez. Güncel takvim proje sitesinde ve README §11'de yer alır.

## 9. Çalışma kuralları ve bitti tanımı

Tek kaynak main dalıdır; her iş kısa ömürlü bir dalda yapılır ve birkaç gün içinde PR ile main'e girer.

1. Dal adı `feature/<iş>`, `fix/<iş>` veya `docs/<iş>` biçimindedir (ör. `feature/file-adapter`). İlgili görevi kapatması için PR açıklamasına `Closes #N` eklenir.
2. PR'ı açan merge etmez; diğer yazılımcı inceler, onaylar ve merge eder.
3. Merge yöntemi: "Create a merge commit". Merge sonrası dal silinir.
4. Karar, takvim, donanım veya deney değişikliği önce proje sitesine (`docs/index.html`) işlenir. Aynı iş içinde README ve donanım planı eşitlenir. Görevler ve karar bekleyen konular için GitHub Issues kullanılır. [Depo kuralları](../AGENTS.md)
5. Mock ve gerçek veri hiçbir zaman karışmaz: her kayıtta `is_synthetic` taşınır, raporlarda yalnızca gerçek veri kullanılır.
6. Kod dondurulduktan sonra (tam veri toplama başlarken) yalnızca güvenlik hataları düzeltilir.

**Bir görev "Yapıldı" sayılır, eğer:**

- Kod main'e merge edildiyse ve CI yeşilse
- Yeni davranışın testi varsa (mock veriyle çalışıyorsa yeterli)
- İlgili GitHub issue'sundaki kabul kriterleri incelemeyi yapan kişi tarafından kontrol edildiyse
- Bir veri alanı ya da mesaj değiştiyse §4 ve `app/ingest/contract.py` birlikte güncellendiyse

## 10. Donanım tarafında dikkat edilmesi gerekenler

Sketch §4'teki adlarla ve alan sıralarıyla yazılır. Aşağıdaki maddeler donanım tarafında onaylanınca sözleşme v1 kesinleşir; uygun olmayan bir madde varsa §4'te birlikte düzeltilir.

**Sözleşme ve Bridge**

- [x] Mesaj adları, alan sıraları ve kodlar (§4.2–4.5) `uno-q-app/sketch/sketch.ino`'ya uygulandı (PR #61; sahada canlı teyit #27'de).
- [x] `suiz_irrigate` çağrısı `provide_safe` ile karşılanır. MCU, `suiz_irrigation_result` mesajını yalnızca `OK` ile kabul edilen bir sulama sona erdiğinde tam bir kez gönderir.
- [x] Heartbeat 60 saniye gelmezse pompa kapatılır, güvenli beklemeye geçilir ve `HEARTBEAT_LOST` gönderilir.
- [x] Akış darbeleri kesmeyle sayılır (`D2`/`D3`, 9 Aralık 2026) ve toplam sayacı sıfırlanmaz.
- [x] Bridge PoC (§4.6) yazılım tarafıyla birlikte çalıştırıldı (7 Aralık 2026).

**Kart ve ağ**

- [x] Kart ev Wi-Fi'ına bağlandı, varsayılan şifre değiştirildi; adı `berceste` (7 Aralık 2026). Kart sürekli fişte ve ağda kalmalıdır.
- [x] Kartta Tailscale kuruldu ve ekiple Share bağlantısıyla paylaşıldı (7 Aralık 2026, §3.3).

**Ölçüm kalitesi**

- [x] Sensörlerin kart kenarları şeffaf oje ile yalıtıldı (18 Aralık 2026) ve sensörler iki yatakta aynı derinliklerde (5 ve 10 cm) yerleştirildi (19 Aralık 2026).
- [x] 12-bit ADC (0–4095) ve E1 kuru/doygun değerleri `app/settings.toml`'a işlendi (PR #70, `config/calibration.yaml` yerine).
- [x] YF-S401'in litre başına darbe sayısı 10 Aralık'ta mezürle ölçüldü (§4.7 madde 2). Akış doğruluğu E3'te küçük dozlarla tekrar kontrol edilir.
- [ ] Tek ekim olduğu için sensör yeri, derinliği ve kablolama tam veri dönemi boyunca değiştirilmez; zorunlu değişiklik tarihiyle not edilir.

## 11. Görev takibi

Görevler, kabul kriterleri ve karar bekleyen konular [Suİz GitHub Issues](https://github.com/Berceste-Team/Su-z/issues) üzerinden takip edilir.
