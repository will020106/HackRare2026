#!/usr/bin/env python3
"""
Spike-and-Recover validation: 3 known Pathogenic spikes hidden in 997 VUS noise.
We expect the Seizures-related spike (SCN1A) to rank in Top 3 when symptom is "Seizures".

Run from backend/ with: python spike_test.py
Requires: data/clinvar_2020.vcf.gz (see data/README.md).
"""

from __future__ import annotations

import asyncio
import random
import sys
from pathlib import Path

# Add backend to path so we can import app and clinvar_validator
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import cyvcf2
except ImportError:
    print("[ERROR] cyvcf2 is required. Install with: pip install cyvcf2")
    sys.exit(1)

from clinvar_validator import (
    _format_variant,
    _is_vus,
    _vcf_path_for_cyvcf2,
)
from app.triage_router import run_triage_pipeline

# Paths
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
VCF_2020 = DATA_DIR / "clinvar_2020.vcf.gz"
VCF_2020_ALT = DATA_DIR / "clinvar_20201219.vcf.gz"
VCF_2020_ALT2 = DATA_DIR / "clinvar_20201226.vcf.gz"

# Spikes: real variants that were VUS in the past, now recognized as Pathogenic
SPIKES = [
    "11-47359209-G-A",   # MYBPC3 — Cardiomyopathy
    "11-2591465-C-T",    # KCNQ1 — Long QT Syndrome
    "2-166009753-C-A",   # SCN1A — Epilepsy (target for "Seizures")
]
SPIKE_SET = frozenset(SPIKES)
TARGET_SPIKE = "2-166009753-C-A"  # SCN1A; should rank Top 3 for symptom "Seizures"
NUM_NOISE = 997
TOTAL = len(SPIKES) + NUM_NOISE  # 1000
TOP_N_REPORT = 10
EXPECT_TOP = 3  # SCN1A should be in top 3


def _resolve_2020_path() -> Path:
    if VCF_2020.exists():
        return VCF_2020
    if VCF_2020_ALT.exists():
        return VCF_2020_ALT
    if VCF_2020_ALT2.exists():
        return VCF_2020_ALT2
    return VCF_2020


def sample_vus_noise(vcf_path: Path, count: int, exclude: frozenset[str], max_scan: int = 100_000) -> list[str]:
    """
    Randomly sample `count` different VUS from the 2020 ClinVar VCF (up to max_scan rows),
    excluding any variant in `exclude`.
    """
    variants: list[str] = []
    path_to_use, is_temp = _vcf_path_for_cyvcf2(vcf_path)
    try:
        reader = cyvcf2.VCF(str(path_to_use))
        for record in reader:
            if len(variants) >= max_scan:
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
            if var_str in exclude:
                continue
            variants.append(var_str)
        reader.close()
    finally:
        if is_temp and path_to_use.exists():
            try:
                path_to_use.unlink()
            except Exception:
                pass

    if len(variants) < count:
        raise RuntimeError(
            f"Not enough VUS in VCF: found {len(variants)} after excluding spikes, need {count}. "
            "Use a full 2020 ClinVar VCF (see data/README.md)."
        )
    return random.sample(variants, count)


def main() -> None:
    print("[INFO] Spike-and-Recover validation")
    print(f"  Spikes (known Pathogenic): {SPIKES}")
    print(f"  Symptom: Seizures (target spike: SCN1A {TARGET_SPIKE})")
    print("-" * 60)

    vcf_2020 = _resolve_2020_path()
    if not vcf_2020.exists():
        print(f"[ERROR] 2020 ClinVar VCF not found: {vcf_2020}")
        print("[HINT] See data/README.md for download URLs.")
        sys.exit(1)

    print(f"[INFO] Sampling {NUM_NOISE} VUS from {vcf_2020.name} (excluding spikes) ...")
    noise = sample_vus_noise(vcf_2020, NUM_NOISE, SPIKE_SET)
    print(f"[SUCCESS] Sampled {len(noise)} noise variants.")

    combined = list(SPIKES) + list(noise)
    random.shuffle(combined)
    assert len(combined) == TOTAL, f"Expected {TOTAL} variants, got {len(combined)}"

    print(f"[INFO] Running triage pipeline on {TOTAL} variants with symptom 'Seizures' ...")
    response = asyncio.run(
        run_triage_pipeline(
            combined,
            symptom_keyword="Seizures",
            semaphore=asyncio.Semaphore(3),
        )
    )

    top10 = response.triage_results[:TOP_N_REPORT]
    print("-" * 60)
    print(f"[REPORT] Top {TOP_N_REPORT} variants:")
    for i, item in enumerate(top10, start=1):
        marker = "  <-- SPIKE (SCN1A)" if item.variant == TARGET_SPIKE else ""
        reason_preview = (item.reason or "")[:60]
        if len(item.reason or "") > 60:
            reason_preview += "..."
        print(f"  {item.rank}. {item.variant}  score={item.score:.2f}  {reason_preview}{marker}")

    target_rank = next((r.rank for r in response.triage_results if r.variant == TARGET_SPIKE), None)
    print("-" * 60)
    if target_rank is not None and target_rank <= EXPECT_TOP:
        print(f"[SUCCESS] SCN1A spike ranked #{target_rank} (within Top {EXPECT_TOP}).")
    elif target_rank is not None:
        print(f"[INFO] SCN1A spike ranked #{target_rank} (expected Top {EXPECT_TOP}).")
    else:
        print("[WARNING] SCN1A spike not found in results.")


if __name__ == "__main__":
    main()
