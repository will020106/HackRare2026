"""Unit tests for feature computations."""

import pytest

from app.features import (
    compute_af_sanity,
    compute_dispersion,
    compute_presence_flags,
    compute_severity,
)


# ── Dispersion ──────────────────────────────────────────────────────────────

class TestDispersion:
    def test_uniform_five(self):
        counts = {
            "pathogenic": 1, "likely_pathogenic": 1,
            "uncertain_significance": 1, "likely_benign": 1, "benign": 1,
        }
        max_vs, disp = compute_dispersion(counts)
        assert max_vs == pytest.approx(0.2)
        assert disp == pytest.approx(0.8)

    def test_single_dominant(self):
        counts = {
            "pathogenic": 10, "likely_pathogenic": 0,
            "uncertain_significance": 0, "likely_benign": 0, "benign": 0,
        }
        max_vs, disp = compute_dispersion(counts)
        assert max_vs == pytest.approx(1.0)
        assert disp == pytest.approx(0.0)

    def test_all_zero(self):
        counts = {
            "pathogenic": 0, "likely_pathogenic": 0,
            "uncertain_significance": 0, "likely_benign": 0, "benign": 0,
        }
        max_vs, disp = compute_dispersion(counts)
        assert max_vs == 0.0
        assert disp == 0.0

    def test_two_categories(self):
        counts = {
            "pathogenic": 3, "likely_pathogenic": 0,
            "uncertain_significance": 7, "likely_benign": 0, "benign": 0,
        }
        max_vs, disp = compute_dispersion(counts)
        assert max_vs == pytest.approx(0.7)
        assert disp == pytest.approx(0.3)


# ── Severity Classification ────────────────────────────────────────────────

class TestSeverity:
    def _flags(self, plp=False, vus=False, blb=False):
        return {"has_PLP": plp, "has_VUS": vus, "has_BLB": blb}

    def test_plp_vs_blb(self):
        cls, val = compute_severity(self._flags(plp=True, blb=True))
        assert cls == "P/LP vs B/LB"
        assert val == 1.0

    def test_plp_vs_vus(self):
        cls, val = compute_severity(self._flags(plp=True, vus=True))
        assert cls == "P/LP vs VUS"
        assert val == 0.7

    def test_vus_vs_blb(self):
        cls, val = compute_severity(self._flags(vus=True, blb=True))
        assert cls == "VUS vs B/LB"
        assert val == 0.5

    def test_no_conflict(self):
        cls, val = compute_severity(self._flags())
        assert cls == "No meaningful conflict"
        assert val == 0.0

    def test_all_present_picks_highest(self):
        """When all flags are true, P/LP vs B/LB takes priority."""
        cls, val = compute_severity(self._flags(plp=True, vus=True, blb=True))
        assert cls == "P/LP vs B/LB"
        assert val == 1.0

    def test_plp_only(self):
        cls, val = compute_severity(self._flags(plp=True))
        assert cls == "No meaningful conflict"
        assert val == 0.0


# ── AF Redflag Threshold ───────────────────────────────────────────────────

class TestAFSanity:
    def test_null_af(self):
        flag, note = compute_af_sanity(None, 0.005)
        assert flag is None
        assert note == "AF not available"

    def test_below_threshold(self):
        flag, note = compute_af_sanity(0.0002, 0.005)
        assert flag is False
        assert "< threshold" in note

    def test_at_threshold(self):
        flag, note = compute_af_sanity(0.005, 0.005)
        assert flag is True
        assert ">= threshold" in note

    def test_above_threshold(self):
        flag, note = compute_af_sanity(0.05, 0.005)
        assert flag is True

    def test_zero_af(self):
        flag, note = compute_af_sanity(0.0, 0.005)
        assert flag is False
