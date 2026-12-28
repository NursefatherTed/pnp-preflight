# pnp-preflight (v0.1.0)

Lightweight Python CLI (`pypdf`) for auditing Print-and-Play (PnP) board game PDFs before sending files to a print shop (e.g., CMYK Printing Bandung) or printing playtest kits.

## What It Catches

1. **Duplex vs. 1-Sided Header Mismatch (`DUPLEX_MISMATCH`):** Flags PDFs whose filename says `1-Sided` / `For Sleeves` / `1 Sisi` while page headers still say `CETAK BOLAK-BALIK`, `DUPLEX`, or `SHORT-EDGE FLIP` (or vice versa).
2. **Skipped / Orphaned Page-Count Headers (`PAGE_SEQUENCE_SKIP`):** Detects split PDFs whose embedded headers still claim `HALAMAN 1/8, 3/8, 5/8, 7/8` or `HALAMAN 1/4, 3/4` on a 2- or 4-page file, or single-page sheets labeled `HALAMAN 2 / 2`.
3. **Paper Size, TrimBox & BleedBox Consistency (`PAGE_SIZE_MISMATCH`, `MISSING_BLEED`):** Verifies uniform page dimensions (A4, A3, A2, A5 within ±1.5 mm tolerance) and optionally checks `/TrimBox` and `/BleedBox` geometry.
4. **Kiss-Cut Spot Color Verification (`MISSING_CUTCONTOUR`):** Inspects PDF color spaces and content streams for `/Separation /CutContour` on sticker/token sheets when configured.
5. **Cross-Folder SHA-256 Duplicate Drift (`DUPLICATE_PDF`):** Detects byte-identical duplicate PDFs scattered across multiple print/submission folders.

## Quick Start

```bash
pip install -e ".[dev]"
pnp-preflight "path/to/print-folder"
pnp-preflight "path/to/project" --config preflight.example.toml --json
```

## Running Tests

```bash
pytest -v
```
