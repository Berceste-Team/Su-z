# AGENTS.md — Suİz depo kuralları (insanlar ve AI agent'lar için)

Önce bunu okuyun, sonra düzenleme yapın.

## Tek veri kaynağı: proje sitesi

| Kaynak | Rolü |
| :--- | :--- |
| **Proje sitesi: [berceste-team.github.io/Su-z](https://berceste-team.github.io/Su-z/)** (kaynağı `docs/index.html`, şema `docs/sema/`) | Proje bilgisinin tek kaynağı: durum, takvim, kurulum, bağlantı şeması, sonuçlar |
| **`README.md` ve `docs/donanim-plani.md`** | Ayrıntılı teknik kayıt (proje şartnamesi; donanım ve tesisat). Siteyle aynı karar ve tarihleri içermelidir. Kod `app/`, `simulation/` ve `uno-q-app/` (App Lab uygulaması; MCU sketch'i `uno-q-app/sketch/`, 28 Kasım 2026 kararı, #17) altında durur |
| **[GitHub issue'ları](https://github.com/Berceste-Team/Su-z/issues)** | Görevler, düzeltmeler ve karar bekleyen konular (28 Kasım 2026'dan itibaren; Notion'un yerini aldı). Karar gerektiren issue'da karar ve gerekçesi issue'ya yazılır; atanan kişi işi o karara göre yapar ve PR açıklamasına `Closes #N` yazar |
| **Notion** | 28 Kasım 2026'dan beri görev tahtası olarak kullanılmıyor; açık görevler GitHub issue'larına taşındı, eski tahtalar donduruldu. Notion'da yalnızca ekip içi harcama tablosu tutulur; görev ya da proje bilgisi yazılmaz |

## Kurallar

1. **Bir karar, takvim, donanım ya da deney değişikliği önce sitede (`docs/index.html`) yapılır**, aynı iş içinde `README.md` ve `docs/donanim-plani.md` de eşitlenir; yapamıyorsanız farkı kullanıcıya bildirin. Çelişki fark ederseniz sessizce birini seçmeyin, kullanıcıya sorun.
2. **Görevler GitHub issue'larındadır.** Kısa ve net yazılır; yalnızca sıradaki adımların issue'ları açılır, ileri aşamalarınki zamanı gelince eklenir. Görev listesi depodaki dosyalara kopyalanmaz; depodaki "İlerleme" listesi kilometre taşı düzeyindedir.
3. **Tarihleri ve kararları gerekçesiyle yazın.** Örnek: takvim 15 Ocak'a uzatıldı (16 Kasım 2026), nedeni README §9.2'de.
4. **Atamayı ekip yapar.** Issue'ları ekip açar ve atar; agent'lar yalnızca kullanıcı istediğinde atama yapar, kendiliğinden kimseyi atamaz.
5. Geçersiz bilgi eklemeyin: iddialar README'deki dürüst raporlama ilkelerine uymalıdır (sonuçlar olumsuz olsa da olduğu gibi raporlanır, istatistiksel anlamlılık iddia edilmez).
6. Commit ve push yalnızca kullanıcı istediğinde yapılır.
7. Şemanın kaynağı `tools/baglanti-semasi/gen2.py`'dir; çalıştırınca `tools/baglanti-semasi/index.html` ve `docs/sema/index.html` yazılır (ikisi aynı olmalı). Şema değişince PDF de (`Suiz-Baglanti-Semasi.pdf`) `out/b1…b8.svg` dosyalarından yeniden üretilir.

## Kod kuralları

Python kodu (`app/`, `simulation/`, `tests/`) için. Dal, PR, bitti tanımı ve kod dondurma kuralları [yazılım planı](docs/yazilim-plani.md) §9'dadır.

1. **Önce başarısız test:** her değişiklikte önce başarısız test yazılır, sonra testi geçiren en küçük kod, sonra düzenleme.
2. **Sözleşme:** MCU ile Python arasındaki mesajların tek kaynağı yazılım planı §4'tür; Python karşılığı `app/ingest/contract.py`'dir. Değişiklik önce belgeye, aynı işte koda işlenir.
3. **Kartsız test:** testler kart olmadan, sahte (mock) veriyle ve sahte Bridge ile çalışır. Bridge (`arduino.app_utils`) yalnızca `app/ingest/bridge_adapter.py` ve `app/control/` içinde import edilir; diğer modüller kartsız çalışabilmelidir.
4. **Sentetik veri:** her kayıt `is_synthetic` taşır; sentetik veri hiçbir analize, rapora ya da karara gerçek veri gibi girmez.
5. **Pompa:** Python pompayı doğrudan açmaz, MCU'ya yalnızca istek gönderir. Güvenlik kuralları MCU'dadır; Python'daki kontroller ek katmandır.
6. **Birim ve ayar:** bütçe ve doz mm cinsindedir (1 mm = 1 L/m²). Yatak alanı, eşikler, saatler ve limitler koda gömülmez, ayar dosyalarından okunur. Saklanan zaman damgaları UTC'dir ve saat dilimi bilgisi taşır.
7. **Üslup:** tip ipuçları kullanılır; değer nesneleri `@dataclass(frozen=True)` ya da `NamedTuple` olur; hatalı girdi `ValueError` ile reddedilir. Kod, docstring ve commit mesajları İngilizce, belgeler Türkçedir.
8. **Bağımlılık:** önce standart kütüphane. Yeni çalışma bağımlılığı gerekçesiyle ve sabit sürümle `requirements.txt`'e, test araçları `requirements-dev.txt`'e eklenir.
9. **Deterministik testler:** sahte veri sabit seed ile üretilir; aynı test her çalıştırmada aynı sonucu verir.

## Güncel durum (16 Aralık 2026)

- 16 Aralık 2026: 8× yeni **v1.2** kapasitif nem sensörü 1 gün erken teslim alındı ve `3,3 V` beslemeyle test edildi (**8/8 sağlam**, hava `2,13–2,15 V`, su `0,87–0,95 V`, `max 2,15 V ≤ 3,3 V` → tüm sensörler kesin `3,3 V`). Seçilen 4 özdeş sensör: **`S2` (`A0`, Yatak A 5 cm)**, **`S3` (`A1`, Yatak A 10 cm)**, **`S7` (`A2`, Yatak B 5 cm)**, **`S8` (`A3`, Yatak B 10 cm)** (4 yedek: `S1, S4, S5, S6`). Adım 4A tamamlandı: **Yatak A (Kontrol) = Kasa 1 (Özçiçek, `15 cm`)**, **Yatak B (Suİz) = Kasa 2 (Can Ticaret, `15 cm`)**, bantlı karton DHT22 gölgeliği hazır.
- 14–15 Aralık 2026: İki ayrı pertinaks kartıyla (Ada 1: 3×7 cm 5 V güç + `2× 1000 µF`; Ada 2: 10×10 cm UNO Q `3,3 V`/`UNO_GND`/`NEM_VCC` dişi header) buat içi kablolama ve 6 multimetre kontrolü, pompa makaron sıcak silikon yalıtımı, 2 ek çekvalf temini (toplam 3), sera naylonu (alt kenarlarda 5 cm aralık), 30 mA kaçak akım rölesi doğrulaması (`Schneider Easy9 EZ9R05440`) ve tam MCU güvenlik sketch'i (`uno-q-app/sketch/sketch.ino`, PR #61, %12 flash) tamamlandı.
- 14 Aralık 2026 (takvim ve sensör revizyonu): 11–12 Aralık testinde ilk alınan 6× v2.0 (HW-390) kapasitif nem sensörü `3,3 V`'ta çalışmadı (`662K` LDO nedeniyle `5 V` gerekti), üst elektroniği zarar gören 4'ü soğuyunca `0 V`'a düştüğü için elendi, 2 sağlam v2.0 ise iki yatakta farklı revizyon sapması olmaması için deney dışı bırakıldı. 12 Aralık'ta **8× v1.2** sipariş edildi. Yeni takvim: **14–16 Aralık** kalıcı tesisat/buat + tam MCU güvenlik sketch'i, **17 Aralık** E1 + kova/su hattı, **18 Aralık** M1 + M2 & E3 + seyreltme, **20 Aralık** kod/donanım dondurma (`M4`), **21 Aralık – 5 Ocak (16 gün)** E5 A/B (6 Ocak hasat ve 15 Ocak yayın sabit; `README.md §4.3` su bütçesi 16 güne ölçeklendi: `34 / 27 / 21 mm`).
- 11 Aralık 2026 (takvim revizyonu): 10 Aralık'ta akış sensörü kalibrasyonu (3B) tamamlandı; M1 hedefi 11 Aralık'a kaydırıldı (14 Aralık'ta sensör yenilemesi nedeniyle güncellendi).
- 10 Aralık 2026: İki YF-S401 akış sensörünün mezürle debi/darbe kalibrasyonu tamamlandı (`docs/donanim-plani.md §6.2`). Fırçalı pompa parazitini kesmek için YF-S401'ler doğrudan **UNO Q `3,3 V`/`GND`** hattından (dirençsiz) besleniyor, ISR'de `2 ms` filtre var ve opto-izoleli LR7843 MOSFET'ler sayesinde pompa 5 V adaptörüyle UNO Q arasında ortak `GND` gerekmiyor (galvanik yalıtım). Ölçümler (çekvalf + teflon bantlı): **Sensör A = `1971 darbe/L` (`0,40 L/dk`)**, **Sensör B = `1896 darbe/L` (`0,41 L/dk`)**; `1 mm (170 mL) ≈ 25 sn`, `50 sn parça ≈ 335 mL (2,0 mm)`, `DAILY_LIMIT ≈ 3000 darbe`.
- 9 Aralık 2026: UNO Q çekirdek doğrulaması tamamlandı (`arduino:zephyr 1.1.0`): `D2`/`D3` pinlerinde `attachInterrupt` kümülatif ve kararlı çalıştı (`yazilim-plani.md §4.7 madde 4` kesinleşti), `D12` pininde `DHT22` **`DHT sensor library 1.4.7`** ile kararlı okudu (`T=24,4 °C`, `RH=40,6 %`).
- 8 Aralık 2026 (takvim revizyonu): 7 Aralık'ta tezgâh testleri ve M0 tamamlandı; M1 hedefi en geç 10 Aralık'a, M2 (MVP + E3) en geç 15 Aralık'a çekildi. **16 Aralık kod dondurma ve 20 günlük A/B (17 Aralık – 5 Ocak) sabit kaldı.**
- 7 Aralık 2026: UNO Q ağa alındı (`berceste`), şifre değiştirildi, SSH ve Tailscale (kişisel hesap + Share, Disable key expiry) kuruldu, Bridge PoC geçti (CPython 3.13.18; `suiz_reading`, `suiz_heartbeat`, `suiz_irrigate → OK`, 60 sn `HEARTBEAT_LOST`). Tezgâh testleri tamamlandı: adaptör kutupları, iki MOSFET kartı 3,3 V tetikle yük altında (`1N4007` flyback diyotla, ısınma yok), iki pompa 24 AWG ile uzatılıp 1–1,5 m yükseklikte, iki şamandıra ters çevrilerek (su varken kapalı), iki YF-S401 akış sensörü 10k/20k bölücüyle (max 2,50 V). Ayrıntı ve kalıcı ayar kaydı: `docs/donanim-plani.md §6.2`.
- 29 Kasım 2026: roka 17.00'de ekildi (iki kasada 4 sıra, serpilerek; tohum sayısı yaklaşık, seyreltmeyle iki kasada eşit bitki sayısına inilir). Kasa 1 Özçiçek, kasa 2 Can Ticaret (özdeş). Kasa başına 50 L toprak (60 L + 40 L, aynı marka; ilk 30 L ıslanıp çöktükten sonra 9–10 cm kalmıştı), derinlik 16 cm; ekimden önce kasa başına 6400 mL, ekimden sonra 170 mL su. Planla farklar: astar siyah dokuma PP zemin örtüsü (keçe bulunamadı), yağmur örtüsü yarı saydam sera naylonu, drenaj tepsisi yok (kasalar takozlu; süzülen su ölçülmez). Ölçü kabı Aysima'dan ödünç. Ayrıntı docs/donanim-plani.md §7.
- 28 Kasım 2026: iki kasa alındı, iç ölçü yaklaşık 47 × 36 cm, derinlik 25 cm; yatak alanı ≈ 0,17 m² (eski plan 0,24 m²). README ve yazılım planındaki litre değerleri buna göre güncellendi. İki kova alındı, hacim tam 12 L. Roka tohumu elde.
- 28 Kasım 2026: belgelerde ve şemada yatak kabı için "saksı" değil "kasa" kullanılır.
- 28 Kasım 2026: PR #9 (test altyapısı ve CI) ve PR #10 (sözleşme v1 komut kuralları) merge edildi. Görev takibi Notion'dan GitHub issue'larına taşındı: PR #9 ve #10 incelemesinden çıkan kararlar ve düzeltmeler #11–#18'de, Notion'daki açık görevler dört issue'da toplandı: #20 (ekim), #21 (donanım, 7 Aralık), #27 (gerçek veri hattı, 7 Aralık), #34 (kural tabanlı sulama, 14 Aralık); Faz 3 görevleri 7 Aralık civarında eklenir.

- 21 Kasım 2026: MOSFET kartları lehimlendi, elektrik bağlantıları kuruldu; 5 V adaptörün fişi kesilip klemensle bağlandı (gelen klemensli jak erkek çıktı). Henüz güç verilmedi, hiçbir test yapılmadı. Yataklar hazırlanıyor; ekim 19 Kasım'da yapılmadı, takvim 23 Kasım'da tek ekime göre yeniden kuruldu. Roka tohumu alındı.

- Robotistan siparişi ve 6 kapasitif nem sensörü (v2.0, HW-390, Robocombo) teslim alındı ve parçadan doğrulandı *(11–12 Aralık testinde 4'ü elendi, 2'si donanım tutarlılığı için deney dışı bırakıldı; deneyde 12 Aralık'ta sipariş edilen 8× v1.2 içinden 4 özdeş sensör kullanılacak)*. Elde ayrıca dirençli tip sensörler var; deneyde kullanılmaz.
- Oje: kapasitif nem sensörleri toprağa girmeden önce kart kenarlarına şeffaf oje sürülür. Bu not şemada (her adımda, sensörlerin yanında) büyük kırmızı uyarı olarak durur. Kullanıcı 23 Kasım 2026'da sözlü hatırlatmanın bırakılmasını istedi; oturum sonlarında hatırlatmayın.
- MOSFET kartı (üç klemensli), akış sensörü, pompa ve şamandıra 16 Kasım'da parçalarla doğrulandı; şema ve dokümanlar düzeltildi (docs/donanim-plani.md §6.1).
- **Tek ekim (23 Kasım 2026 kararı; docs/yazilim-plani.md):** ekim en geç 30 Kasım (29 Kasım'da yapıldı); sensörler toprakta ve gerçek veri en geç 7 Aralık; kural tabanlı sulama iki yatakta ve E3 en geç 14 Aralık; kod dondurma 16 Aralık; A/B tam veri 17 Aralık – 5 Ocak (20 gün); hasat 6 Ocak; analiz ve yayın 7–10 Ocak; yayın dönemi 15 Ocak'ta biter. Gerekçe README §9.2.
- 17 Kasım 2026: Notion ana dokümanındaki proje bilgisi kaldırıldı (28 Kasım'da Notion tamamen bırakıldı).
