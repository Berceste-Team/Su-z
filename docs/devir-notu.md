# Devir notu (24 Aralık 2026)

Kullanıcı "devam edelim" dediğinde buradan başlanır. Bu not 23 Aralık akşamı duran donanım
testlerinin kaldığı yeri anlatır. İş ilerledikçe güncellenir; E5 başlayınca silinir ve kalıcı
bilgiler siteye, README'ye ve donanım planına taşınır. AGENTS.md'deki "Güncel durum" #96 birleşene
kadar eskidir; kart ve test durumu için bu not geçerlidir.

**Hedef:** Donanım tarafının 25 Aralık Cuma'ya kadar bitmesi (M2/E3), ardından E5.

## Çalışma şekli

- Donanımı Süleyman yapar ve balkondan gözler. Kart işlerini (yükleme, başlatma, ölçüm okuma)
  agent SSH ile yapar ve süreci takip eder.
- Agent her adımda kısa bir durum hatırlatması yapar ve neyin izleneceğini söyler.
- Pompa yalnızca kullanıcı "hazır, başlat" dediğinde çalıştırılır.
- Gözetimli testlerde 20 dakikalık beklemeyi sıfırlamak için uygulama sormadan yeniden
  başlatılabilir. E5 sırasında bu yapılmaz.

## Neredeyiz

| Konu | Durum |
| --- | --- |
| Kart | 23 Aralık 22.00'de uygulama durduruldu, kart ve adaptör kapatıldı. Mod: **yalnızca ölçüm** |
| Karttaki sürüm | `0786b66`. Sonradan gelen #91 (ENV için 150 sn), #92 (günlük yedek) ve #101 (uygulamayı ayakta tutma) **karta yüklenmedi**. Sketch bu sürümden sonra değişmedi |
| Ölçümler | A, B ve ENV kesintisiz geldi, iki şamandıra da `tank_ok = 1` |
| A hattı | ❌ İki denemede de su gelmedi, 0 darbe, 3 sn sonra `NO_FLOW`. İkincide MOSFET A ışığı ve pompa yalnızca yaklaşık 0,5 sn çalıştı; oysa MCU 3 sn komut verdi. İlk şüphe temassızlık |
| B hattı | ⚠️ 60 sn'de 210–220 mL (yaklaşık 0,21 L/dk), `MAX_RUNTIME` ile durdu. Yalnızca 150 darbe: yaklaşık 700 darbe/L, ayardaki değer 1896 |
| Süre sınırı | ✅ 60,0 sn'de durdu |
| Akış yokken durma | ✅ A'da gerçek durumda çalıştı. Hortum sıkma denemesi yapılmadı |
| Parazit süzgeci | ✅ B 60 sn çalışırken A'nın sayacı artmadı |
| Çalışırken şamandıra | ⏳ Yapılmadı |
| Watchdog | Kartta kanıtlanmadı, yalnızca 15 dakika sorunsuz çalıştı |

İki kova da masanın üstünde ve yaklaşık 4 L dolu; iki A denemesinde de böyleydi. Kova A, pompası ve
akış sensörü A temizlendi. Yedek akış sensörü bulunamadı. B'nin çekvalfi çalışıyor, değişmeyecek.

## Sıradaki adımlar

1. **Süleyman, UNO ve adaptör fişten çekiliyken:** UNO `D10` → MOSFET A PWM jumper'ını ve MOSFET A
   sinyal GND jumper'ını değiştirir. MOSFET A'nın 5 V besleme ve pompa klemenslerini sıkar. B'ye
   dokunmaz. Yalnızca UNO'nun USB-C'sini takar, "UNO açık" der.
2. **Agent, adaptör çekiliyken:** güncel main'i yükler, modu ve ölçümleri kontrol eder, korumayı kurar
   (aşağıdaki komutlar). `data/backup/` içinde yedeğin oluştuğuna, süresine ve indirilebildiğine bakar.
3. **A dozu.** Boş mezür, adaptör takılı. İzlenecekler: MOSFET A ışığı, pompanın çalışma süresi,
   hortumdaki su. Yine yaklaşık 0,5 sn'de kesilirse çapraz deneme:
   her şey fişten çekilir, MOSFET B çıkışından pompa B'nin uçları çıkarılıp pompa A bağlanır ve doz
   **`--bed B`** ile verilir. Su sensör A'dan geçtiği, MCU ise sensör B'yi saydığı için 3 sn sonra
   `NO_FLOW` **beklenir**; ölçüt pompanın 3 sn kesintisiz dönmesidir. Dönerse sorun A'nın MOSFET'i ya da
   kablosudur, dönmezse pompadır. Bir kez yapılır (iki `NO_FLOW` B'yi kilitler), kablolar eski yerine
   alınır ve uygulama yeniden başlatılır.
4. **B dozu tekrarı.** Boş mezürle. Darbe/L yine yaklaşık 700 ise #95'e bu değer yazılır; tutarsızsa
   akış sensörü B temizlenir.
5. **Çalışırken şamandıra** (`TANK_LOW` beklenir) ve **hortum sıkma** (`NO_FLOW` beklenir).
6. **[#95](https://github.com/Berceste-Team/Su-z/pull/95) (taslak):** iki yatağın ölçülen
   `flow_l_per_min` ve `pulses_per_liter` değerleri girilir. Debi yazılmazsa süre sınırı yanlış
   hesaplanır ve doz yarıda kesilir. `budget_start` ve `budget_mm` gerçek başlangıca göre ayarlanır.
   Bu PR B'nin dozunu da 2,0 mm'den 1,0 mm'ye indirir. 1 mm 50 sn'ye sığmalıdır: iki yataktan birinin
   debisi 0,204 L/dk'nın altındaysa uygulama açılmaz (B yaklaşık 0,21, sınıra çok yakın). Eski
   değerleri sabitleyen testler de güncellenir.
7. **[#96](https://github.com/Berceste-Team/Su-z/pull/96):** tarihleri eskidi (M2/E3 23 Aralık'ta,
   E5 24 Aralık'ta yazıyor). Gerçek tarihlerle düzeltilir, sonra merge edilir.
8. **E5'ten önce:** 40 % eşiği kararı (aşağıda), #95'in kurulması, kilitlerin kontrolü, sonra
   modun `normal` yapılması. A'nın iki `NO_FLOW` kaydı yatağı kilitlemiş olabilir; gerekirse
   arıza giderildikten sonra `app.unlock` çalıştırılır. **`normal` modda pompalar komut beklemeden
   çalışabilir:** B yaklaşık 10 dakika içinde, A sonraki 08.00 ya da 18.00'de. Bu yüzden moda yalnızca
   hatlar hazırken ve Süleyman'ın açık onayıyla geçilir.
9. E5 boyunca her gün yeni ölçüm gelip gelmediğine bakılır.

## Kararlar

- Süleyman, #91, #92 ve #96'nın Hilal ve Aysima beklenmeden kontrol edilip geçirilmesini istedi
  (23 Aralık). #91 ve #92 böyle birleştirildi.
- Şu ikisi Süleyman'a önerildi, itiraz gelmedi ama **açık bir "evet" de yok**; #95 ve #96 merge
  edilmeden önce tek cümleyle doğrulanır: 24 saatlik kararlılık testi E5'in ilk günü sayılır; B bütçesi
  aynı günlük hızla hesaplanır (34 × gün / 16; 13 gün için 27,6 mm).
- **Açık karar:** B'nin 40 % eşiği. 5 cm sensörü S7 doygun ucun ötesinde kalıp %100'e kırpılırsa
  ortalama %50'nin altına inmez ve B hiç su almaz. E5'ten önce ham ADC değerlerine bakılıp karar verilir.

## Komutlar

Kart `ssh arduino@berceste` ile açılır (§3.3, [yazılım planı](yazilim-plani.md)). Kart saati UTC'dir,
Türkiye saati UTC + 3.

```bash
# Son ölçümler, komutlar, sonuçlar, alarmlar (bilgisayarda, güncel depo kökünden, Git Bash ile)
ssh arduino@berceste "date; python3 -" < tools/kart-durumu.py

# Kartta: güncel sürümü yükle ve başlat
cd ~/Su-z && git pull --ff-only && bash scripts/deploy.sh

# Kartta: mod (status | measurement-only | normal)
cd ~/ArduinoApps/suiz/python
python3 -m app.mode status --database ~/ArduinoApps/suiz/data/suiz.sqlite

# Kartta: açılışta başlatma ve 2 dakikalık denetim (bir kez)
cd ~/Su-z && bash scripts/install-keepalive.sh

# Kartta: gözetimli doz, yalnızca ölçüm modunda
docker exec -w /app/python suiz-main-1 python -m app.pump_check --bed A --ml 170

# Kartta: uygulama ve kilit
arduino-app-cli app restart user:suiz      # start | stop
docker exec -w /app/python suiz-main-1 python -m app.unlock --bed A
```

## Dikkat

- Yeni açılan uygulama ilk ölçümleri kaydedip heartbeat gönderene kadar doz isteği `BUSY` alır.
- Watchdog MCU'yu yeniden başlatırsa sketch, uygulama yeniden açılana kadar bekler. Koruma bunun içindir.
- Koruma ölçüm modunda hiçbir şey yapmaz. Normal modda elle durdurulan uygulamayı yaklaşık 10
  dakika sonra açar; bu yüzden kabloya dokunmadan önce ölçüm moduna geçilir.
- Adaptör takılırken ve kablolara dokunulurken iki akış sayacı da birkaç darbe arttı; dozdan önceki ve
  sonraki sayaç farkına bakılır.
- 23 Aralık öncesinin karttaki yedeği: `~/yedek-20261223`.
- Süleyman'ın bilgisayarındaki ana klasörde beş belgede commit edilmemiş 21 Aralık metni var. Yeni
  hâli #96'da. Kullanıcıya söylenmeden silinmez; `git pull` öncesinde sorulur.
