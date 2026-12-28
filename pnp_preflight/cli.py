"""CLI entrypoint for pnp-preflight."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    import tomllib
except ImportError:  # pragma: no cover (Python <3.11)
    tomllib = None  # type: ignore

from pnp_preflight import __version__
from pnp_preflight.checks import audit_directory


def _load_config(config_path: Path | None) -> dict:
    if not config_path:
        return {}
    if tomllib is None:
        raise RuntimeError("TOML config requires Python 3.11+.")
    with config_path.open("rb") as fh:
        return tomllib.load(fh)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="pnp-preflight",
        description="Audit Print-and-Play board game PDFs for duplex, page-header, size, CutContour, and duplicate bugs.",
    )
    parser.add_argument("target", type=Path, help="PDF file or directory to audit")
    parser.add_argument("--config", type=Path, default=None, help="Optional TOML config file")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON report")
    parser.add_argument("--no-duplicates", action="store_true", help="Skip SHA-256 duplicate scan")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    args = parser.parse_args(argv)
    if not args.target.exists():
        print(f"Error: target not found: {args.target}", file=sys.stderr)
        return 2

    cfg = _load_config(args.config)
    general = cfg.get("general", {})
    findings = audit_directory(
        args.target,
        cutcontour_globs=cfg.get("cutcontour_globs", []),
        expected_sizes=cfg.get("expected_sizes", {}),
        tolerance_mm=float(general.get("tolerance_mm", 1.5)),
        check_duplicates=not args.no_duplicates and bool(general.get("check_duplicates", True)),
    )

    if args.as_json:
        print(json.dumps([f.to_dict() for f in findings], indent=2))
    else:
        if not findings:
            print(f"[OK] No preflight issues found in {args.target}")
        else:
            for f in findings:
                loc = f" (p.{f.page})" if f.page else ""
                print(f"[{f.severity}] {f.code} | {f.file}{loc}: {f.message}")

    has_errors = any(f.severity == "ERROR" for f in findings)
    return 1 if has_errors else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
