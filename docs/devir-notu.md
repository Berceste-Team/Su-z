# Devir notu (25 Aralık 2026 — B2 sadeleştirmesi)

Kullanıcı "devam edelim" dediğinde buradan başlanır. İş ilerledikçe güncellenir; E5 başlayınca
silinir ve kalıcı bilgiler siteye, README'ye ve donanım planına taşınır.

**Hedef:** B2 sadeleştirmesini tamamlayıp **26 Aralık – 5 Ocak (11 gün)** E5 deneyine başlamak.

## 24–25 Aralık özeti

- **Kart:** `b3aadd0` (`#91`, `#92`, `#101`, `#102`) yüklü, `keepalive` kurulu, mod **`measurement-only`**,
  **5 V adaptör fişten çekili**, UNO Q kesintisiz açık ve veri yazıyor.
- **24 Aralık saha teşhisleri:** `D10` jumper'ı yenilendi; MOSFET A multimetreyle sağlam doğrulandı
  (`5,10 V` giriş, `4,82 V` çıkış); arızalı Pompa A yedek pompayla değiştirilip su alındı; `Orta 12'li`
  GND temassızlığı giderilince `ENV` ve nem sensörleri normale döndü. Ancak iki YF-S401 de düşük
  debide (`~0,14–0,21 L/dk`) ve `3,3 V`'ta tutarsız darbe saydı (`A`: 5 sn'de 1–4 darbe → `NO_FLOW`;
  `B`: 23 Aralık `~700 darbe/L`, 24 Aralık `26,3 sn / 60 mL / 30 darbe ≈ 500 darbe/L` → `NO_FLOW`).
- **24→25 Aralık kesintisiz izleme (22:20 – 19:28 TR, 21,1 saat kesintisiz):** **3830 ölçüm, 0 reset, 0 kopma**
  (`max_gap = 60,1 sn`), `soil_st != 0: 0`, `dht_st != 0: 3` (tekil). Son okumalar (19:27 TR): `A` (`5 cm = 2357 / %44,8`,
  `10 cm = 1414 / %100`), `B` (`5 cm = 2106 / %71,6`, `10 cm = 2138 / %68,0` — kırpılmasız, temiz kuruma eğrisi),
  `ENV` (`17,5 °C`, `dht_st = 0`). `10:13:45 TR`'de 1 tekil `HEARTBEAT_LOST` kaydı düştü ancak veri kaybı/reset olmadı.
  `00:00 UTC`'de `export/2026-12-24.csv` (`144 KB`) ve `backup/suiz-2026-12-25.sqlite` (`668 KB`) otomatik oluştu;
  `suiz-2026-12-24.sqlite` bilgisayara indirilip `PRAGMA integrity_check → ok` doğrulandı.
- **B2 kararı (25 Aralık):** Kovalar, pompalar, MOSFET'ler, 5 V adaptör, şamandıralar ve akış sensörleri
  tamamen iptal edildi. UNO Q + Ada 2 (4× v1.2 nem sensörü + DHT22) 7/24 ölçüm ve karar motorunu
  çalıştırır; sulama mezürle elle yapılıp sisteme kaydedilir. `sketch.ino` değiştirilmez.

## Sıradaki adımlar (2 günlük B2 planı)

1. **Donanım (Süleyman, ~15 dk):** Balkondan 5 V adaptörü, kovaları, pompaları, hortumları ve akış
   sensörlerini söküp kaldırır. UNO Q + Ada 2 kablolamasına dokunulmaz, kart açık kalır.
2. **Yazılım ([#103](https://github.com/Berceste-Team/Su-z/issues/103), [#108](https://github.com/Berceste-Team/Su-z/issues/108)):**
   - ✅ Elle sulama kaydı (`app.record_watering` + `manual_waterings`, 32 test) **[PR #107](https://github.com/Berceste-Team/Su-z/pull/107)** ile `main`'e merge edildi.
   - ✅ Ayarlar (#108): öneri modu, `budget_mm = 23.4`, `budget_start = 2026-12-26T00:00:00+03:00` **[PR #109](https://github.com/Berceste-Team/Su-z/pull/109)**.
   - ✅ Yatak A ve B önerileri, elle dökülen suyun bütçede sayılması **[PR #110](https://github.com/Berceste-Team/Su-z/pull/110)**.
   - ✅ Durum ekranı `app.plan_status` **[PR #111](https://github.com/Berceste-Team/Su-z/pull/111)**.
3. **Ekip kararları ve belge PR'ı:**
   - ✅ [#104](https://github.com/Berceste-Team/Su-z/issues/104) (kapatıldı, 3/3 onay): 11 günlük E5 (`26 Aralık – 5 Ocak`) için Yatak B su bütçesi **`23,4 mm ≈ 4,0 L`**.
   - ✅ [#105](https://github.com/Berceste-Team/Su-z/issues/105) (kapatıldı, 3/3 onay): Yatak B nem eşiği **`%40`**; 72 saat yalnızca üst sınır, yedek doz yalnızca iki sensör >24 saat şüpheliyse.
   - ✅ Eski `#90`, `#88` ve taslak PR `#95` (ile `#96`) kapatıldı.
   - ✅ [PR #106](https://github.com/Berceste-Team/Su-z/pull/106): 23–25 Aralık belge/site güncellemesi.
4. **Kurulum ve E5 başlangıcı (26 Aralık).** Sıra önemlidir; hiçbiri kartta henüz denenmedi:
   1. Güncel `main` karta yüklenir (aşağıdaki `deploy.sh` komutu).
   2. Logda `Settings: advisory mode (B2, #103)` satırı görülür. **Bu satır görülmeden mod değiştirilmez:** karttaki
      eski sürüm (`b3aadd0`) `normal` modda MCU'dan pompa ister.
   3. Mod `normal` yapılır (aşağıdaki komut). Kart şu an `measurement-only` modunda; **`normal`'e geçilmezse hiç
      öneri çıkmaz.** Geçiş saat 08:00'den (ya da 18:00'den) **önce** bitmelidir; o anda ölçüm modundaysa Yatak
      A'nın o saatteki dozu önerilmez.
   4. Prova: Yatak A'nın önerisi çıkınca `plan_status` → mezürle dökme → `record_watering` → `plan_status`.
      Yatak A'nın dozu en geç 10:00'a (akşam 20:00'ye) kadar dökülür. Yatak B'nin nemi `%40`'ın üstündeyse B için öneri çıkmaması beklenen davranıştır.
   5. Prova geçince kod etiketlenir (`v1.0-freeze`) ve 11 günlük E5 sürer. Günlük kullanım ve kurallar:
      [yazılım planı §3.6](yazilim-plani.md).

## Komutlar

Kart `ssh arduino@berceste` ile açılır (§3.3, [yazılım planı](yazilim-plani.md)). Kart saati UTC'dir,
Türkiye saati UTC + 3.

```bash
# Son ölçümler, komutlar, sonuçlar, alarmlar (bilgisayarda, güncel depo kökünden)
ssh arduino@berceste "date; python3 -" < tools/kart-durumu.py

# Kartta: güncel sürümü yükle ve başlat
cd ~/Su-z && git pull --ff-only && bash scripts/deploy.sh

# Kartta: mod durumu
cd ~/ArduinoApps/suiz/python
python3 -m app.mode status --database ~/ArduinoApps/suiz/data/suiz.sqlite

# Kartta: önerilerin çıkması için normal mod (yalnızca öneri modlu sürüm yüklendikten sonra)
python3 -m app.mode normal --database ~/ArduinoApps/suiz/data/suiz.sqlite

# Kartta: ne dökülecek? / dökülen suyu kaydet
docker exec -w /app/python suiz-main-1 python -m app.plan_status
docker exec -w /app/python suiz-main-1 python -m app.record_watering --bed A --ml 170

# Kartta: o yatağın son kaydı yanlışsa: miktarı düzelt / kaydı iptal et
docker exec -w /app/python suiz-main-1 python -m app.record_watering --bed A --ml 170 --correct-last
docker exec -w /app/python suiz-main-1 python -m app.record_watering --bed A --cancel-last

# Kartta: uygulama yeniden başlat / durdur
arduino-app-cli app restart user:suiz      # start | stop
```

## Dikkat

- 23 Aralık öncesinin karttaki yedeği: `~/yedek-20261223`.
