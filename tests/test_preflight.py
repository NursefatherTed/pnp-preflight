"""Automated pytest suite for pnp-preflight v0.1."""

from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import A2, A4
from reportlab.pdfgen import canvas

from pnp_preflight.checks import audit_directory, audit_pdf
from pnp_preflight.cli import main


def _make_pdf(path: Path, pages_text: list[str], pagesize=A4) -> Path:
    c = canvas.Canvas(str(path), pagesize=pagesize)
    for txt in pages_text:
        c.drawString(40, 780, txt)
        c.showPage()
    c.save()
    return path


def test_clean_one_sided_pdf_passes(tmp_path: Path):
    pdf = _make_pdf(
        tmp_path / "04A. Kartu Taktik (For Sleeves) [1-Sided].pdf",
        [
            "SHATTERED STRAITS (HALAMAN 1/2) CETAK 1 SISI",
            "SHATTERED STRAITS (HALAMAN 2/2) CETAK 1 SISI",
        ],
    )
    findings = audit_pdf(pdf, expected_size="A4")
    assert findings == []


def test_catches_duplex_mismatch_and_page_skip(tmp_path: Path):
    # Reproduces the exact 03 / 04A Shattered Straits pre-press bug
    pdf = _make_pdf(
        tmp_path / "03. Kartu Kapal 16pcs - [2 Sheets A4 HVS, 1-Sided].pdf",
        [
            "KARTU KAPAL (HALAMAN 1/4) CETAK BOLAK-BALIK TEPI PENDEK (SHORT-EDGE FLIP)",
            "KARTU KAPAL (HALAMAN 3/4) CETAK BOLAK-BALIK TEPI PENDEK (SHORT-EDGE FLIP)",
        ],
    )
    findings = audit_pdf(pdf, expected_size="A4")
    codes = {f.code for f in findings}
    assert "DUPLEX_MISMATCH" in codes
    assert "PAGE_SEQUENCE_SKIP" in codes


def test_catches_single_page_stale_fraction(tmp_path: Path):
    # Reproduces 08B saying HALAMAN 2 / 2 on a 1-page sheet
    pdf = _make_pdf(
        tmp_path / "08B. Lembar Umpan Balik [1-Sided].pdf",
        ["PLAYTEST 1 KIT HALAMAN 2 / 2"],
    )
    findings = audit_pdf(pdf)
    assert len(findings) == 1
    assert findings[0].code == "PAGE_SEQUENCE_SKIP"
    assert findings[0].severity == "WARN"


def test_catches_size_mismatch_and_missing_cutcontour(tmp_path: Path):
    pdf = _make_pdf(
        tmp_path / "02. Token Bulat 36pcs.pdf",
        ["TOKEN ARTWORK PAGE"],
        pagesize=A2,
    )
    findings = audit_pdf(pdf, require_cutcontour=True, expected_size="A4")
    codes = {f.code for f in findings}
    assert "PAGE_SIZE_MISMATCH" in codes
    assert "MISSING_CUTCONTOUR" in codes


def test_catches_duplicate_pdfs_across_folders(tmp_path: Path):
    f1 = tmp_path / "folder_a"
    f2 = tmp_path / "folder_b"
    f1.mkdir()
    f2.mkdir()
    src = _make_pdf(f1 / "Rulebook.pdf", ["HALAMAN 1/1"])
    (f2 / "Rulebook_copy.pdf").write_bytes(src.read_bytes())

    findings = audit_directory(tmp_path)
    codes = [f.code for f in findings]
    assert "DUPLICATE_PDF" in codes


def test_cli_exit_codes(tmp_path: Path):
    clean = _make_pdf(tmp_path / "clean.pdf", ["HALAMAN 1/1"])
    assert main([str(clean)]) == 0

    broken = _make_pdf(
        tmp_path / "broken_1-Sided.pdf",
        ["HALAMAN 1/4 CETAK BOLAK-BALIK"],
    )
    assert main([str(broken), "--json"]) == 1
