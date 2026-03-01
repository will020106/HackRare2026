"""
3D structural risk from AlphaFold: SASA of mutated residue → High (buried) vs Low (exposed).
Uses Biopython ShrakeRupley for Solvent Accessible Surface Area.
"""

from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)

ALPHAFOLD_API = "https://alphafold.ebi.ac.uk/api/prediction"
SASA_BURIED_THRESHOLD = 20.0  # Å²; below = buried/high risk
PTS_STRUCTURAL_HIGH_RISK = 25.0


def _sanitize_uniprot_id(raw: str | None) -> str:
    """Return base UniProt ID only (e.g. P22304.230 → P22304). AlphaFold API rejects versioned IDs."""
    if not raw:
        return ""
    return (raw.strip().split(".")[0] or "").strip()


async def _download_pdb(client: httpx.AsyncClient, uniprot_id: str) -> str | None:
    """Fetch AlphaFold prediction JSON and return PDB file URL, or None. Uses base ID only."""
    base_id = _sanitize_uniprot_id(uniprot_id)
    if not base_id:
        return None
    # URL must use strictly sanitized base ID: https://alphafold.ebi.ac.uk/api/prediction/{uniprot_id}
    url = f"{ALPHAFOLD_API}/{base_id}"
    try:
        r = await client.get(url, timeout=30.0)
        r.raise_for_status()
        data = r.json()
        # API returns array of predictions; take first
        if isinstance(data, list) and len(data) > 0:
            pred = data[0]
        elif isinstance(data, dict):
            pred = data
        else:
            return None
        return pred.get("pdbUrl") or pred.get("pdb_url")
    except Exception as e:
        logger.warning("AlphaFold API for %s: %s", base_id, e)
        return None


def _sasa_for_residue(pdb_path: Path, protein_position: int) -> float | None:
    """Compute SASA for the residue at 1-based protein_position using ShrakeRupley."""
    try:
        from Bio.PDB import PDBParser
        from Bio.PDB.SASA import ShrakeRupley

        parser = PDBParser(QUIET=True)
        structure = parser.get_structure("af", str(pdb_path))
        sr = ShrakeRupley()
        sr.compute(structure, level="A")  # atom-level SASA

        for model in structure:
            for chain in model:
                for residue in chain:
                    # (hetflag, resseq, icode); resseq is position in PDB
                    resseq = residue.id[1]
                    if resseq == protein_position:
                        sasa = sum(getattr(a, "sasa", 0.0) for a in residue)
                        return float(sasa)
        return None
    except Exception as e:
        logger.warning("SASA calculation for position %s: %s", protein_position, e)
        return None


async def get_structural_risk(
    client: httpx.AsyncClient,
    uniprot_id: str | None,
    protein_position: int | None,
) -> tuple[str, float]:
    """
    Return (structural_risk_label, score_delta).
    structural_risk_label: e.g. "High (Buried in core, SASA: 5.2)" or "Low (Exposed, SASA: 45.0)" or "Unknown".
    score_delta: +25 if buried (SASA < 20), else +0.
    Uses sanitized base UniProt ID (no version suffix) for AlphaFold API.
    """
    base_id = _sanitize_uniprot_id(uniprot_id)
    if not base_id:
        return ("Unknown (no UniProt ID)", 0.0)
    if protein_position is None:
        return (f"UniProt {base_id}; position unknown (SASA not computed)", 0.0)
    try:
        position_int = int(protein_position)
    except (TypeError, ValueError):
        return ("Unknown (invalid position)", 0.0)

    pdb_url = await _download_pdb(client, base_id)
    if not pdb_url:
        return ("Unknown (AlphaFold structure not found)", 0.0)

    fd = None
    path = None
    try:
        r = await client.get(pdb_url, timeout=60.0)
        r.raise_for_status()
        fd, path = tempfile.mkstemp(suffix=".pdb")
        with os.fdopen(fd, "wb") as f:
            f.write(r.content)
        fd = None
        pdb_path = Path(path)
        sasa = _sasa_for_residue(pdb_path, position_int)
        if sasa is None:
            return (f"Residue {position_int} not found in structure", 0.0)
        residue_label = f", residue {position_int} (1-based)"
        if sasa < SASA_BURIED_THRESHOLD:
            label = f"High (Buried in core, SASA: {sasa:.1f}{residue_label})"
            return (label, PTS_STRUCTURAL_HIGH_RISK)
        label = f"Low (Surface exposed, SASA: {sasa:.1f}{residue_label})"
        return (label, 0.0)
    except Exception as e:
        logger.warning("Structural risk fetch for %s: %s", base_id, e)
        return ("Unknown (error loading structure)", 0.0)
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except Exception:
                pass
        if path and os.path.exists(path):
            try:
                os.unlink(path)
            except Exception:
                pass
