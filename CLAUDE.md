# CLAUDE.md — Suİz

Ekip kuralları AGENTS.md'dedir (bilgi kaynakları, kurallar, kod kuralları); aşağıdaki satır onu her
oturumda yükler:

@AGENTS.md

Yazılım tasarımı [docs/yazilim-plani.md](docs/yazilim-plani.md)'dedir: sözleşme §4, klasör yapısı §7,
dal, PR ve bitti tanımı §9.

## Claude'a özel
- Tarih, takvim, durum ve projenin hangi aşamada olduğu bu dosyada tutulmaz; her işten önce proje
  sitesinden ve AGENTS.md'deki "Güncel durum"dan okunur.
- Bir bilgi hiçbir kaynakta yoksa varsayım yapılmaz: değer ayar olarak bırakılır ve kullanıcıya sorulur.

## Komutlar (Windows, PowerShell)
- Ortam: `python -m venv .venv`, `.venv\Scripts\activate`, `pip install -r requirements-dev.txt`
- Test: `python -m pytest`
- CI: her PR'da `.github/workflows/tests.yml` çalışır.
