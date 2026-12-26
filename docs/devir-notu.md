# Devir notu (26 Aralık 2026 — E5 sürüyor)

Kullanıcı "devam edelim" dediğinde buradan başlanır. E5 bitince silinir ve kalıcı bilgiler siteye,
README'ye ve donanım planına taşınır.

**Durum:** `bf96b80` karta yüklendi, mod 26 Aralık 00:50 TR'de `normal` yapıldı, 11 günlük E5
(26 Aralık – 5 Ocak) başladı. Kart pompa istemez, dökülecek suyu önerir. `keepalive` etkin. Yükleme
öncesi veritabanı yedeği kartta: `~/yedek-20261226-e5-baslangic.sqlite`.

## Sulama takvimi (Yatak A)

| | 07:00 (en geç 09:00) | 18:00 (en geç 20:00) |
| --- | --- | --- |
| Cumartesi 26 Aralık | **340 mL** | yok |
| Pazar 27 Aralık | yok | **340 mL** |
| 28 Aralık – 5 Ocak | 170 mL | 170 mL |

Yatak B yalnızca `plan_status` önerirse, yazdığı miktarla sulanır (normalde 340 mL). Su, öneri **çıktıktan sonra** dökülür ve hemen
kaydedilir. Kurallar: [yazılım planı §3.6](yazilim-plani.md).

## Açık işler

1. ✅ 26 Aralık: ilk öneri → dökme (340 mL) → kayıt (08:12) → `plan_status` kartta uçtan uca çalıştı.
2. Bitki sayımı yapıldı: A = 111, B = 129. Seyreltme yapılmayacak (26 Aralık kararı). Yatak B'nin sensörleri 08:05–08:20'de
   yeniden konumlandırıldı (sapma, README §9.2); deney bitene kadar yerleri değiştirilmez. Yatak A'nın 10 cm ve
   Yatak B'nin 5 cm sensörü %100'de (ölçek üst sınırı). Yatak B'nin
   sensörü topraktan çıkarılırsa hemen ardından çıkan B önerisi uygulanmaz.
3. Elektrik ve internet kesintisinden sonra su dökmeden önce kart saatine (`date`) bakılır; saat yanlışsa öneri de yanlış olabilir.
4. Prova geçti; `v1.0-freeze` etiketi (`bf96b80`) atılacak.
5. 6 Ocak: hasat. Bitkiler yeniden sayılır; ağırlık hem yatak toplamı hem bitki başına verilir. README ve donanım planında kalan eski 16 günlük E5 ve akış sensörü ifadeleri temizlenir.

## Komutlar

Kart `ssh arduino@berceste` ile açılır (§3.3, [yazılım planı](yazilim-plani.md)). Kart saati UTC'dir,
Türkiye saati UTC + 3.

```bash
# Son ölçümler, komutlar, sonuçlar, alarmlar (bilgisayarda, güncel depo kökünden)
ssh arduino@berceste "date; python3 -" < tools/kart-durumu.py

# Kartta: güncel sürümü yükle ve başlat (E5 sürerken yalnızca kullanıcı isterse; sonra logda
# "Settings: advisory mode (B2, #103)" satırı görülür: docker logs --since 5m suiz-main-1)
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
