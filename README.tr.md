# OrcaSlicer MCP (Türkçe)

![tests](https://github.com/kalkanozgur/claude-orcaslicer-mcp/actions/workflows/ci.yml/badge.svg)

Claude'a (veya herhangi bir MCP istemcisine) FDM baskı hattını veren MCP sunucusu:
OrcaSlicer ile **arayüzsüz dilimleme, preset yönetimi, G-code analizi ve yerel
ağdaki yazıcının kontrolü** (Klipper/Moonraker, OctoPrint, PrusaLink, Duet,
Elegoo, Bambu).

> **Fork notu:** Bu depo, [ShreddyKrueger75/claude-orcaslicer-mcp](https://github.com/ShreddyKrueger75/claude-orcaslicer-mcp)
> (MIT) projesinin bakımı yapılan fork'udur. Ayrıntılı belge: [README.md](README.md) (İngilizce).

## Bu fork'taki farklar

- **OrcaSlicer 2.5+ sistem presetleri:** 2.5 sürümünden itibaren sistem
  profilleri yalnız derlenmiş önbellek olarak gelir:
  `<veri_klasörü>/system/<üretici>.opc` (`ZCRO` imzalı, önbellek biçimi 2).
  `opc.py` bu dosyaları okur (başlık boyutu + CRC32 doğrulanır, okunamayan dosya
  atlanır). Böylece sistem presetinden türeyen kullanıcı presetleri
  (`list_profiles`, `get_profile`, `slice_model`) yeniden çözülür.
- **Preset çözümleme:** `include` şablonları uygulanır; kullanıcı presetindeki
  ekstrüder başına `"nil"` değerleri, GUI'deki gibi üst presetten alınır.
- **2.5+ CLI yapılandırması:** sistem atası `.opc`'den gelen presetlerde
  düzleştirilmiş JSON'a `inherits` yazılmaz; aksi hâlde 2.5 CLI, bulunmayan
  sistem JSON'larını arıyordu. 2.4.x (JSON) kurulumlarında eski davranış sürer.
- **STEP reddedilir:** Orca CLI STEP yükleyemez; CAD'den 3MF/STL dışa aktarıp
  onu dilimleyin.

## Kurulum

```
git clone https://github.com/kalkanozgur/claude-orcaslicer-mcp
cd claude-orcaslicer-mcp
python -m venv .venv
.venv/Scripts/pip install -e .      # Windows; macOS/Linux: .venv/bin/pip
```

MCP istemcisinde sunucu komutu: `.venv/Scripts/python server.py`.
Ortam değişkenleri (`ORCA_SLICER_BIN`, `ORCA_SLICER_DATA`, …) için
[README.md](README.md#setup) bölümüne bakın.

## Test

```
python test_server.py
```

Dilimleme testleri OrcaSlicer yoksa kendini atlar; `.opc` testi gerçek
önbellek dosyaları varsa onlara karşı da çalışır.

## Lisans

MIT — [LICENSE](LICENSE).
