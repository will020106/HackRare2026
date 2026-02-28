"""
Single source of truth for the VCV000055441 demo variant.

Edit the values below to change what the backend computes and the frontend displays.
All derived features (severity, dispersion, AF check, score) are recomputed from these inputs.
"""

MANUAL_VARIANT = {
    "vcv": "VCV000055441",
    "gene": "BRCA2",
    "rsid": "rs80359065",

    "submitter_counts": {
        "pathogenic": 1,
        "likely_pathogenic": 1,
        "uncertain_significance": 3,
        "likely_benign": 1,
        "benign": 0,
    },

    "review_status": {
        "stars": 1,
        "text": "criteria provided, single submitter",
    },

    "af": {
        "max_af": 0.0002,
        "popmax_population": "European (non-Finnish)",
        "threshold": 0.005,
    },

    # Weight used in the overall ConflictScore formula for review status.
    # Range [0, 1]. Lower = less trusted review.
    "review_weight": 0.2,
}
