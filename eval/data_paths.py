"""Resolve relocated feature data without rewriting historical hash manifests."""
from pathlib import Path

FEATURE_DATA = Path("research/disclosure_features")
LEGACY_FEATURE_DATA = "\uacf5\uc2dc\ud53c\ucc9820\uac1c/"


def resolve_recorded_path(root, recorded_path):
    """Only the former feature-data prefix is relocated; other paths are unchanged."""
    name = str(recorded_path).replace("\\", "/")
    if name.startswith(LEGACY_FEATURE_DATA):
        return Path(root) / FEATURE_DATA / name[len(LEGACY_FEATURE_DATA):]
    return Path(root) / name
