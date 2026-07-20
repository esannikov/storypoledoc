#!/usr/bin/env python3
"""Isolated agent packets and fail-closed promotion into canonical case data."""

from __future__ import annotations

import json
import os
import shutil
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from storypoledoc_core import file_sha256, stable_hash, write_json


PACKET_SCHEMA = "storypoledoc.agent-packet/1.0"
REVIEW_SCHEMA = "storypoledoc.packet-review/1.0"
RECEIPT_SCHEMA = "storypoledoc.promotion-receipt/1.0"

DATA_FIELDS: dict[str, tuple[tuple[str, str], ...]] = {
    "sources.json": (("sources", "source_id"),),
    "evidence.json": (("evidence_items", "evidence_id"),),
    "entities.json": (("entities", "entity_id"),),
    "events.json": (("events", "event_id"),),
    "claims.json": (("claims", "claim_id"),),
    "interpretations.json": (("interpretations", "interpretation_id"),),
    "simulations.json": (("simulations", "simulation_id"),),
    "narrative.json": (("threads", "thread_id"), ("scenes", "scene_id")),
    "qa.json": (("items", "qa_id"),),
    "rights.json": (("screen_uses", "use_id"),),
    "places.json": (("places", "place_id"), ("routes", "route_id")),
    "artworks.json": (("artworks", "artwork_id"),),
    "relations.json": (("relations", "relation_id"),),
    "hypotheses.json": (
        ("evidence_nodes", "node_id"),
        ("hypotheses", "hypothesis_id"),
        ("relations", "relation_id"),
    ),
}

SINGLETON_FILES = ("storyspace.json", "screenplay.json")
ROLE_FILES: dict[str, set[str]] = {
    "scope_corpus": {"sources.json"},
    "extraction": {
        "sources.json", "evidence.json", "entities.json", "events.json",
        "places.json", "artworks.json", "relations.json",
    },
    "verification": {
        "evidence.json", "claims.json", "hypotheses.json", "qa.json",
    },
    "narrative": {
        "interpretations.json", "simulations.json", "narrative.json",
        "storyspace.json", "screenplay.json", "rights.json", "qa.json",
    },
    "comparison": set(),
}
CURRENT_CASE_ACCESS = {
    "scope_corpus": "protocol_only",
    "extraction": "admitted_sources_only",
    "verification": "assigned_submitted_packet",
    "narrative": "promoted_canonical_only",
    "comparison": "sealed_pre_holdout_run",
}


class PacketError(ValueError):
    """A packet is unsafe or incomplete and must not be promoted."""


def _within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _read(path: Path, default: Any = None) -> Any:
    if not path.is_file():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def _data_file_has_content(path: Path) -> bool:
    payload = _read(path, {})
    if path.name in DATA_FIELDS:
        return any(bool(payload.get(field, [])) for field, _ in DATA_FIELDS[path.name])
    if path.name == "storyspace.json":
        storyspace = payload.get("storyspace", payload)
        if not isinstance(storyspace, dict):
            return False
        orientation = storyspace.get("orientation", {})
        return any(bool(value) for value in orientation.values()) or any(
            bool(storyspace.get(key)) for key in (
                "story_paths", "world_forces", "timeline_lanes", "scene_ideas",
                "visual_atlas", "source_constellations",
            )
        )
    if path.name == "screenplay.json":
        screenplay = payload.get("screenplay", payload)
        return bool(isinstance(screenplay, dict) and screenplay.get("sequences"))
    return bool(payload)


def packet_files(packet_dir: Path) -> list[Path]:
    packet_dir = packet_dir.resolve()
    files = [packet_dir / "manifest.json"]
    files.extend(path for path in (packet_dir / "data").glob("*.json") if path.is_file())
    files.extend(path for path in (packet_dir / "artifacts").rglob("*") if path.is_file())
    return sorted(path for path in files if path.is_file())


def packet_hash(packet_dir: Path) -> str:
    """Hash the submitted content; review.json is excluded to avoid self-reference."""
    packet_dir = packet_dir.resolve()
    return stable_hash({
        str(path.relative_to(packet_dir)): file_sha256(path)
        for path in packet_files(packet_dir)
    })


def init_packet(
    case_dir: Path, template_dir: Path, *, packet_id: str, role: str,
    operator: str, holdout_access: str = "none",
) -> Path:
    case_dir = case_dir.resolve()
    if role not in ROLE_FILES:
        raise PacketError(f"Unknown role: {role}")
    if not packet_id or any(char not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for char in packet_id):
        raise PacketError("packet_id may contain only letters, digits, hyphen and underscore")
    target = case_dir / "research" / "agent_packets" / packet_id
    if target.exists():
        raise PacketError(f"Packet already exists: {target}")
    shutil.copytree(template_dir, target)
    case_data_template = template_dir.parent / "case" / "data"
    if case_data_template.is_dir():
        shutil.copytree(case_data_template, target / "data")
    case_config = _read(case_dir / "case.json", {})
    manifest = _read(target / "manifest.json", {})
    manifest.update({
        "schema": PACKET_SCHEMA,
        "packet_id": packet_id,
        "case_id": case_config.get("case_id", case_dir.name),
        "role": role,
        "created_by": operator,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "draft",
        "allowed_data_files": sorted(ROLE_FILES[role]),
        "independence": {
            "prior_case_outputs_access": "none",
            "other_agent_packets_access": "none",
            "current_case_access": CURRENT_CASE_ACCESS[role],
            "assigned_packet_ids": [],
            "holdout_access": holdout_access,
            "conflicts_or_prior_knowledge": [],
        },
    })
    write_json(target / "manifest.json", manifest)
    return target


def validate_packet(packet_dir: Path, case_dir: Path | None = None, *, require_review: bool = True) -> dict[str, Any]:
    packet_dir = packet_dir.resolve()
    errors: list[str] = []
    manifest = _read(packet_dir / "manifest.json", {})
    if manifest.get("schema") != PACKET_SCHEMA:
        errors.append("invalid or missing packet schema")
    packet_id = str(manifest.get("packet_id") or "")
    role = manifest.get("role")
    if role not in ROLE_FILES:
        errors.append(f"unknown role: {role}")
    if manifest.get("status") != "submitted":
        errors.append("packet status must be submitted")
    created_by = str(manifest.get("created_by") or "")
    if not created_by:
        errors.append("created_by is required")
    independence = manifest.get("independence") or {}
    if independence.get("prior_case_outputs_access") != "none":
        errors.append("clean passes must declare prior_case_outputs_access=none")
    if independence.get("current_case_access") != CURRENT_CASE_ACCESS.get(str(role)):
        errors.append(f"role {role} has an invalid current_case_access declaration")
    if role == "verification" and not independence.get("assigned_packet_ids"):
        errors.append("verification must name assigned submitted packet IDs")
    if role != "comparison" and independence.get("holdout_access") != "none":
        errors.append("pre-comparison roles must declare holdout_access=none")
    if role == "comparison" and any(_data_file_has_content(path) for path in (packet_dir / "data").glob("*.json")):
        errors.append("comparison packets are reports only and cannot carry canonical data")
    allowed = set(manifest.get("allowed_data_files") or [])
    expected_allowed = ROLE_FILES.get(str(role), set())
    if not allowed.issubset(expected_allowed):
        errors.append("manifest expands the role's allowed_data_files")
    for path in (packet_dir / "data").glob("*.json"):
        if path.name not in allowed and _data_file_has_content(path):
            errors.append(f"role {role} cannot submit non-empty {path.name}")
    if case_dir is not None:
        case_dir = case_dir.resolve()
        expected_root = case_dir / "research" / "agent_packets"
        if not _within(packet_dir, expected_root):
            errors.append("packet must be inside case/research/agent_packets")
        case_config = _read(case_dir / "case.json", {})
        if manifest.get("case_id") != case_config.get("case_id", case_dir.name):
            errors.append("packet case_id does not match canonical case")
    for evidence in (_read(packet_dir / "data" / "evidence.json", {}) or {}).get("evidence_items", []):
        ref = evidence.get("artifact_ref") or {}
        raw = ref.get("text_snapshot_path") or ref.get("path")
        expected_hash = ref.get("sha256")
        if not raw:
            continue
        artifact = (packet_dir / str(raw)).resolve()
        if not _within(artifact, packet_dir / "artifacts"):
            errors.append(f"evidence {evidence.get('evidence_id')} artifact escapes packet/artifacts")
        elif not artifact.is_file():
            errors.append(f"evidence {evidence.get('evidence_id')} artifact is missing")
        elif not expected_hash or file_sha256(artifact) != expected_hash:
            errors.append(f"evidence {evidence.get('evidence_id')} artifact hash mismatch")
    current_hash = packet_hash(packet_dir) if (packet_dir / "manifest.json").is_file() else None
    review = _read(packet_dir / "review.json", {})
    if require_review:
        if review.get("schema") != REVIEW_SCHEMA:
            errors.append("independent review is missing")
        if review.get("verdict") != "pass":
            errors.append("review verdict must be pass")
        if not review.get("independent"):
            errors.append("reviewer must declare independence")
        if not review.get("reviewer") or review.get("reviewer") == created_by:
            errors.append("reviewer must differ from packet creator")
        if review.get("packet_hash") != current_hash:
            errors.append("review packet_hash is missing or stale")
    return {
        "ok": not errors,
        "packet_id": packet_id,
        "role": role,
        "packet_hash": current_hash,
        "errors": errors,
    }


def _canonical_hash(case_dir: Path) -> str:
    paths = [case_dir / "case.json"] + sorted((case_dir / "data").glob("*.json"))
    return stable_hash({str(path.relative_to(case_dir)): file_sha256(path) for path in paths if path.is_file()})


def _rewrite_artifact_refs(payload: dict[str, Any], packet_id: str) -> dict[str, Any]:
    payload = deepcopy(payload)
    for item in payload.get("evidence_items", []):
        ref = item.get("artifact_ref") or {}
        key = "text_snapshot_path" if ref.get("text_snapshot_path") else "path"
        raw = ref.get(key)
        if raw:
            relative = Path(str(raw))
            if relative.parts and relative.parts[0] == "artifacts":
                relative = Path(*relative.parts[1:])
            ref[key] = str(Path("artifacts") / "agent_packets" / packet_id / relative)
            ref.setdefault("seal_mode", "copy")
    return payload


def promote_packet(case_dir: Path, packet_dir: Path, *, operator: str) -> dict[str, Any]:
    """Append a reviewed packet without overwriting any existing canonical ID."""
    case_dir = case_dir.resolve()
    packet_dir = packet_dir.resolve()
    status = validate_packet(packet_dir, case_dir, require_review=True)
    if not status["ok"]:
        raise PacketError("Packet rejected: " + "; ".join(status["errors"]))
    manifest = _read(packet_dir / "manifest.json", {})
    if manifest.get("role") == "comparison":
        raise PacketError("Comparison packets are held-out reports and cannot be promoted")
    packet_id = str(manifest["packet_id"])
    receipt_path = case_dir / "research" / "promotion_receipts" / f"{packet_id}.json"
    if receipt_path.exists():
        raise PacketError(f"Packet already promoted: {packet_id}")

    before_hash = _canonical_hash(case_dir)
    updates: dict[Path, dict[str, Any]] = {}
    promoted_counts: dict[str, int] = {}
    for filename, fields in DATA_FIELDS.items():
        packet_path = packet_dir / "data" / filename
        if not packet_path.is_file() or not _data_file_has_content(packet_path):
            continue
        incoming = _rewrite_artifact_refs(_read(packet_path, {}), packet_id)
        canonical_path = case_dir / "data" / filename
        canonical = _read(canonical_path, {}) or {}
        for field, id_field in fields:
            new_items = incoming.get(field, [])
            old_items = canonical.get(field, [])
            old_ids = {str(item.get(id_field)) for item in old_items if item.get(id_field)}
            new_ids = [str(item.get(id_field) or "") for item in new_items]
            if any(not item_id for item_id in new_ids):
                raise PacketError(f"{filename}.{field} contains an item without {id_field}")
            if len(new_ids) != len(set(new_ids)):
                raise PacketError(f"{filename}.{field} contains duplicate IDs")
            collisions = sorted(old_ids & set(new_ids))
            if collisions:
                raise PacketError(f"{filename}.{field} ID collision: {', '.join(collisions)}")
            canonical[field] = old_items + new_items
            if new_items:
                promoted_counts[f"{filename}:{field}"] = len(new_items)
        updates[canonical_path] = canonical

    for filename in SINGLETON_FILES:
        packet_path = packet_dir / "data" / filename
        if not packet_path.is_file() or not _data_file_has_content(packet_path):
            continue
        canonical_path = case_dir / "data" / filename
        if canonical_path.is_file() and _data_file_has_content(canonical_path):
            raise PacketError(f"{filename} is already populated; singleton overwrite is forbidden")
        updates[canonical_path] = _read(packet_path, {})
        promoted_counts[filename] = 1

    if not updates:
        raise PacketError("Packet contains no promotable canonical data")

    artifact_target = case_dir / "artifacts" / "agent_packets" / packet_id
    if artifact_target.exists():
        raise PacketError(f"Artifact target already exists: {artifact_target}")
    source_artifacts = packet_dir / "artifacts"
    if source_artifacts.is_dir():
        shutil.copytree(source_artifacts, artifact_target)

    staged: list[tuple[Path, Path]] = []
    try:
        for canonical_path, payload in updates.items():
            canonical_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = canonical_path.with_name(f".{canonical_path.name}.{packet_id}.tmp")
            write_json(temporary, payload)
            staged.append((temporary, canonical_path))
        for temporary, canonical_path in staged:
            os.replace(temporary, canonical_path)
    except Exception:
        for temporary, _ in staged:
            temporary.unlink(missing_ok=True)
        if artifact_target.exists():
            shutil.rmtree(artifact_target)
        raise

    after_hash = _canonical_hash(case_dir)
    receipt = {
        "schema": RECEIPT_SCHEMA,
        "packet_id": packet_id,
        "packet_hash": status["packet_hash"],
        "case_id": manifest.get("case_id"),
        "role": manifest.get("role"),
        "created_by": manifest.get("created_by"),
        "reviewer": _read(packet_dir / "review.json", {}).get("reviewer"),
        "promoted_by": operator,
        "promoted_at": datetime.now(timezone.utc).isoformat(),
        "canonical_hash_before": before_hash,
        "canonical_hash_after": after_hash,
        "promoted_counts": promoted_counts,
    }
    write_json(receipt_path, receipt)
    return receipt
