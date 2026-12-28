"""Core PDF preflight checks for Print-and-Play board game files."""

from __future__ import annotations

import fnmatch
import hashlib
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

from pypdf import PdfReader

PT_TO_MM = 25.4 / 72.0

STANDARD_SIZES_MM: dict[str, tuple[float, float]] = {
    "A5": (148.0, 210.0),
    "A4": (210.0, 297.0),
    "A3": (297.0, 420.0),
    "A2": (420.0, 594.0),
    "LETTER": (215.9, 279.4),
}

ONE_SIDED_NAME_RE = re.compile(r"(1[\s\-_]*sided|1[\s\-_]*sisi|for\s*sleeves|single[\s\-_]*sided)", re.I)
DUPLEX_NAME_RE = re.compile(r"(duplex|bolak[\s\-_]*balik|2[\s\-_]*sided|short[\s\-_]*edge|long[\s\-_]*edge)", re.I)
DUPLEX_TEXT_RE = re.compile(r"(cetak\s+bolak[\s\-_]*balik|short[\s\-_]*edge\s+flip|long[\s\-_]*edge\s+flip|\bduplex\b)", re.I)
PAGE_FRACTION_RE = re.compile(r"(?:halaman|hal\.?|page)\s*(\d+)\s*(?:/|dari|of)\s*(\d+)", re.I)


@dataclass(frozen=True)
class Finding:
    severity: str  # "ERROR" | "WARN" | "INFO"
    code: str
    file: str
    message: str
    page: int | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _dims_mm(box) -> tuple[float, float]:
    w = abs(float(box.width)) * PT_TO_MM
    h = abs(float(box.height)) * PT_TO_MM
    return (round(min(w, h), 2), round(max(w, h), 2))


def _matches_size(dims: tuple[float, float], target_name: str, tol_mm: float = 1.5) -> bool:
    target = STANDARD_SIZES_MM.get(target_name.upper())
    if not target:
        return True
    # Allow standard 3mm bleed on all sides (+6mm total) as valid pre-press oversized sheet
    w, h = dims
    tw, th = target
    exact = abs(w - tw) <= tol_mm and abs(h - th) <= tol_mm
    with_bleed = abs(w - (tw + 6.0)) <= tol_mm and abs(h - (th + 6.0)) <= tol_mm
    return exact or with_bleed


def _has_cutcontour(reader: PdfReader) -> bool:
    """Inspect PDF resources and raw object streams for /CutContour spot separation."""
    for page in reader.pages:
        res = page.get("/Resources")
        if res:
            res_obj = res.get_object()
            cs = res_obj.get("/ColorSpace")
            if cs:
                cs_str = str(cs.get_object())
                if "CutContour" in cs_str:
                    return True
        contents = page.get_contents()
        if contents is not None:
            try:
                data = contents.get_data()
                if b"CutContour" in data:
                    return True
            except Exception:
                pass
    return False


def audit_pdf(
    pdf_path: Path,
    *,
    require_cutcontour: bool = False,
    expected_size: str | None = None,
    tolerance_mm: float = 1.5,
) -> list[Finding]:
    findings: list[Finding] = []
    rel = str(pdf_path)
    name = pdf_path.name

    try:
        reader = PdfReader(str(pdf_path))
    except Exception as exc:
        return [Finding("ERROR", "UNREADABLE_PDF", rel, f"Failed to open PDF: {exc}")]

    num_pages = len(reader.pages)
    if num_pages == 0:
        return [Finding("ERROR", "EMPTY_PDF", rel, "PDF has 0 pages.")]

    name_is_one_sided = bool(ONE_SIDED_NAME_RE.search(name))
    name_is_duplex = bool(DUPLEX_NAME_RE.search(name))

    first_dims = _dims_mm(reader.pages[0].mediabox)

    for idx, page in enumerate(reader.pages, start=1):
        dims = _dims_mm(page.mediabox)
        if abs(dims[0] - first_dims[0]) > tolerance_mm or abs(dims[1] - first_dims[1]) > tolerance_mm:
            findings.append(
                Finding(
                    "WARN",
                    "MIXED_PAGE_SIZES",
                    rel,
                    f"Page {idx} size {dims[0]}x{dims[1]}mm differs from Page 1 ({first_dims[0]}x{first_dims[1]}mm).",
                    page=idx,
                )
            )

        if expected_size and not _matches_size(dims, expected_size, tolerance_mm):
            findings.append(
                Finding(
                    "ERROR",
                    "PAGE_SIZE_MISMATCH",
                    rel,
                    f"Page {idx} is {dims[0]}x{dims[1]}mm; expected {expected_size} (exact or +3mm bleed).",
                    page=idx,
                )
            )

        text = page.extract_text() or ""

        # Check 1: 1-Sided filename vs Duplex margin header text
        if name_is_one_sided and not name_is_duplex and DUPLEX_TEXT_RE.search(text):
            match = DUPLEX_TEXT_RE.search(text)
            findings.append(
                Finding(
                    "ERROR",
                    "DUPLEX_MISMATCH",
                    rel,
                    f"Filename specifies 1-sided/sleeves, but page {idx} text contains '{match.group(0)}'.",
                    page=idx,
                )
            )

        # Check 2: Embedded page fraction mismatch (e.g. "HALAMAN 1/8" on a 4-page file, or "HALAMAN 2/2" on a 1-page file)
        for m in PAGE_FRACTION_RE.finditer(text):
            claimed_num, claimed_total = int(m.group(1)), int(m.group(2))
            if claimed_total != num_pages or claimed_num != idx:
                findings.append(
                    Finding(
                        "WARN" if num_pages == 1 else "ERROR",
                        "PAGE_SEQUENCE_SKIP",
                        rel,
                        f"Page {idx}/{num_pages} header claims '{m.group(0)}' (possible split-PDF stale header).",
                        page=idx,
                    )
                )
                break  # Report once per page

    # Check 3: /CutContour verification when required
    if require_cutcontour and not _has_cutcontour(reader):
        findings.append(
            Finding(
                "ERROR",
                "MISSING_CUTCONTOUR",
                rel,
                "Expected /Separation /CutContour spot color for kiss-cut sheet, but none found.",
            )
        )

    return findings


def find_duplicate_pdfs(pdf_paths: Iterable[Path]) -> list[Finding]:
    by_hash: dict[str, list[Path]] = {}
    for p in pdf_paths:
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        by_hash.setdefault(h, []).append(p)

    findings: list[Finding] = []
    for digest, paths in by_hash.items():
        if len(paths) > 1:
            joined = ", ".join(str(x) for x in paths)
            findings.append(
                Finding(
                    "WARN",
                    "DUPLICATE_PDF",
                    str(paths[0]),
                    f"Byte-identical PDF ({digest[:10]}...) appears {len(paths)} times: {joined}",
                )
            )
    return findings


def audit_directory(
    root: Path,
    *,
    cutcontour_globs: list[str] | None = None,
    expected_sizes: dict[str, str] | None = None,
    tolerance_mm: float = 1.5,
    check_duplicates: bool = True,
) -> list[Finding]:
    cutcontour_globs = cutcontour_globs or []
    expected_sizes = expected_sizes or {}

    if root.is_file():
        pdfs = [root]
    else:
        pdfs = sorted(root.rglob("*.pdf"))

    findings: list[Finding] = []
    for pdf in pdfs:
        req_cut = any(fnmatch.fnmatch(pdf.name, pat) for pat in cutcontour_globs)
        exp_size = None
        for pat, sz in expected_sizes.items():
            if fnmatch.fnmatch(pdf.name, pat):
                exp_size = sz
                break
        findings.extend(
            audit_pdf(
                pdf,
                require_cutcontour=req_cut,
                expected_size=exp_size,
                tolerance_mm=tolerance_mm,
            )
        )

    if check_duplicates and len(pdfs) > 1:
        findings.extend(find_duplicate_pdfs(pdfs))

    return findings
