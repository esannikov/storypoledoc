#!/usr/bin/env python3
"""Deterministic release manifest for the StorypoleDoc method and runtime."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


RELEASE_SCHEMA = "storypoledoc.system-release/1.0"
MANIFEST_NAME = "SYSTEM_RELEASE.json"
RELEASE_BOUNDARY = {
    "included": "runtime, tests, templates, method contracts, human and agent entrypoints",
    "excluded": "cases, source corpora, generated outputs, caches and prior results",
}

# Only files that define behaviour, contracts, or entrypoints belong to the
# frozen method. Cases, generated outputs, caches, and the manifest itself do not.
RELEASE_ROOT_FILES = (
    "AGENTS.md",
    "AGENT_START.md",
    "ARTICLE_METHODS_BLUEPRINT.md",
    "DATA_CONTRACT.md",
    "DESIGN.md",
    "EXPERIMENT_PROTOCOL.md",
    "HYPOTHESIS_GRAPH.md",
    "METHOD_VALIDATION_PROTOCOL.md",
    "METHODOLOGY.md",
    "NWM_ADOPTION_NOTE.md",
    "PROVENANCE_FORMAT.md",
    "PRODUCT.md",
    "README.md",
    "REFERENCES.md",
    "RELEASE_CHECKLIST.md",
    "RIGHTS_AND_LEGAL.md",
    "START_HERE.md",
    "SYSTEM_BOUNDARY.md",
    "TEACHING_GUIDE.md",
    "WORLD_ATLAS.md",
    "WORLD_MODEL_API.md",
    "storypoledoc",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _stable_hash(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def release_paths(system_root: Path) -> list[Path]:
    """Return the explicit, case-free set of files that defines a release."""
    system_root = system_root.resolve()
    paths = [system_root / name for name in RELEASE_ROOT_FILES]
    for folder in ("code", "templates"):
        base = system_root / folder
        if base.is_dir():
            paths.extend(
                path for path in base.rglob("*")
                if path.is_file()
                and "__pycache__" not in path.parts
                and path.suffix not in {".pyc", ".pyo"}
                and path.name != ".DS_Store"
            )
    return sorted({path.resolve() for path in paths if path.is_file()})


def live_release_files(system_root: Path) -> dict[str, str]:
    system_root = system_root.resolve()
    return {
        str(path.relative_to(system_root)): _sha256(path)
        for path in release_paths(system_root)
    }


def build_release_manifest(system_root: Path, engine_version: str) -> dict[str, Any]:
    files = live_release_files(system_root)
    release_hash = _stable_hash({
        "schema": RELEASE_SCHEMA,
        "engine_version": engine_version,
        "boundary": RELEASE_BOUNDARY,
        "files": files,
    })
    return {
        "schema": RELEASE_SCHEMA,
        "release_id": f"storypoledoc-{engine_version}-{release_hash[:12]}",
        "engine_version": engine_version,
        "release_hash": release_hash,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "boundary": RELEASE_BOUNDARY,
        "files": files,
    }


def write_release_manifest(system_root: Path, engine_version: str, output: Path | None = None) -> dict[str, Any]:
    manifest = build_release_manifest(system_root, engine_version)
    target = (output or (system_root / MANIFEST_NAME)).resolve()
    target.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def check_release_manifest(
    system_root: Path, manifest_path: Path | None = None,
    expected_engine_version: str | None = None,
) -> dict[str, Any]:
    system_root = system_root.resolve()
    target = (manifest_path or (system_root / MANIFEST_NAME)).resolve()
    if not target.is_file():
        return {"ok": False, "manifest": str(target), "errors": ["release manifest is missing"]}
    try:
        manifest = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"ok": False, "manifest": str(target), "errors": [f"cannot read manifest: {exc}"]}
    errors: list[str] = []
    if manifest.get("schema") != RELEASE_SCHEMA:
        errors.append(f"unexpected schema: {manifest.get('schema')}")
    if expected_engine_version is not None and manifest.get("engine_version") != expected_engine_version:
        errors.append(
            f"engine version mismatch: manifest={manifest.get('engine_version')} live={expected_engine_version}"
        )
    live_files = live_release_files(system_root)
    recorded_files = manifest.get("files", {})
    missing = sorted(set(recorded_files) - set(live_files))
    added = sorted(set(live_files) - set(recorded_files))
    changed = sorted(name for name in set(live_files) & set(recorded_files) if live_files[name] != recorded_files[name])
    if missing:
        errors.append("missing files: " + ", ".join(missing))
    if added:
        errors.append("unrecorded files: " + ", ".join(added))
    if changed:
        errors.append("changed files: " + ", ".join(changed))
    expected_hash = _stable_hash({
        "schema": RELEASE_SCHEMA,
        "engine_version": manifest.get("engine_version"),
        "boundary": manifest.get("boundary"),
        "files": recorded_files,
    })
    if manifest.get("release_hash") != expected_hash:
        errors.append("recorded release_hash does not match manifest content")
    expected_id = f"storypoledoc-{manifest.get('engine_version')}-{expected_hash[:12]}"
    if manifest.get("release_id") != expected_id:
        errors.append("release_id does not match engine_version and release_hash")
    live_hash = _stable_hash({
        "schema": RELEASE_SCHEMA,
        "engine_version": manifest.get("engine_version"),
        "boundary": manifest.get("boundary"),
        "files": live_files,
    })
    return {
        "ok": not errors,
        "manifest": str(target),
        "release_id": manifest.get("release_id"),
        "release_hash": manifest.get("release_hash"),
        "live_release_hash": live_hash,
        "errors": errors,
    }


def pinned_release_for_case(system_root: Path, engine_version: str | None = None) -> dict[str, str]:
    status = check_release_manifest(system_root, expected_engine_version=engine_version)
    if not status["ok"]:
        raise RuntimeError("System release is not frozen: " + "; ".join(status["errors"]))
    return {"release_id": str(status["release_id"]), "release_hash": str(status["release_hash"])}


def verify_case_release(case_dir: Path, system_root: Path, engine_version: str | None = None) -> dict[str, Any]:
    config_path = case_dir.resolve() / "case.json"
    config = json.loads(config_path.read_text(encoding="utf-8")) if config_path.is_file() else {}
    enforce = bool(config.get("experiment", {}).get("enforce_frozen_release", False))
    pinned = config.get("system_release") or {}
    live = check_release_manifest(system_root, expected_engine_version=engine_version)
    errors: list[str] = []
    if enforce and not pinned:
        errors.append("case does not pin system_release")
    if enforce and not live["ok"]:
        errors.append("live system release is not clean")
    if pinned and live.get("release_hash") != pinned.get("release_hash"):
        errors.append("case release hash differs from the live frozen release")
    return {"ok": not errors, "enforced": enforce, "pinned": pinned, "live": live, "errors": errors}
