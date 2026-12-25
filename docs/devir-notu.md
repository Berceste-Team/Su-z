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
- **24→25 Aralık gece ve sabah izlemesi (22:20 – 10:01 TR, 11,7 saat kesintisiz):** **2130 ölçüm, 0 reset, 0 kopma**
  (`max_gap = 60,1 sn`), `soil_st != 0: 0`, son okumalar (10:01 TR): `A` (`5 cm = 2372 / %43,1`, `10 cm = 1414 / %100`),
  `B` (`5 cm = 1986 / %84,9`, `10 cm = 2124 / %69,6` — kırpılma yok), `ENV` (`16,6–18,4 °C`, son `18,4 °C / %35,7`,
  yalnızca `2` tekil `dht_st!=0`). `00:00 UTC`'de `export/2026-12-24.csv` (`144 KB`) ve `backup/suiz-2026-12-25.sqlite`
  (`668 KB`) otomatik oluştu; `suiz-2026-12-24.sqlite` bilgisayara indirilip `PRAGMA integrity_check → ok` doğrulandı.
- **B2 kararı (25 Aralık):** Kovalar, pompalar, MOSFET'ler, 5 V adaptör, şamandıralar ve akış sensörleri
  tamamen iptal edildi. UNO Q + Ada 2 (4× v1.2 nem sensörü + DHT22) 7/24 ölçüm ve karar motorunu
  çalıştırır; sulama mezürle elle yapılıp sisteme kaydedilir. `sketch.ino` değiştirilmez.

## Sıradaki adımlar (2 günlük B2 planı)

1. **Donanım (Süleyman, ~15 dk):** Balkondan 5 V adaptörü, kovaları, pompaları, hortumları ve akış
   sensörlerini söküp kaldırır. UNO Q + Ada 2 kablolamasına dokunulmaz, kart açık kalır.
2. **Yazılım ([#103](https://github.com/Berceste-Team/Su-z/issues/103), `@hilal2301`, `@Aysimacil`):**
   - ✅ Elle sulama kaydı (`app.record_watering` + `manual_waterings`, 32 test) **[PR #107](https://github.com/Berceste-Team/Su-z/pull/107)** ile `main`'e merge edildi.
   - ⏳ Kalan: karar-destek modu (otomatik pompa komutu yerine bekleyen sulama önerisi), durum/öneri ekranı ve karar motorunun `manual_waterings` okuması.
3. **Ekip kararları ve belge PR'ı:**
   - [#104](https://github.com/Berceste-Team/Su-z/issues/104): 11 günlük E5 (`26 Aralık – 5 Ocak`)
     için Yatak B su bütçesi (öneri: `34 × 11 / 16 = 23,4 mm ≈ 4,0 L`).
   - [#105](https://github.com/Berceste-Team/Su-z/issues/105): Yatak B nem eşiği (öneri: `%40`).
   - [PR #106](https://github.com/Berceste-Team/Su-z/pull/106): 23–25 Aralık belge/site güncellemesi (`@hilal2301`, `@Aysimacil` reviewer; `#96` kapatıldı).
4. **Kurulum ve E5 başlangıcı (26 Aralık):** `#103` merge edilip `deploy.sh` ile karta yüklenir;
   1 tam karar + elle kayıt provası yapılır ve 11 günlük E5 başlar. Eski taslak `#95` ve `#96`
   kapatılır/güncellenir.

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

# Kartta: uygulama yeniden başlat / durdur
arduino-app-cli app restart user:suiz      # start | stop
```

## Dikkat

- 23 Aralık öncesinin karttaki yedeği: `~/yedek-20261223`.
