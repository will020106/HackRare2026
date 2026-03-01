#!/usr/bin/env python3
"""
ClinVar Time Machine validation: score 2020 VUS with our triage pipeline and check
whether our Top 5 have been reclassified as Pathogenic in the current ClinVar release.

Run from backend/ with: python clinvar_validator.py
Requires: data/clinvar_2020.vcf.gz and data/clinvar_current.vcf.gz (see data/README.md).
"""

from __future__ import annotations

import asyncio
import gzip
import os
import shutil
import sys
import tempfile
from pathlib import Path

# Add backend to path so we can import app
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import cyvcf2
except ImportError:
    print("[ERROR] cyvcf2 is required. Install with: pip install cyvcf2")
    sys.exit(1)

from app.triage_router import run_triage_pipeline

# Paths relative to project root
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
VCF_2020 = DATA_DIR / "clinvar_2020.vcf.gz"
VCF_2020_ALT = DATA_DIR / "clinvar_20201219.vcf.gz"  # archive filename if downloaded as-is
VCF_2020_ALT2 = DATA_DIR / "clinvar_20201226.vcf.gz"  # alternate 2020 snapshot if present
VCF_CURRENT = DATA_DIR / "clinvar_current.vcf.gz"
VCF_CURRENT_ALT = DATA_DIR / "clinvar.vcf.gz"  # if downloaded without renaming

VUS_CLNSIG = "Uncertain_significance"
PATHOGENIC_CLNSIG = "Pathogenic"
NUM_VUS_TO_TAKE = 100
TOP_N = 5


def _is_vus(clnsig_value) -> bool:
    """True if CLNSIG indicates Uncertain_significance (single or multi-value)."""
    if clnsig_value is None:
        return False
    if isinstance(clnsig_value, (list, tuple)):
        return VUS_CLNSIG in clnsig_value
    s = str(clnsig_value).strip()
    if s == VUS_CLNSIG:
        return True
    return VUS_CLNSIG in [x.strip() for x in s.replace("|", ";").split(";")]


def _format_variant(chrom: str, pos: int, ref: str, alt: str) -> str:
    """Format as pipeline expects: Chromosome-Position-Ref-Alt."""
    # Multi-allelic: take first ALT only
    if isinstance(alt, (list, tuple)):
        alt = alt[0] if alt else ""
    return f"{chrom}-{pos}-{ref}-{alt}"


def _vcf_path_for_cyvcf2(vcf_path: Path) -> tuple[Path, bool]:
    """
    Return (path to use, is_temp). If vcf_path is .gz, decompress to a temp .vcf
    so cyvcf2 can read it (some builds don't support gzip). Caller must unlink
    the temp path when done if is_temp is True.
    """
    if vcf_path.suffix != ".gz" and not str(vcf_path).endswith(".vcf.gz"):
        return (vcf_path, False)
    # Detect HTML/XML error pages (e.g. 404 or FTP redirect) saved as .gz
    with open(vcf_path, "rb") as f:
        magic = f.read(4)
    if magic.startswith(b"<?") or magic.startswith(b"<!") or magic.startswith(b"<"):
        raise ValueError(
            f"File looks like HTML/XML, not gzip: {vcf_path.name}. "
            "The download may have returned an error page. Re-download the actual VCF.gz from the FTP URL "
            "(see data/README.md). Use the direct FTP link, e.g. "
            "https://ftp.ncbi.nlm.nih.gov/pub/clinvar/vcf_GRCh38/archive_2.0/2020/clinvar_20201219.vcf.gz"
        )
    if not magic.startswith(b"\x1f\x8b"):
        raise ValueError(
            f"File is not a valid gzip file: {vcf_path.name}. "
            "Re-download the VCF.gz from the source (see data/README.md)."
        )
    fd, temp_path = tempfile.mkstemp(suffix=".vcf")
    try:
        with os.fdopen(fd, "wb") as out:
            with gzip.open(vcf_path, "rb") as fin:
                shutil.copyfileobj(fin, out)
        return (Path(temp_path), True)
    except Exception:
        try:
            os.close(fd)
        except Exception:
            pass
        try:
            os.unlink(temp_path)
        except Exception:
            pass
        raise


def collect_vus_from_2020(vcf_path: Path, max_count: int) -> list[str]:
    """Parse 2020 ClinVar VCF with cyvcf2; return up to max_count VUS as chr-pos-ref-alt."""
    variants: list[str] = []
    print(f"[INFO] Parsing 2020 VCF: {vcf_path} ...")
    if not vcf_path.exists():
        print(f"[ERROR] File not found: {vcf_path}")
        print("[HINT] See data/README.md for download URLs.")
        return []
    path_to_use, is_temp = _vcf_path_for_cyvcf2(vcf_path)
    try:
        if is_temp:
            print("[INFO] Decompressed .gz to temp file for reading.")
        reader = cyvcf2.VCF(str(path_to_use))
        for record in reader:
            if len(variants) >= max_count:
                break
            clnsig = record.INFO.get("CLNSIG")
            if not _is_vus(clnsig):
                continue
            chrom = record.CHROM
            pos = record.POS
            ref = record.REF
            alt = record.ALT
            if not alt:
                continue
            var_str = _format_variant(chrom, pos, ref, alt)
            variants.append(var_str)
        reader.close()
    except Exception as e:
        print(f"[ERROR] Failed to read 2020 VCF: {e}")
        return []
    finally:
        if is_temp and path_to_use.exists():
            try:
                path_to_use.unlink()
            except Exception:
                pass
    print(f"[SUCCESS] Collected {len(variants)} VUS from 2020 ClinVar.")
    return variants


def build_current_lookup(vcf_path: Path) -> dict[str, str]:
    """Build coord -> CLNSIG for current ClinVar (first value if multi)."""
    lookup: dict[str, str] = {}
    print(f"[INFO] Building current ClinVar lookup from {vcf_path} ...")
    if not vcf_path.exists():
        print(f"[ERROR] File not found: {vcf_path}")
        return lookup
    path_to_use, is_temp = _vcf_path_for_cyvcf2(vcf_path)
    try:
        if is_temp:
            print("[INFO] Decompressed .gz to temp file for reading.")
        reader = cyvcf2.VCF(str(path_to_use))
        for record in reader:
            clnsig = record.INFO.get("CLNSIG")
            if clnsig is None:
                continue
            if isinstance(clnsig, (list, tuple)):
                clnsig = clnsig[0] if clnsig else ""
            clnsig = str(clnsig).strip()
            chrom = record.CHROM
            pos = record.POS
            ref = record.REF
            alt = record.ALT
            if not alt:
                continue
            key = _format_variant(chrom, pos, ref, alt)
            lookup[key] = clnsig
        reader.close()
        print(f"[SUCCESS] Loaded {len(lookup)} variants from current ClinVar.")
    except Exception as e:
        print(f"[ERROR] Failed to read current VCF: {e}")
    finally:
        if is_temp and path_to_use.exists():
            try:
                path_to_use.unlink()
            except Exception:
                pass
    return lookup


def _resolve_2020_path() -> Path:
    """Use preferred path; fall back to archive filename if present."""
    if VCF_2020.exists():
        return VCF_2020
    if VCF_2020_ALT.exists():
        return VCF_2020_ALT
    if VCF_2020_ALT2.exists():
        return VCF_2020_ALT2
    return VCF_2020


def _resolve_current_path() -> Path:
    """Use preferred path; fall back to raw download filename if present."""
    if VCF_CURRENT.exists():
        return VCF_CURRENT
    if VCF_CURRENT_ALT.exists():
        return VCF_CURRENT_ALT
    return VCF_CURRENT


def main() -> None:
    print("[INFO] ClinVar Time Machine validation — Phase 1")
    print("-" * 60)

    vcf_2020 = _resolve_2020_path()
    vus_list = collect_vus_from_2020(vcf_2020, NUM_VUS_TO_TAKE)
    if not vus_list:
        sys.exit(1)

    print(f"[INFO] Running triage pipeline on {len(vus_list)} VUS (no symptom keyword)...")
    response = asyncio.run(
        run_triage_pipeline(
            vus_list,
            symptom_keyword="",
            semaphore=asyncio.Semaphore(3),
        )
    )

    top5 = response.triage_results[:TOP_N]
    print(f"[INFO] Top {TOP_N} variants by our score:")
    for i, item in enumerate(top5, start=1):
        print(f"  {i}. {item.variant}  score={item.score}  — {(item.reason or '')[:60]}...")

    current_lookup = build_current_lookup(_resolve_current_path())
    if not current_lookup:
        print("[WARNING] Could not load current ClinVar; skipping cross-reference.")
        return

    print("-" * 60)
    print("[REPORT] Cross-reference with current ClinVar:")
    upgraded = 0
    for item in top5:
        current_sig = current_lookup.get(item.variant, "(not found in current release)")
        if current_sig == PATHOGENIC_CLNSIG:
            print(f"  [SUCCESS] Variant {item.variant} upgraded to Pathogenic (score={item.score})")
            upgraded += 1
        else:
            print(f"  — {item.variant}  current CLNSIG: {current_sig}  (score={item.score})")

    print("-" * 60)
    print(f"[REPORT] Summary: {upgraded} of Top {TOP_N} are Pathogenic in current ClinVar.")
    if upgraded > 0:
        print("[SUCCESS] Time Machine validation: our tool highly ranks variants that are now Pathogenic.")
    else:
        print("[INFO] None of Top 5 are Pathogenic in current release (run with more VUS or check data).")


if __name__ == "__main__":
    main()
