"""Mission dossier system for artifact indexing, classification, and parity detection."""

from .models import ArtifactRef, MissionDossier, MissionDossierSnapshot
from .hasher import (
    WP_STATIC_PROJECTION_FIELDS,
    compute_dossier_snapshot_hash,
    hash_file,
    hash_file_with_validation,
    hash_wp_static_projection,
    wp_static_projection,
)
from .manifest import ManifestRegistry
from .events import (
    emit_artifact_indexed,
    emit_artifact_missing,
    emit_snapshot_computed,
    emit_parity_drift_detected,
)
from .snapshot import (
    compute_snapshot,
    compute_parity_hash_from_dossier,
    get_parity_hash_components,
    save_snapshot,
    load_snapshot,
    get_latest_snapshot,
)

__all__ = [
    "ArtifactRef",
    "MissionDossier",
    "MissionDossierSnapshot",
    "hash_file",
    "hash_file_with_validation",
    "compute_dossier_snapshot_hash",
    "wp_static_projection",
    "hash_wp_static_projection",
    "WP_STATIC_PROJECTION_FIELDS",
    "ManifestRegistry",
    "emit_artifact_indexed",
    "emit_artifact_missing",
    "emit_snapshot_computed",
    "emit_parity_drift_detected",
    "compute_snapshot",
    "compute_parity_hash_from_dossier",
    "get_parity_hash_components",
    "save_snapshot",
    "load_snapshot",
    "get_latest_snapshot",
]
