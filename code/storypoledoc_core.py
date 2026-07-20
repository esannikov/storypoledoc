#!/usr/bin/env python3
"""Deterministic, dependency-free core for StorypoleDoc."""

from __future__ import annotations

import hashlib
import html
import json
import re
import calendar
import platform
import shutil
import sys
from copy import deepcopy
from dataclasses import dataclass, asdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

VERIFICATION_ORDER = {
    "unverified": 0,
    "existence_verified": 1,
    "content_verified": 2,
    "agent_verified": 3,
    "human_verified": 4,
}

ENGINE_VERSION = "3.4.0"

ALIGNMENT_STATUSES = {"direct", "qualified", "context", "contradicts", "unsupported", "pending"}
SCREEN_USE_STATUSES = {"cleared", "not_applicable", "review_required", "blocked"}
REVIEW_STATUSES = {"pending", "approved", "rejected", "not_required"}
QA_STATUSES = {"pending", "agent_pass", "human_pass", "failed"}
HYPOTHESIS_STATUSES = {"candidate", "open", "contested", "weakened", "refuted"}
HYPOTHESIS_RELATIONS = {"supports", "refutes", "context", "uncertain"}
HYPOTHESIS_NODE_KINDS = {
    "event", "process", "object", "person", "group", "institution", "place",
    "claim", "source_cluster", "observation", "unknown",
}


@dataclass
class Issue:
    code: str
    severity: str
    record_id: str
    message: str
    fix: str
    category: str = "mechanism"


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def stable_hash(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def engine_hash() -> str:
    root = Path(__file__).resolve().parent
    names = (
        "storypoledoc_core.py", "storypoledoc.py", "storypoledoc_packets.py",
        "storypoledoc_release.py", "method_benchmark.py",
        "workbench_template.html", "screenplay_reader_template.html",
    )
    return stable_hash({name: file_sha256(root / name) for name in names if (root / name).is_file()})


def hash_files(root: Path, paths: list[Path]) -> dict[str, str]:
    return {str(path.relative_to(root)): file_sha256(path) for path in sorted(paths) if path.is_file()}


def audit_entry(seq: int, event: str, payload: dict[str, Any], prev_hash: str | None) -> dict[str, Any]:
    base = {"seq": seq, "event": event, "payload": payload, "prev_hash": prev_hash}
    return {**base, "hash": stable_hash(base)}


def verify_audit_entries(entries: list[dict[str, Any]]) -> tuple[bool, str]:
    previous = None
    for expected_seq, entry in enumerate(entries, 1):
        if entry.get("seq") != expected_seq or entry.get("prev_hash") != previous:
            return False, f"broken chain at seq {expected_seq}"
        base = {"seq": entry.get("seq"), "event": entry.get("event"), "payload": entry.get("payload"), "prev_hash": entry.get("prev_hash")}
        if entry.get("hash") != stable_hash(base):
            return False, f"hash mismatch at seq {expected_seq}"
        previous = entry.get("hash")
    return True, "ok"


def time_key(value: str | int | None) -> tuple[int, int, int, str]:
    if value is None:
        return (9999, 12, 31, "")
    text = str(value).strip()
    match = re.fullmatch(r"(-?\d{1,4})(?:-(\d{2}))?(?:-(\d{2}))?", text)
    if not match:
        return (9999, 12, 31, text)
    year = int(match.group(1))
    month = int(match.group(2) or 1)
    day = int(match.group(3) or 1)
    return (year, month, day, text)


def valid_time(value: str | int | None) -> bool:
    if value is None:
        return False
    year, month, day, raw = time_key(value)
    if year == 9999 or not 1 <= month <= 12 or not 1 <= day <= 31:
        return False
    if year > 0 and len(raw) == 10:
        try:
            date(year, month, day)
        except ValueError:
            return False
    return True


def cutoff_key(value: str | int | None) -> tuple[int, int, int, str]:
    """Interpret a replay cutoff as the end of the requested period."""
    year, month, day, raw = time_key(value)
    if year == 9999:
        return (year, month, day, raw)
    if re.fullmatch(r"-?\d{1,4}", raw):
        return (year, 12, 31, raw)
    if re.fullmatch(r"-?\d{1,4}-\d{2}", raw):
        return (year, month, calendar.monthrange(year, month)[1], raw)
    return (year, month, day, raw)


def parse_source_registry(path: Path) -> list[dict[str, Any]]:
    """Compatibility reader for the legacy v0 Markdown source registry."""
    if not path.exists():
        return []
    sources = []
    pattern = re.compile(r"^\|\s*(S\d+)\s*\|\s*(E[1-5])\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|$")
    for line in path.read_text(encoding="utf-8").splitlines():
        match = pattern.match(line)
        if not match:
            continue
        sid, tier, citation, purpose, verification = match.groups()
        sources.append({
            "source_id": sid,
            "citation": citation,
            "kind": "legacy_unspecified",
            "evidence_tier": tier,
            "verification_status": "unverified" if "pending" in verification else "existence_verified",
            "identifiers": {},
            "source_available_from": None,
            "independence_group": sid,
            "rights": {"status": "unknown"},
            "purpose": purpose,
            "legacy_verification_note": verification,
        })
    return sources


def legacy_event(delta: dict[str, Any], recorded_at: str | None) -> dict[str, Any]:
    event_type = delta.get("event_type", "unspecified")
    entity = delta.get("entity")
    subject_only = event_type in {"born", "died", "reframed"}
    actors = [] if subject_only else ([entity] if entity else [])
    subjects = [entity] if subject_only and entity else []
    effects: list[dict[str, Any]] = []
    if event_type == "born" and entity:
        effects.append({"op": "set", "entity_id": entity, "path": "/alive", "value": True})
    elif event_type == "died" and entity:
        effects.append({"op": "set", "entity_id": entity, "path": "/alive", "value": False})
    custody = delta.get("custody")
    if custody:
        effects.append({
            "op": "transfer",
            "asset_id": custody.get("object"),
            "portion_id": custody.get("portion_id"),
            "from": custody.get("from"),
            "to": custody.get("to"),
            "note": custody.get("note", ""),
        })
    return {
        "event_id": delta.get("id"),
        "record_type": "fact",
        "valid_time": {
            "start": delta.get("date") or str(delta.get("tick", "")),
            "end": None,
            "precision": "day" if delta.get("date") and len(str(delta["date"])) == 10 else "legacy",
        },
        "recorded_at": delta.get("recorded_at"),
        "event_type": event_type,
        "actor_ids": actors,
        "subject_ids": subjects,
        "object_ids": [custody["object"]] if custody and custody.get("object") else [],
        "place_ids": [],
        "question_ids": delta.get("question_ids", []),
        "lane": delta.get("lane", "unspecified"),
        "summary": delta.get("text", ""),
        "effects": effects,
        "evidence_refs": [{
            "source_id": sid,
            "locator": "",
            "quote": "",
            "support": "supports",
            "verification": "unverified",
        } for sid in delta.get("sources", [])],
        "confidence_legacy": delta.get("confidence"),
        "legacy_evidence_class": delta.get("evidence_class"),
        "inherited_batch_recorded_at": recorded_at,
        "dramaturgy": {},
    }


def payload_list(document: Any, key: str) -> list[dict[str, Any]]:
    """Read either {key: [...]} or a bare list without silently accepting other shapes."""
    if isinstance(document, list):
        return document
    if isinstance(document, dict):
        value = document.get(key, [])
        return value if isinstance(value, list) else []
    return []


def locator_text(locator: Any) -> str:
    if isinstance(locator, dict):
        direct = locator.get("value") or locator.get("label")
        if direct:
            return str(direct).strip()
        return "; ".join(f"{key}: {value}" for key, value in locator.items() if value is not None and str(value).strip())
    return str(locator or "").strip()


def normalized_text(value: str) -> str:
    return " ".join(str(value).replace("\u00ad", "").split()).casefold()


def resolve_case_path(case_dir: Path, value: str) -> Path:
    root = case_dir.resolve()
    path = Path(value).expanduser()
    resolved = path.resolve() if path.is_absolute() else (root / path).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"case artifact path escapes the case boundary: {value}") from exc
    return resolved


def evidence_refs_for(record: dict[str, Any], bundle: dict[str, Any]) -> list[dict[str, Any]]:
    """Resolve canonical evidence IDs while keeping v1 inline refs readable."""
    refs = [deepcopy(ref) for ref in record.get("evidence_refs", []) if isinstance(ref, dict)]
    evidence_by_id = bundle.get("evidence_by_id", {})
    record_id = (
        record.get("event_id") or record.get("version_id") or record.get("claim_id")
        or record.get("interpretation_id") or record.get("scene_id") or record.get("place_id")
        or record.get("route_id") or record.get("artwork_id") or record.get("relation_id") or "record"
    )
    for evidence_id in record.get("evidence_ids", []):
        item = evidence_by_id.get(evidence_id)
        if not item:
            refs.append({"evidence_id": evidence_id, "source_id": None, "locator": "", "quote": "", "verification": "unverified", "support": "supports"})
            continue
        link = next((link for link in item.get("links", []) if link.get("record_id") == record_id), {})
        verification = item.get("verification", {})
        refs.append({
            "evidence_id": evidence_id,
            "source_id": item.get("source_id"),
            "locator": locator_text(item.get("locator")),
            "quote": item.get("quote", ""),
            "support": link.get("relation", "supports"),
            "alignment": link.get("alignment", "pending"),
            "verification": verification.get("quote_status", "unverified"),
            "semantic_review": link.get("review_status", "unverified"),
        })
    return refs


def canonical_record_ids(bundle: dict[str, Any]) -> set[str]:
    ids: set[str] = set()
    for key, field in (
        ("events", "event_id"), ("claims", "claim_id"), ("interpretations", "interpretation_id"),
        ("simulations", "simulation_id"), ("scenes", "scene_id"), ("threads", "thread_id"),
        ("places", "place_id"), ("place_routes", "route_id"), ("artworks", "artwork_id"),
        ("world_relations", "relation_id"),
    ):
        ids.update(str(item.get(field)) for item in bundle.get(key, []) if item.get(field))
    for claim in bundle.get("claims", []):
        ids.update(str(version.get("version_id")) for version in claim.get("versions", []) if version.get("version_id"))
    for scene in screenplay_scenes(bundle.get("screenplay", {})):
        if scene.get("scene_id"):
            ids.add(str(scene["scene_id"]))
        ids.update(str(block.get("block_id")) for block in scene.get("blocks", []) if block.get("block_id"))
    return ids


def screenplay_scenes(screenplay: dict[str, Any]) -> list[dict[str, Any]]:
    """Flatten a screenplay while preserving sequence metadata on every scene."""
    scenes: list[dict[str, Any]] = []
    if not isinstance(screenplay, dict):
        return scenes
    for sequence in screenplay.get("sequences", []):
        for scene in sequence.get("scenes", []):
            scenes.append({
                **scene,
                "sequence_id": scene.get("sequence_id") or sequence.get("sequence_id"),
                "sequence_title": scene.get("sequence_title") or sequence.get("title"),
                "act": scene.get("act") or sequence.get("act"),
            })
    return scenes


def narrative_scene_from_screenplay(scene: dict[str, Any]) -> dict[str, Any]:
    """Expose screenplay scenes to the existing narrative validators and workbench."""
    blocks = scene.get("blocks", [])

    def merged(field: str) -> list[str]:
        values = list(scene.get(field, []))
        for block in blocks:
            values.extend(block.get(field, []))
        return list(dict.fromkeys(str(value) for value in values if value))

    record_refs = merged("record_refs") + merged("claim_refs") + merged("interpretation_refs") + merged("simulation_refs")
    return {
        "scene_id": scene.get("scene_id"),
        "screen_order": scene.get("screen_order"),
        "title": scene.get("title"),
        "mode": scene.get("mode", "documentary"),
        "on_screen_label": scene.get("on_screen_label"),
        "story_time": scene.get("story_time"),
        "focalization": scene.get("focalization"),
        "beat": scene.get("dramatic_action") or scene.get("beat", ""),
        "narrative_function": scene.get("narrative_function", ""),
        "visual_strategy": scene.get("visual_strategy", ""),
        "record_refs": list(dict.fromkeys(record_refs)),
        "evidence_ids": merged("evidence_ids"),
        "thread_ids": merged("thread_ids"),
        "screen_use_ids": merged("screen_use_ids"),
        "recorded_at": scene.get("recorded_at"),
    }


def load_case(case_dir: Path) -> dict[str, Any]:
    case_dir = case_dir.resolve()
    config = read_json(case_dir / "case.json", {})
    if not config:
        config = {
            "schema_version": "legacy",
            "case_id": case_dir.name,
            "title": case_dir.name,
            "questions": [],
            "human_review": {"status": "pending"},
        }

    structured_sources = read_json(case_dir / "data" / "sources.json")
    if structured_sources is None:
        sources = parse_source_registry(case_dir / "sources" / "source_registry.md")
        source_mode = "legacy_markdown"
    else:
        sources = structured_sources.get("sources", structured_sources if isinstance(structured_sources, list) else [])
        source_mode = "structured"

    event_doc = read_json(case_dir / "data" / "events.json")
    if event_doc is None:
        legacy = read_json(case_dir / "data" / "deltas.json", {"deltas": []})
        batch_time = legacy.get("meta", {}).get("record_time")
        events = [legacy_event(d, batch_time) for d in legacy.get("deltas", [])]
        event_mode = "legacy_deltas"
    else:
        events = event_doc.get("events", event_doc if isinstance(event_doc, list) else [])
        event_mode = "structured"

    entity_doc = read_json(case_dir / "data" / "entities.json", {"entities": []})
    entities = entity_doc.get("entities", entity_doc if isinstance(entity_doc, list) else [])
    if not entities:
        ids: set[str] = set()
        for event in events:
            for field in ("actor_ids", "subject_ids", "object_ids", "place_ids"):
                ids.update(x for x in event.get(field, []) if x)
            for effect in event.get("effects", []):
                ids.update(x for x in [effect.get("entity_id"), effect.get("asset_id"), effect.get("from"), effect.get("to")] if x)
        entities = [{"entity_id": eid, "name": eid.replace("_", " ").title(), "entity_type": "legacy_unspecified", "attributes": {}} for eid in sorted(ids)]

    claim_doc = read_json(case_dir / "data" / "claims.json", {"claims": []})
    claims = claim_doc.get("claims", claim_doc if isinstance(claim_doc, list) else [])
    for claim in claims:
        claim.setdefault("claim_id", claim.get("id"))
        for version in claim.get("versions", []):
            version.setdefault("version_id", version.get("vid"))
            if "evidence_refs" not in version:
                version["evidence_refs"] = [{
                    "source_id": sid,
                    "locator": "",
                    "quote": "",
                    "support": "supports",
                    "verification": "unverified",
                } for sid in version.get("sources", [])]

    evidence_items = payload_list(read_json(case_dir / "data" / "evidence.json", {"evidence_items": []}), "evidence_items")
    narrative_doc = read_json(case_dir / "data" / "narrative.json", {"threads": [], "scenes": []})
    qa_items = payload_list(read_json(case_dir / "data" / "qa.json", {"items": []}), "items")
    screen_uses = payload_list(read_json(case_dir / "data" / "rights.json", {"screen_uses": []}), "screen_uses")
    screenplay_doc = read_json(case_dir / "data" / "screenplay.json", {})
    screenplay = screenplay_doc.get("screenplay", screenplay_doc) if isinstance(screenplay_doc, dict) else {}
    storyspace_doc = read_json(case_dir / "data" / "storyspace.json", {})
    storyspace = storyspace_doc.get("storyspace", storyspace_doc) if isinstance(storyspace_doc, dict) else {}
    hypotheses_doc = read_json(case_dir / "data" / "hypotheses.json", {})
    hypotheses = hypotheses_doc.get("hypotheses", []) if isinstance(hypotheses_doc, dict) else []
    hypothesis_nodes = hypotheses_doc.get("evidence_nodes", []) if isinstance(hypotheses_doc, dict) else []
    hypothesis_relations = hypotheses_doc.get("relations", []) if isinstance(hypotheses_doc, dict) else []
    places_doc = read_json(case_dir / "data" / "places.json", {"places": [], "routes": []})
    places = payload_list(places_doc, "places")
    place_routes = payload_list(places_doc, "routes")
    artworks = payload_list(read_json(case_dir / "data" / "artworks.json", {"artworks": []}), "artworks")
    world_relations = payload_list(read_json(case_dir / "data" / "relations.json", {"relations": []}), "relations")
    narrative_scenes = payload_list(narrative_doc, "scenes")
    if not narrative_scenes and screenplay:
        narrative_scenes = [narrative_scene_from_screenplay(scene) for scene in screenplay_scenes(screenplay)]

    bundle = {
        "case_dir": case_dir,
        "config": config,
        "sources": sources,
        "evidence_items": evidence_items,
        "evidence_by_id": {item.get("evidence_id"): item for item in evidence_items if item.get("evidence_id")},
        "entities": entities,
        "events": events,
        "claims": claims,
        "interpretations": read_json(case_dir / "data" / "interpretations.json", {"interpretations": []}).get("interpretations", []),
        "simulations": read_json(case_dir / "data" / "simulations.json", {"simulations": []}).get("simulations", []),
        "threads": payload_list(narrative_doc, "threads"),
        "scenes": narrative_scenes,
        "screenplay": screenplay,
        "storyspace": storyspace,
        "hypotheses": hypotheses,
        "hypothesis_nodes": hypothesis_nodes,
        "hypothesis_relations": hypothesis_relations,
        "places": places,
        "place_routes": place_routes,
        "artworks": artworks,
        "world_relations": world_relations,
        "qa_items": qa_items,
        "screen_uses": screen_uses,
        "modes": {"sources": source_mode, "events": event_mode},
    }
    return bundle


def validate_case(bundle: dict[str, Any]) -> dict[str, Any]:
    issues: list[Issue] = []
    sources = bundle["sources"]
    evidence_items = bundle["evidence_items"]
    entities = bundle["entities"]
    events = bundle["events"]
    claims = bundle["claims"]
    interpretations = bundle["interpretations"]
    simulations = bundle["simulations"]
    threads = bundle["threads"]
    scenes = bundle["scenes"]
    screenplay = bundle.get("screenplay", {})
    storyspace = bundle.get("storyspace", {})
    hypotheses = bundle.get("hypotheses", [])
    hypothesis_nodes = bundle.get("hypothesis_nodes", [])
    hypothesis_relations = bundle.get("hypothesis_relations", [])
    places = bundle.get("places", [])
    place_routes = bundle.get("place_routes", [])
    artworks = bundle.get("artworks", [])
    world_relations = bundle.get("world_relations", [])
    script_scenes = screenplay_scenes(screenplay)
    qa_items = bundle["qa_items"]
    screen_uses = bundle["screen_uses"]
    config = bundle["config"]
    schema_v2 = str(config.get("schema_version", "")).startswith("2.")
    screenplay_required = bool(config.get("script_acceptance", {}).get("screenplay_required", False))
    storyspace_required = bool(config.get("script_acceptance", {}).get("storyspace_required", False))
    hypotheses_required = bool(config.get("script_acceptance", {}).get("hypotheses_required", False))
    world_atlas_required = bool(config.get("script_acceptance", {}).get("world_atlas_required", False))
    artworks_required = bool(config.get("script_acceptance", {}).get("artworks_required", False))
    world_atlas_evidence_required = bool(config.get("script_acceptance", {}).get("world_atlas_evidence_required", False))

    review_target_config = deepcopy(config)
    review_target_config.pop("reviews", None)
    review_target_config.pop("human_review", None)
    review_target_hash = stable_hash({
        "config": review_target_config, "sources": sources, "evidence_items": evidence_items,
        "entities": entities, "events": events, "claims": claims,
        "interpretations": interpretations, "simulations": simulations,
        "threads": threads, "scenes": scenes, "screenplay": screenplay, "storyspace": storyspace,
        "hypotheses": hypotheses, "hypothesis_nodes": hypothesis_nodes,
        "hypothesis_relations": hypothesis_relations,
        "places": places, "place_routes": place_routes, "artworks": artworks, "world_relations": world_relations,
        "qa_items": qa_items, "screen_uses": screen_uses,
    })

    def add(code: str, severity: str, rid: str, message: str, fix: str, category: str = "mechanism") -> None:
        issues.append(Issue(code, severity, rid or "case", message, fix, category))

    def duplicate_ids(records: list[dict[str, Any]], field: str) -> None:
        seen: set[str] = set()
        for record in records:
            rid = str(record.get(field) or "")
            if not rid:
                add("ID_MISSING", "error", field, f"Запис не має {field}.", f"Додайте стабільний {field}.")
            elif rid in seen:
                add("ID_DUPLICATE", "error", rid, f"ID {rid} повторюється.", "Зробіть ID унікальним.")
            seen.add(rid)

    duplicate_ids(sources, "source_id")
    duplicate_ids(evidence_items, "evidence_id")
    duplicate_ids(entities, "entity_id")
    duplicate_ids(events, "event_id")
    duplicate_ids(claims, "claim_id")
    duplicate_ids(interpretations, "interpretation_id")
    duplicate_ids(simulations, "simulation_id")
    duplicate_ids(threads, "thread_id")
    duplicate_ids(scenes, "scene_id")
    duplicate_ids(qa_items, "qa_id")
    duplicate_ids(screen_uses, "use_id")
    duplicate_ids(hypotheses, "hypothesis_id")
    duplicate_ids(hypothesis_nodes, "node_id")
    duplicate_ids(hypothesis_relations, "relation_id")
    duplicate_ids(places, "place_id")
    duplicate_ids(place_routes, "route_id")
    duplicate_ids(artworks, "artwork_id")
    duplicate_ids(world_relations, "relation_id")

    seen_script_scene_ids: set[str] = set()
    seen_block_ids: set[str] = set()
    for scene in script_scenes:
        scene_id = str(scene.get("scene_id") or "")
        if not scene_id:
            add("SCREENPLAY_SCENE_ID_MISSING", "error", "screenplay", "Сценарна сцена не має scene_id.", "Додайте стабільний scene_id.", "screenplay")
        elif scene_id in seen_script_scene_ids:
            add("SCREENPLAY_SCENE_ID_DUPLICATE", "error", scene_id, "scene_id повторюється у screenplay.", "Зробіть scene_id унікальним.", "screenplay")
        seen_script_scene_ids.add(scene_id)
        for block in scene.get("blocks", []):
            block_id = str(block.get("block_id") or "")
            if not block_id:
                add("SCREENPLAY_BLOCK_ID_MISSING", "error", scene_id, "Сценарний блок не має block_id.", "Додайте стабільний block_id.", "screenplay")
            elif block_id in seen_block_ids:
                add("SCREENPLAY_BLOCK_ID_DUPLICATE", "error", block_id, "block_id повторюється у screenplay.", "Зробіть block_id унікальним.", "screenplay")
            seen_block_ids.add(block_id)
    if screenplay_required and not script_scenes:
        add("SCREENPLAY_REQUIRED", "error", config.get("case_id", "case"), "Case acceptance вимагає screenplay, але сценарних сцен немає.", "Заповніть data/screenplay.json із block-level trace.", "screenplay")

    source_by_id = {s.get("source_id"): s for s in sources}
    evidence_by_id = bundle["evidence_by_id"]
    entity_ids = {e.get("entity_id") for e in entities}
    question_ids = {q.get("id") for q in config.get("questions", [])}

    for source in sources:
        sid = source.get("source_id", "source")
        tier = source.get("evidence_tier")
        if tier is not None and tier not in {"E1", "E2", "E3", "E4", "E5"}:
            add("SOURCE_TIER_INVALID", "error", sid, "Невідомий legacy E-клас джерела.", "Вкажіть E1–E5 або приберіть це поле у schema 2.x.", "evidence")
        elif not schema_v2 and tier not in {"E1", "E2", "E3", "E4", "E5"}:
            add("SOURCE_TIER_INVALID", "error", sid, "Невідомий E-клас джерела.", "Вкажіть E1–E5.", "evidence")
        status = source.get("verification_status", "unverified")
        if status not in VERIFICATION_ORDER:
            add("SOURCE_STATUS_INVALID", "error", sid, f"Невідомий статус {status}.", "Використайте статус із контракту.", "evidence")
        elif VERIFICATION_ORDER[status] < VERIFICATION_ORDER["content_verified"]:
            add("SOURCE_CONTENT_UNVERIFIED", "error", sid, "Зміст джерела не перевірено.", "Відкрийте джерело, звірте потрібні місця й підніміть статус.", "evidence")
        if not source.get("identifiers"):
            add("SOURCE_IDENTIFIER_MISSING", "warning", sid, "Немає URL/ISBN/DOI/архівного шифру.", "Додайте перевірюваний ідентифікатор.", "evidence")
        if not source.get("source_available_from"):
            add("SOURCE_AVAILABILITY_MISSING", "warning", sid, "Немає часу доступності джерела.", "Додайте дату публікації/створення для епістемічного replay.", "epistemic")
        if source.get("rights", {}).get("status") in {None, "unknown"}:
            add("SOURCE_RIGHTS_UNKNOWN", "warning", sid, "Права використання не визначені.", "Перевірте права до використання візуального/текстового матеріалу.", "rights")
        if schema_v2:
            appraisal = source.get("quality_appraisal", {})
            if not appraisal.get("source_role") or not appraisal.get("limitations"):
                add("SOURCE_APPRAISAL_INCOMPLETE", "error", sid, "Немає структурованої оцінки ролі й обмежень джерела.", "Заповніть quality_appraisal.source_role і limitations без зведення якості до однієї цифри.", "evidence")
            integrity = source.get("integrity", {})
            if not integrity.get("metadata_status") or not integrity.get("checked_at"):
                add("SOURCE_INTEGRITY_INCOMPLETE", "error", sid, "Немає журналу перевірки існування/версії джерела.", "Додайте integrity.metadata_status, checked_at і hash для локального артефакту, якщо він є.", "evidence")

    known_record_ids = canonical_record_ids(bundle)
    place_ids = {str(item.get("place_id")) for item in places if item.get("place_id")}
    artwork_ids = {str(item.get("artwork_id")) for item in artworks if item.get("artwork_id")}
    world_node_ids = set(str(item) for item in entity_ids if item) | place_ids | artwork_ids

    if world_atlas_required and (not places or not world_relations):
        add(
            "WORLD_ATLAS_REQUIRED", "error", config.get("case_id", "case"),
            "Case acceptance вимагає просторову карту і типізовану мережу, але places або relations порожні.",
            "Заповніть data/places.json і data/relations.json доказово простежуваними записами.", "world_atlas",
        )
    if artworks_required and not artworks:
        add(
            "ARTWORKS_REQUIRED", "error", config.get("case_id", "case"),
            "Case acceptance вимагає каталог творів, але data/artworks.json порожній.",
            "Додайте твори з джерелами, каталоговими URL та статусом екранних прав.", "world_atlas",
        )

    def validate_world_refs(record: dict[str, Any], record_id: str) -> None:
        support_status = str(
            record.get("status") or record.get("verification_status")
            or record.get("presence_status") or "candidate"
        )
        supported_statuses = {
            "verified", "verified_primary", "verified_authoritative",
            "cross_checked", "content_verified", "agent_verified",
        }
        if world_atlas_evidence_required and not record.get("evidence_ids"):
            if support_status in supported_statuses:
                add("WORLD_EVIDENCE_MISSING", "error", record_id, "Перевірений запис світу не має прямого evidence span.", "Додайте evidence_ids із точним локатором і перевіреним фрагментом або понизьте запис до candidate.", "world_atlas")
            else:
                add("WORLD_CANDIDATE_EVIDENCE_MISSING", "warning", record_id, "Кандидатний запис світу не має прямого evidence span.", "Залишайте його видимо кандидатним до появи точного фрагмента; не використовуйте як факт дикторського тексту.", "world_atlas")
        for source_id in record.get("source_ids", []):
            if source_id not in source_by_id:
                add("WORLD_SOURCE_UNKNOWN", "error", record_id, f"Запис світу посилається на невідоме джерело {source_id}.", "Виправте source_ids або додайте джерело.", "world_atlas")
        for evidence_id in record.get("evidence_ids", []):
            if evidence_id not in evidence_by_id:
                add("WORLD_EVIDENCE_UNKNOWN", "error", record_id, f"Запис світу посилається на невідомий evidence_id {evidence_id}.", "Виправте evidence_ids або додайте доказовий фрагмент.", "world_atlas")
        for event_id in record.get("event_ids", []):
            if event_id not in known_record_ids:
                add("WORLD_EVENT_UNKNOWN", "error", record_id, f"Запис світу посилається на невідому подію {event_id}.", "Виправте event_ids або додайте подію.", "world_atlas")

    for place in places:
        place_id = str(place.get("place_id") or "place")
        validate_world_refs(place, place_id)
        if place_id not in entity_ids:
            add("WORLD_EXTENSION_ENTITY_MISSING", "error", place_id, "Місце не має відповідної сутності в entities.json.", "Додайте entity з тим самим ID і entity_type=place.", "world_atlas")
        coordinates = place.get("coordinates") or {}
        lat, lon = coordinates.get("lat"), coordinates.get("lon")
        if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            add("PLACE_COORDINATES_INVALID", "error", place_id, "Місце не має коректних широти й довготи.", "Додайте numeric coordinates.lat/lon і coordinate_basis.", "world_atlas")
        if not coordinates.get("basis"):
            add("PLACE_COORDINATE_BASIS_MISSING", "warning", place_id, "Не зафіксовано походження координат.", "Додайте coordinates.basis; координати не є доказом історичної присутності.", "world_atlas")

    for route in place_routes:
        route_id = str(route.get("route_id") or "route")
        validate_world_refs(route, route_id)
        stops = route.get("place_ids", [])
        if len(stops) < 2:
            add("PLACE_ROUTE_TOO_SHORT", "error", route_id, "Маршрут має менше двох місць.", "Додайте послідовність place_ids або приберіть маршрут.", "world_atlas")
        for place_id in stops:
            if place_id not in place_ids:
                add("PLACE_ROUTE_STOP_UNKNOWN", "error", route_id, f"Маршрут посилається на невідоме місце {place_id}.", "Додайте місце або виправте place_ids.", "world_atlas")
        route_kind = route.get("route_kind", "research_sequence")
        geometry_status = route.get("geometry_status", "research_sequence")
        if route_kind not in {"person_movement", "family_movement", "object_circulation", "research_sequence"}:
            add("PLACE_ROUTE_KIND_INVALID", "error", route_id, f"Невідомий route_kind {route_kind}.", "Використайте person_movement, family_movement, object_circulation або research_sequence.", "world_atlas")
        if geometry_status not in {"direct_evidence", "research_sequence", "route_unknown"}:
            add("PLACE_ROUTE_GEOMETRY_STATUS_INVALID", "error", route_id, f"Невідомий geometry_status {geometry_status}.", "Використайте direct_evidence, research_sequence або route_unknown.", "world_atlas")
        if geometry_status == "direct_evidence" and not route.get("evidence_ids"):
            add("PLACE_ROUTE_DIRECT_EVIDENCE_MISSING", "error", route_id, "Лінію позначено як прямий історичний маршрут без evidence span.", "Додайте точний route evidence або понизьте geometry_status до research_sequence/route_unknown.", "world_atlas")

    for artwork in artworks:
        artwork_id = str(artwork.get("artwork_id") or "artwork")
        validate_world_refs(artwork, artwork_id)
        if artwork_id not in entity_ids:
            add("WORLD_EXTENSION_ENTITY_MISSING", "error", artwork_id, "Твір не має відповідної сутності в entities.json.", "Додайте entity з тим самим ID і entity_type=artwork.", "world_atlas")
        for place_id in artwork.get("depicted_place_ids", []) + artwork.get("creation_place_ids", []):
            if place_id not in place_ids:
                add("ARTWORK_PLACE_UNKNOWN", "error", artwork_id, f"Твір посилається на невідоме місце {place_id}.", "Додайте місце або виправте place refs.", "world_atlas")
        for entity_id in artwork.get("creator_ids", []) + artwork.get("subject_ids", []) + artwork.get("repository_ids", []):
            if entity_id not in entity_ids:
                add("ARTWORK_ENTITY_UNKNOWN", "error", artwork_id, f"Твір посилається на невідому сутність {entity_id}.", "Додайте сутність або виправте entity refs.", "world_atlas")
        if artwork.get("image", {}).get("url") and not artwork.get("image", {}).get("rights_status"):
            add("ARTWORK_IMAGE_RIGHTS_MISSING", "error", artwork_id, "Для цифрового файла твору не зафіксовано asset-level rights_status.", "Приховайте image.url або визначте права конкретного файла окремо від public-domain статусу твору.", "rights")

    allowed_world_relation_types = {
        "acquaintance", "family", "friendship", "co_residence", "training", "collaboration",
        "acquisition", "collection_ownership", "purchase", "financial_support", "executor",
        "conflict", "public_criticism", "institutional_action", "bequest_condition", "donation",
        "transfer", "scholarly_reception", "curatorial_reframing", "attributed_influence",
        "created", "held_by", "depicts_place", "created_at", "exhibited_at", "residence",
    }
    for relation in world_relations:
        relation_id = str(relation.get("relation_id") or "relation")
        validate_world_refs(relation, relation_id)
        if not relation.get("relation_type"):
            add("WORLD_RELATION_TYPE_MISSING", "error", relation_id, "Зв'язок не має relation_type.", "Додайте конкретний тип: family, friendship, purchase, collaboration тощо.", "world_atlas")
        elif relation.get("relation_type") not in allowed_world_relation_types:
            add("WORLD_RELATION_TYPE_INVALID", "error", relation_id, f"Тип {relation.get('relation_type')} не входить до контрольованого словника.", "Оберіть одне точне дієслово з контракту або розширте словник разом із тестом семантики.", "world_atlas")
        for endpoint in (relation.get("from_id"), relation.get("to_id")):
            if endpoint not in world_node_ids:
                add("WORLD_RELATION_ENDPOINT_UNKNOWN", "error", relation_id, f"Зв'язок посилається на невідомий вузол {endpoint}.", "Додайте сутність/місце/твір або виправте endpoint.", "world_atlas")
        if relation.get("status", "candidate") not in {"verified", "cross_checked", "candidate", "disputed", "unverified"}:
            add("WORLD_RELATION_STATUS_INVALID", "error", relation_id, f"Невідомий статус зв'язку {relation.get('status')}.", "Використайте verified, cross_checked, candidate, disputed або unverified.", "world_atlas")
        if relation.get("relation_type") == "attributed_influence" and relation.get("status") in {"verified", "cross_checked"}:
            add("WORLD_INFLUENCE_OVERSTATED", "error", relation_id, "Приписуваний вплив промотовано до перевіреного зв'язку без окремого механізму.", "Залиште attributed_influence кандидатною гіпотезою або додайте mechanistic evidence і контрдоказ.", "world_atlas")
        if relation.get("relation_type") == "purchase" and relation.get("status") in {"verified", "cross_checked"} and not relation.get("transaction_verified"):
            add("WORLD_PURCHASE_MECHANISM_MISSING", "error", relation_id, "Входження твору до колекції названо купівлею без перевіреного механізму транзакції.", "Використайте acquisition/collection_ownership або додайте transaction_verified і прямий документ.", "world_atlas")

    if storyspace_required and not storyspace:
        add(
            "STORYSPACE_REQUIRED", "error", config.get("case_id", "case"),
            "Case acceptance вимагає панораму сценарних можливостей, але data/storyspace.json відсутній або порожній.",
            "Заповніть orientation, story_paths, world_forces, timeline_lanes, scene_ideas, visual_atlas і source_constellations.",
            "storyspace",
        )
    if storyspace_required and not storyspace.get("story_paths"):
        add("STORY_PATHS_REQUIRED", "error", config.get("case_id", "case"), "Немає жодної альтернативної траєкторії фільму.", "Додайте щонайменше дві story_paths з різними драматичними питаннями.", "storyspace")
    storyspace_sections = (
        ("story_paths", "path_id"), ("world_forces", "force_id"),
        ("timeline_lanes", "lane_id"), ("scene_ideas", "scene_idea_id"),
        ("visual_atlas", "visual_id"), ("source_constellations", "constellation_id"),
    )
    for section, id_field in storyspace_sections:
        seen_story_ids: set[str] = set()
        for item in storyspace.get(section, []):
            item_id = str(item.get(id_field) or "")
            if not item_id:
                add("STORYSPACE_ID_MISSING", "error", section, f"Елемент {section} не має {id_field}.", f"Додайте стабільний {id_field}; UI не показуватиме його користувачу.", "storyspace")
            elif item_id in seen_story_ids:
                add("STORYSPACE_ID_DUPLICATE", "error", item_id, f"{id_field} повторюється у {section}.", "Зробіть внутрішній ID унікальним.", "storyspace")
            seen_story_ids.add(item_id)

            for source_id in item.get("source_ids", []):
                if source_id not in source_by_id:
                    add("STORYSPACE_SOURCE_UNKNOWN", "error", item_id or section, f"Сценарна панорама посилається на невідоме джерело {source_id}.", "Виправте source_ids або додайте джерело.", "storyspace")
            for record_id in item.get("record_refs", []) + item.get("event_refs", []) + item.get("claim_refs", []):
                if record_id not in known_record_ids:
                    add("STORYSPACE_RECORD_UNKNOWN", "error", item_id or section, f"Сценарна панорама посилається на невідомий запис {record_id}.", "Виправте record_refs/event_refs/claim_refs.", "storyspace")
            for scene_id in item.get("scene_refs", []):
                if scene_id not in known_record_ids:
                    add("STORYSPACE_SCENE_UNKNOWN", "error", item_id or section, f"Сценарна панорама посилається на невідому сцену {scene_id}.", "Виправте scene_refs.", "storyspace")
            if section == "timeline_lanes":
                for entry in item.get("entries", []):
                    for record_id in entry.get("record_refs", []) + ([entry.get("event_ref")] if entry.get("event_ref") else []):
                        if record_id not in known_record_ids:
                            add("STORYSPACE_RECORD_UNKNOWN", "error", item_id or section, f"Часова гілка посилається на невідомий запис {record_id}.", "Виправте entries[].event_ref/record_refs.", "storyspace")
            if section == "source_constellations":
                for source_id in item.get("source_ids", []):
                    if source_id not in source_by_id:
                        add("STORYSPACE_SOURCE_UNKNOWN", "error", item_id or section, f"Сузір’я посилається на невідоме джерело {source_id}.", "Виправте source_ids.", "storyspace")

    if hypotheses_required and (not hypotheses or not hypothesis_nodes or not hypothesis_relations):
        add(
            "HYPOTHESIS_GRAPH_REQUIRED", "error", config.get("case_id", "case"),
            "Case acceptance вимагає граф гіпотез, але бракує гіпотез, доказових вузлів або ребер.",
            "Заповніть data/hypotheses.json: hypotheses, evidence_nodes і relations.", "hypothesis",
        )
    hypothesis_ids = {str(item.get("hypothesis_id")) for item in hypotheses if item.get("hypothesis_id")}
    hypothesis_node_ids = {str(item.get("node_id")) for item in hypothesis_nodes if item.get("node_id")}
    entity_id_set = {str(item.get("entity_id")) for item in entities if item.get("entity_id")}
    for hypothesis in hypotheses:
        hypothesis_id = str(hypothesis.get("hypothesis_id") or "hypothesis")
        if hypothesis.get("status", "open") not in HYPOTHESIS_STATUSES:
            add("HYPOTHESIS_STATUS_INVALID", "error", hypothesis_id, f"Невідомий статус гіпотези {hypothesis.get('status')}.", "Використайте candidate, open, contested, weakened або refuted.", "hypothesis")
        for source_id in hypothesis.get("source_ids", []):
            if source_id not in source_by_id:
                add("HYPOTHESIS_SOURCE_UNKNOWN", "error", hypothesis_id, f"Гіпотеза посилається на невідоме джерело {source_id}.", "Виправте source_ids або додайте джерело.", "hypothesis")
        for record_id in hypothesis.get("record_refs", []):
            if record_id not in known_record_ids:
                add("HYPOTHESIS_RECORD_UNKNOWN", "error", hypothesis_id, f"Гіпотеза посилається на невідомий запис {record_id}.", "Виправте record_refs.", "hypothesis")
        for entity_id in hypothesis.get("about_refs", []):
            if entity_id not in entity_id_set:
                add("HYPOTHESIS_ENTITY_UNKNOWN", "error", hypothesis_id, f"Гіпотеза посилається на невідому сутність {entity_id}.", "Виправте about_refs або додайте сутність.", "hypothesis")
    for node in hypothesis_nodes:
        node_id = str(node.get("node_id") or "node")
        if node.get("kind", "observation") not in HYPOTHESIS_NODE_KINDS:
            add("HYPOTHESIS_NODE_KIND_INVALID", "error", node_id, f"Невідомий тип вузла {node.get('kind')}.", "Використайте універсальний тип із контракту графа.", "hypothesis")
        for source_id in node.get("source_ids", []):
            if source_id not in source_by_id:
                add("HYPOTHESIS_NODE_SOURCE_UNKNOWN", "error", node_id, f"Вузол посилається на невідоме джерело {source_id}.", "Виправте source_ids.", "hypothesis")
        for record_id in node.get("record_refs", []):
            if record_id not in known_record_ids:
                add("HYPOTHESIS_NODE_RECORD_UNKNOWN", "error", node_id, f"Вузол посилається на невідомий запис {record_id}.", "Виправте record_refs.", "hypothesis")
        for entity_id in node.get("entity_refs", []):
            if entity_id not in entity_id_set:
                add("HYPOTHESIS_NODE_ENTITY_UNKNOWN", "error", node_id, f"Вузол посилається на невідому сутність {entity_id}.", "Виправте entity_refs.", "hypothesis")
    for relation in hypothesis_relations:
        relation_id = str(relation.get("relation_id") or "relation")
        if str(relation.get("hypothesis_id")) not in hypothesis_ids:
            add("HYPOTHESIS_EDGE_TARGET_UNKNOWN", "error", relation_id, f"Ребро посилається на невідому гіпотезу {relation.get('hypothesis_id')}.", "Виправте hypothesis_id.", "hypothesis")
        if str(relation.get("node_id")) not in hypothesis_node_ids:
            add("HYPOTHESIS_EDGE_NODE_UNKNOWN", "error", relation_id, f"Ребро посилається на невідомий вузол {relation.get('node_id')}.", "Виправте node_id.", "hypothesis")
        if relation.get("relation") not in HYPOTHESIS_RELATIONS:
            add("HYPOTHESIS_EDGE_TYPE_INVALID", "error", relation_id, f"Невідомий напрям доказу {relation.get('relation')}.", "Використайте supports, refutes, context або uncertain.", "hypothesis")
        for source_id in relation.get("source_ids", []):
            if source_id not in source_by_id:
                add("HYPOTHESIS_EDGE_SOURCE_UNKNOWN", "error", relation_id, f"Ребро посилається на невідоме джерело {source_id}.", "Виправте source_ids.", "hypothesis")

    for item in evidence_items:
        evidence_id = item.get("evidence_id", "evidence")
        if item.get("source_id") not in source_by_id:
            add("EVIDENCE_SOURCE_UNKNOWN", "error", evidence_id, f"Evidence span посилається на невідоме джерело {item.get('source_id')}.", "Виправте source_id або додайте джерело.", "evidence")
        if not locator_text(item.get("locator")):
            add("EVIDENCE_LOCATOR_MISSING", "error", evidence_id, "Evidence span не має точного локатора.", "Додайте сторінку, таймкод, рядки, архівний шифр або offsets.", "evidence")
        if not str(item.get("quote", "")).strip():
            add("EVIDENCE_QUOTE_MISSING", "error", evidence_id, "Evidence span не має зафіксованого фрагмента.", "Додайте коротку дослівну цитату або точний опис невербального фрагмента.", "evidence")
        verification = item.get("verification", {})
        if VERIFICATION_ORDER.get(verification.get("quote_status", "unverified"), 0) < VERIFICATION_ORDER["agent_verified"]:
            add("EVIDENCE_QUOTE_UNVERIFIED", "error", evidence_id, "Фрагмент не звірений із зафіксованою версією джерела.", "Звірте фрагмент і зафіксуйте artifact hash/версію.", "evidence")
        artifact_ref = item.get("artifact_ref", {})
        if schema_v2 and not artifact_ref:
            add("EVIDENCE_ARTIFACT_UNPINNED", "error", evidence_id, "Evidence span не прив'язаний до зафіксованої версії артефакту.", "Додайте artifact_ref із URL snapshot або локальним hash.", "evidence")
        elif schema_v2:
            snapshot_path_value = artifact_ref.get("text_snapshot_path") or artifact_ref.get("path")
            expected_hash = artifact_ref.get("sha256")
            if not snapshot_path_value or not expected_hash:
                add("EVIDENCE_ARTIFACT_METADATA_MISSING", "error", evidence_id, "Artifact ref не має локального snapshot path або SHA-256.", "Збережіть дозволений review snapshot і додайте text_snapshot_path/path та sha256.", "evidence")
            else:
                try:
                    snapshot_path = resolve_case_path(bundle["case_dir"], snapshot_path_value)
                except ValueError:
                    add("EVIDENCE_ARTIFACT_PATH_ESCAPE", "error", evidence_id, "Artifact ref виходить за межі каталогу кейсу.", "Скопіюйте дозволений snapshot у case/artifacts і використайте відносний шлях.", "evidence")
                    snapshot_path = None
                if snapshot_path is None:
                    pass
                elif not snapshot_path.is_file():
                    add("EVIDENCE_ARTIFACT_MISSING", "error", evidence_id, f"Snapshot не знайдено: {snapshot_path}.", "Відновіть зафіксований артефакт або оновіть artifact_ref.", "evidence")
                else:
                    actual_hash = file_sha256(snapshot_path)
                    if actual_hash != expected_hash:
                        add("EVIDENCE_ARTIFACT_HASH_MISMATCH", "error", evidence_id, "Snapshot hash не збігається з підписаною версією.", f"Очікується {expected_hash}; фактично {actual_hash}.", "evidence")
                    if snapshot_path.suffix.lower() in {".txt", ".md", ".json", ".csv", ".html", ".htm"}:
                        snapshot_text = snapshot_path.read_text(encoding="utf-8", errors="replace")
                        if normalized_text(item.get("quote", "")) not in normalized_text(snapshot_text):
                            add("EVIDENCE_QUOTE_NOT_FOUND", "error", evidence_id, "Цитату не знайдено у зафіксованому текстовому snapshot.", "Виправте quote/locator або перезніміть правильну версію джерела.", "evidence")
                    elif not artifact_ref.get("text_extraction_verified"):
                        add("EVIDENCE_BINARY_REVIEW_UNRECORDED", "error", evidence_id, "Бінарний артефакт не має запису про перевірену текстову екстракцію.", "Додайте text_snapshot_path або text_extraction_verified з review metadata.", "evidence")
        for link in item.get("links", []):
            target = link.get("record_id")
            if target not in known_record_ids:
                add("EVIDENCE_RECORD_UNKNOWN", "error", evidence_id, f"Evidence link посилається на невідомий запис {target}.", "Виправте record_id.", "evidence")
            alignment = link.get("alignment", "pending")
            if alignment not in ALIGNMENT_STATUSES:
                add("EVIDENCE_ALIGNMENT_INVALID", "error", evidence_id, f"Невідомий alignment {alignment}.", "Використайте direct, qualified, context, contradicts, unsupported або pending.", "evidence")
            elif schema_v2 and alignment in {"pending", "unsupported"}:
                add("EVIDENCE_ALIGNMENT_PENDING", "error", evidence_id, f"Зв'язок із {target} не пройшов semantic alignment.", "Перевірте, чи фрагмент справді підтримує точне формулювання запису.", "claim")
            if schema_v2 and VERIFICATION_ORDER.get(link.get("review_status", "unverified"), 0) < VERIFICATION_ORDER["agent_verified"]:
                add("EVIDENCE_SEMANTIC_REVIEW_PENDING", "error", evidence_id, f"Semantic review для {target} не завершено.", "Додайте agent_verified після перевірки entailment; людський review лишається окремим gate.", "claim")

    deaths: dict[str, tuple[int, int, int, str]] = {}
    validation_custody: dict[str, Any] = {}
    sorted_events = sorted(events, key=lambda e: (time_key(e.get("valid_time", {}).get("start")), str(e.get("event_id"))))
    coverage = {qid: 0 for qid in question_ids}

    for event in sorted_events:
        eid = event.get("event_id", "event")
        start = event.get("valid_time", {}).get("start")
        if not valid_time(start):
            add("EVENT_TIME_INVALID", "error", eid, f"Некоректний valid_time.start: {start!r}.", "Використайте YYYY, YYYY-MM або YYYY-MM-DD.")
        if not event.get("recorded_at"):
            add("RECORDED_AT_MISSING", "error", eid, "Немає власного recorded_at.", "Додайте дату внесення саме цього запису.", "bitemporal")
        record_type = event.get("record_type", "fact")
        if record_type not in {"fact", "interpretation", "simulation"}:
            add("RECORD_TYPE_INVALID", "error", eid, f"Невідомий record_type {record_type}.", "Виберіть fact, interpretation або simulation.")
        if record_type == "simulation" and (not event.get("branch_id") or not event.get("diverges_from_event_id")):
            add("SIMULATION_BRANCH_MISSING", "error", eid, "Симуляція не має гілки/точки розходження.", "Додайте branch_id і diverges_from_event_id.", "simulation")

        refs = evidence_refs_for(event, bundle)
        event_supported = record_type == "fact" and bool(refs)
        if record_type == "fact" and not refs:
            add("EVIDENCE_MISSING", "error", eid, "Фактична подія не має evidence_refs.", "Додайте точний доказ.", "evidence")
        for ref in refs:
            sid = ref.get("source_id")
            if ref.get("evidence_id") and ref.get("evidence_id") not in evidence_by_id:
                add("EVIDENCE_ID_UNKNOWN", "error", eid, f"Посилання на невідомий evidence_id {ref.get('evidence_id')}.", "Додайте span до evidence.json або виправте ID.", "evidence")
                event_supported = False
            if sid not in source_by_id:
                add("SOURCE_REF_UNKNOWN", "error", eid, f"Посилання на невідоме джерело {sid}.", "Додайте джерело до реєстру або виправте ID.", "evidence")
                event_supported = False
            if not str(ref.get("locator", "")).strip():
                add("EVIDENCE_LOCATOR_MISSING", "error", eid, f"Для {sid} немає локатора.", "Додайте сторінку, таймкод, архівний шифр або URL-фрагмент.", "evidence")
                event_supported = False
            if not str(ref.get("quote", "")).strip():
                add("EVIDENCE_QUOTE_MISSING", "error", eid, f"Для {sid} немає точної цитати.", "Додайте короткий фрагмент після звірки.", "evidence")
                event_supported = False
            if ref.get("support") not in {"supports", "contradicts", "context"}:
                add("EVIDENCE_POLARITY_INVALID", "error", eid, f"Невідомий тип підтримки для {sid}.", "Вкажіть supports, contradicts або context.", "evidence")
                event_supported = False
            if VERIFICATION_ORDER.get(ref.get("verification", "unverified"), 0) < VERIFICATION_ORDER["agent_verified"]:
                add("EVIDENCE_CONTENT_REVIEW_PENDING", "error", eid, f"Фрагмент {sid} не звірений із вмістом джерела.", "Після agent/manual звірки встановіть agent_verified; людський sign-off лишається окремим case gate.", "evidence")
                event_supported = False

        participants = []
        for field in ("actor_ids", "subject_ids", "object_ids", "place_ids"):
            participants.extend(event.get(field, []))
        for participant in participants:
            if participant not in entity_ids:
                add("ENTITY_REF_UNKNOWN", "error", eid, f"Невідома сутність {participant}.", "Додайте сутність до entities.json.")

        for actor in event.get("actor_ids", []):
            if actor in deaths and time_key(start) > deaths[actor]:
                add("DEAD_ACTOR", "error", eid, f"{actor} є актором після смерті.", "Перенесіть його в subject_ids або виправте час/актора.")
        if event.get("event_type") == "died":
            for subject in event.get("subject_ids", []):
                deaths[subject] = time_key(start)

        for effect in event.get("effects", []):
            op = effect.get("op")
            if op not in {"set", "add", "remove", "transfer", "know", "relate"}:
                add("EFFECT_OP_INVALID", "error", eid, f"Невідома операція {op}.", "Використайте set/add/remove/transfer/know/relate.")
            if op in {"set", "add", "remove"} and effect.get("entity_id") not in entity_ids:
                add("EFFECT_ENTITY_UNKNOWN", "error", eid, f"Effect посилається на невідому сутність {effect.get('entity_id')}.", "Додайте сутність або виправте entity_id.")
            if op in {"set", "add", "remove"} and not str(effect.get("path", "")).startswith("/"):
                add("EFFECT_PATH_INVALID", "error", eid, "Effect path має бути абсолютним JSON-подібним шляхом.", "Використайте path на кшталт /attributes/status.")
            if op == "transfer":
                note = str(effect.get("note", "")).lower()
                if any(word in note for word in ("част", "partial", "скорочен")) and not effect.get("portion_id"):
                    add("PARTIAL_CUSTODY_UNMODELED", "error", eid, "Часткова передача записана як передача всього об'єкта.", "Вкажіть portion_id або розкладіть колекцію на одиниці.")
                for field in ("asset_id", "to"):
                    if effect.get(field) not in entity_ids:
                        add("TRANSFER_ENTITY_UNKNOWN", "error", eid, f"Transfer {field} посилається на невідому сутність {effect.get(field)}.", "Додайте сутність або виправте transfer.")
                if effect.get("from") is not None and effect.get("from") not in entity_ids:
                    add("TRANSFER_ENTITY_UNKNOWN", "error", eid, f"Transfer from посилається на невідому сутність {effect.get('from')}.", "Додайте сутність або виправте transfer.")
                key = f"{effect.get('asset_id')}#{effect.get('portion_id') or 'whole'}"
                current_holder = validation_custody.get(key)
                if schema_v2 and effect.get("from") is not None and current_holder != effect.get("from"):
                    add("TRANSFER_FROM_MISMATCH", "error", eid, f"Очікуваний holder {effect.get('from')}, але стан показує {current_holder}.", "Додайте попередню custody-подію або виправте from.")
                validation_custody[key] = effect.get("to")
            if op == "know":
                if effect.get("knower_id") not in entity_ids:
                    add("KNOWLEDGE_ENTITY_UNKNOWN", "error", eid, f"Невідомий носій знання {effect.get('knower_id')}.", "Додайте сутність або виправте knower_id.", "epistemic")
                if effect.get("fact_id") not in {e.get("event_id") for e in events} and effect.get("fact_id") not in {c.get("claim_id") for c in claims}:
                    add("KNOWLEDGE_FACT_UNKNOWN", "error", eid, f"Невідомий предмет знання {effect.get('fact_id')}.", "Посилайтеся на event_id або claim_id.", "epistemic")
                if effect.get("status") not in {"knows", "believes", "suspects", "disputes", "does_not_know"}:
                    add("KNOWLEDGE_STATUS_INVALID", "error", eid, "Невідомий епістемічний статус.", "Використайте knows, believes, suspects, disputes або does_not_know.", "epistemic")
            if op == "relate":
                if not effect.get("relation_id") or effect.get("from_id") not in entity_ids or effect.get("to_id") not in entity_ids or not effect.get("relation_type"):
                    add("RELATION_EFFECT_INVALID", "error", eid, "Typed relation не має relation_id/from_id/to_id/relation_type.", "Заповніть усі поля relation effect.")

        if question_ids:
            if not event.get("question_ids"):
                add("QUESTION_LINK_MISSING", "warning", eid, "Подія не прив'язана до дослідницького питання.", "Додайте question_ids.", "coverage")
            for qid in event.get("question_ids", []):
                if qid not in question_ids:
                    add("QUESTION_REF_UNKNOWN", "error", eid, f"Невідоме питання {qid}.", "Виправте question_ids.", "coverage")
                elif event_supported:
                    coverage[qid] += 1

    for claim in claims:
        cid = claim.get("claim_id", "claim")
        if len(claim.get("versions", [])) < 2 and claim.get("status") == "disputed":
            add("CLAIM_POLYPHONY_MISSING", "error", cid, "Спірне твердження має менше двох версій.", "Додайте конкурентну версію.", "claim")
        if schema_v2 and claim.get("status") == "disputed" and not claim.get("resolution_rule"):
            add("CLAIM_RESOLUTION_RULE_MISSING", "error", cid, "Спірне твердження не має правила зміни статусу.", "Додайте resolution_rule і falsifier для кожної версії.", "claim")
        claim_supported = bool(claim.get("versions"))
        for version in claim.get("versions", []):
            refs = evidence_refs_for(version, bundle)
            if not refs:
                add("CLAIM_EVIDENCE_MISSING", "error", version.get("version_id", cid), "Версія claim не має доказів.", "Додайте evidence_refs.", "claim")
                claim_supported = False
            if schema_v2 and not version.get("falsifier"):
                add("CLAIM_FALSIFIER_MISSING", "error", version.get("version_id", cid), "Версія не описує доказ, який міг би її спростувати.", "Додайте falsifier як перевірювану умову.", "claim")
            independence_groups: set[str] = set()
            for ref in refs:
                if not ref.get("quote") or not ref.get("locator"):
                    add("CLAIM_CITATION_INCOMPLETE", "error", version.get("version_id", cid), "Claim має посилання без цитати/локатора.", "Звірте конкретний фрагмент.", "claim")
                    claim_supported = False
                if ref.get("source_id") not in source_by_id:
                    add("CLAIM_SOURCE_UNKNOWN", "error", version.get("version_id", cid), f"Claim посилається на невідоме джерело {ref.get('source_id')}.", "Додайте джерело або виправте source_id.", "claim")
                    claim_supported = False
                else:
                    independence_groups.add(str(source_by_id[ref.get("source_id")].get("independence_group") or ref.get("source_id")))
                if VERIFICATION_ORDER.get(ref.get("verification", "unverified"), 0) < VERIFICATION_ORDER["agent_verified"]:
                    add("CLAIM_CONTENT_REVIEW_PENDING", "error", version.get("version_id", cid), "Claim не звірений із вмістом джерела.", "Встановіть agent_verified лише після змістової звірки.", "claim")
                    claim_supported = False
                if schema_v2 and ref.get("alignment", "pending") in {"pending", "unsupported"}:
                    add("CLAIM_ALIGNMENT_PENDING", "error", version.get("version_id", cid), "Evidence не пройшов перевірку відповідності точному формулюванню версії.", "Завершіть semantic alignment у evidence.json.", "claim")
                    claim_supported = False
            minimum_groups = int(config.get("script_acceptance", {}).get("min_independent_groups_per_key_claim", 1))
            if schema_v2 and version.get("key_claim", True) and len(independence_groups) < minimum_groups:
                add("CLAIM_INDEPENDENCE_INSUFFICIENT", "error", version.get("version_id", cid), f"Версія має {len(independence_groups)} незалежних груп джерел; потрібно {minimum_groups}.", "Додайте незалежне підтвердження або зменште твердження й поясніть виняток.", "claim")
                claim_supported = False
        for qid in claim.get("question_ids", []):
            if qid not in question_ids:
                add("QUESTION_REF_UNKNOWN", "error", cid, f"Claim посилається на невідоме питання {qid}.", "Виправте question_ids.", "coverage")
            elif claim_supported:
                coverage[qid] += 1

    for interpretation in interpretations:
        iid = interpretation.get("interpretation_id", "interpretation")
        if not interpretation.get("thesis"):
            add("INTERPRETATION_THESIS_MISSING", "error", iid, "Інтерпретація не має сформульованої тези.", "Додайте thesis і не записуйте її як факт.", "claim")
        unknown_events = [eid for eid in interpretation.get("based_on_event_ids", []) if eid not in {e.get("event_id") for e in events}]
        if unknown_events:
            add("INTERPRETATION_EVENT_UNKNOWN", "error", iid, f"Інтерпретація посилається на невідомі події: {', '.join(unknown_events)}.", "Виправте based_on_event_ids.", "claim")
        unknown_claims = [cid for cid in interpretation.get("based_on_claim_ids", []) if cid not in {c.get("claim_id") for c in claims}]
        if unknown_claims:
            add("INTERPRETATION_CLAIM_UNKNOWN", "error", iid, f"Інтерпретація посилається на невідомі claims: {', '.join(unknown_claims)}.", "Виправте based_on_claim_ids.", "claim")
        if schema_v2 and not interpretation.get("limitations"):
            add("INTERPRETATION_LIMITS_MISSING", "error", iid, "Інтерпретація не називає власних меж.", "Додайте limitations і counterevidence.", "claim")
        if schema_v2 and not (interpretation.get("based_on_event_ids") or interpretation.get("based_on_claim_ids")):
            add("INTERPRETATION_BASIS_MISSING", "error", iid, "Інтерпретація не має явної доказової основи.", "Прив'яжіть її до event/claim IDs.", "claim")

    for simulation in simulations:
        sid = simulation.get("simulation_id", "simulation")
        if not simulation.get("branch_id") or not simulation.get("diverges_from_event_id"):
            add("SIMULATION_BRANCH_MISSING", "error", sid, "Симуляція не має гілки або точки розходження.", "Додайте branch_id і diverges_from_event_id.", "simulation")
        elif simulation.get("diverges_from_event_id") not in {e.get("event_id") for e in events}:
            add("SIMULATION_DIVERGENCE_UNKNOWN", "error", sid, "Точка розходження не є відомою подією.", "Виправте diverges_from_event_id.", "simulation")
        if simulation.get("status") not in {"draft_noncanonical", "reviewed_noncanonical"}:
            add("SIMULATION_CANON_STATUS_INVALID", "error", sid, "Симуляція не має явного noncanonical статусу.", "Встановіть draft_noncanonical або reviewed_noncanonical.", "simulation")
        for phase in simulation.get("outputs", []):
            pid = phase.get("phase_id", sid)
            if not all(phase.get(field) for field in ("time", "world_state", "decision")):
                add("SIMULATION_PHASE_INCOMPLETE", "error", pid, "Фаза симуляції не має часу, стану світу або decision gate.", "Заповніть time, world_state і decision.", "simulation")
            for evidence_source in phase.get("evidence_basis", []):
                if evidence_source not in source_by_id:
                    add("SIMULATION_SOURCE_UNKNOWN", "error", pid, f"Невідоме джерело сценарної фази: {evidence_source}.", "Додайте джерело або виправте evidence_basis.", "simulation")
        if schema_v2:
            for parameter in simulation.get("parameters", []):
                parameter_id = parameter.get("parameter_id", sid)
                if not parameter.get("unit") or parameter.get("range") is None or not parameter.get("validity_domain"):
                    add("SIMULATION_PARAMETER_INCOMPLETE", "error", parameter_id, "Параметр симуляції не має одиниці, діапазону або області валідності.", "Додайте unit, range, validity_domain і provenance.", "simulation")
                for evidence_id in parameter.get("evidence_ids", []):
                    if evidence_id not in evidence_by_id:
                        add("SIMULATION_EVIDENCE_UNKNOWN", "error", parameter_id, f"Невідомий evidence_id {evidence_id}.", "Додайте evidence span або виправте ID.", "simulation")

    thread_ids = {thread.get("thread_id") for thread in threads}
    scene_ids = {scene.get("scene_id") for scene in scenes}
    screen_use_by_id = {use.get("use_id"): use for use in screen_uses}
    for thread in threads:
        thread_id = thread.get("thread_id", "thread")
        if thread.get("status") not in {"open", "resolved", "abandoned", "disputed"}:
            add("THREAD_STATUS_INVALID", "error", thread_id, "Невідомий статус документальної нитки.", "Використайте open, resolved, abandoned або disputed.", "narrative")
        for record_id in [thread.get("opened_by"), thread.get("resolved_by")]:
            if record_id and record_id not in known_record_ids:
                add("THREAD_RECORD_UNKNOWN", "error", thread_id, f"Нитка посилається на невідомий запис {record_id}.", "Виправте opened_by/resolved_by.", "narrative")

    seen_orders: set[int] = set()
    for scene in scenes:
        scene_id = scene.get("scene_id", "scene")
        order = scene.get("screen_order")
        if not isinstance(order, int) or order < 1:
            add("SCENE_ORDER_INVALID", "error", scene_id, "Сцена не має додатного цілого screen_order.", "Вкажіть порядок розкриття матеріалу на екрані.", "narrative")
        elif order in seen_orders:
            add("SCENE_ORDER_DUPLICATE", "error", scene_id, f"screen_order {order} повторюється.", "Зробіть порядок сцен однозначним.", "narrative")
        else:
            seen_orders.add(order)
        mode = scene.get("mode")
        if mode not in {"documentary", "archive", "interview", "reconstruction", "simulation"}:
            add("SCENE_MODE_INVALID", "error", scene_id, "Невідомий режим сцени.", "Вкажіть documentary, archive, interview, reconstruction або simulation.", "narrative")
        if mode in {"reconstruction", "simulation"} and not scene.get("on_screen_label"):
            add("SCENE_DISCLOSURE_MISSING", "error", scene_id, "Реконструкція/симуляція не має видимого маркера для глядача.", "Додайте on_screen_label.", "ethics")
        record_refs = scene.get("record_refs", [])
        if not record_refs:
            add("SCENE_TRACE_MISSING", "error", scene_id, "Сцена не має trace до фактів, claims або інтерпретацій.", "Додайте record_refs і evidence_ids.", "narrative")
        for record_id in record_refs:
            if record_id not in known_record_ids:
                add("SCENE_RECORD_UNKNOWN", "error", scene_id, f"Сцена посилається на невідомий запис {record_id}.", "Виправте record_refs.", "narrative")
        for evidence_id in scene.get("evidence_ids", []):
            if evidence_id not in evidence_by_id:
                add("SCENE_EVIDENCE_UNKNOWN", "error", scene_id, f"Сцена посилається на невідомий evidence_id {evidence_id}.", "Додайте evidence span або виправте ID.", "narrative")
        for thread_id in scene.get("thread_ids", []):
            if thread_id not in thread_ids:
                add("SCENE_THREAD_UNKNOWN", "error", scene_id, f"Сцена посилається на невідому нитку {thread_id}.", "Виправте thread_ids.", "narrative")
        for use_id in scene.get("screen_use_ids", []):
            if use_id not in screen_use_by_id:
                add("SCENE_SCREEN_USE_UNKNOWN", "error", scene_id, f"Сцена посилається на невідомий screen use {use_id}.", "Додайте use до rights.json або виправте ID.", "rights")

    event_ids = {event.get("event_id") for event in events}
    claim_ids = {claim.get("claim_id") for claim in claims}
    interpretation_ids = {item.get("interpretation_id") for item in interpretations}
    simulation_ids = {item.get("simulation_id") for item in simulations}
    allowed_block_types = {
        "scene_heading", "visual", "voiceover", "sync", "interview", "onscreen",
        "sound", "transition", "production_note",
    }
    allowed_certainties = {"fact", "claim", "interpretation", "simulation", "production_note", "unknown"}
    for scene in script_scenes:
        scene_id = str(scene.get("scene_id") or "screenplay")
        if not isinstance(scene.get("screen_order"), int) or scene.get("screen_order", 0) < 1:
            add("SCREENPLAY_ORDER_INVALID", "error", scene_id, "Сценарна сцена не має додатного screen_order.", "Додайте послідовний screen_order.", "screenplay")
        if scene.get("mode") in {"reconstruction", "simulation"} and not scene.get("on_screen_label"):
            add("SCREENPLAY_DISCLOSURE_MISSING", "error", scene_id, "Реконструкція/симуляція не має видимого титру.", "Додайте on_screen_label, який не покладається лише на колір.", "ethics")
        if not scene.get("blocks"):
            add("SCREENPLAY_SCENE_EMPTY", "error", scene_id, "Сценарна сцена не має блоків.", "Додайте heading/visual/voiceover/sync/onscreen блоки.", "screenplay")
        for block in scene.get("blocks", []):
            block_id = str(block.get("block_id") or scene_id)
            if block.get("type") not in allowed_block_types:
                add("SCREENPLAY_BLOCK_TYPE_INVALID", "error", block_id, "Невідомий тип сценарного блока.", "Використайте тип із screenplay contract.", "screenplay")
            certainty = block.get("certainty")
            if certainty not in allowed_certainties:
                add("SCREENPLAY_CERTAINTY_INVALID", "error", block_id, "Блок не має валідного certainty.", "Вкажіть fact, claim, interpretation, simulation, production_note або unknown.", "screenplay")
            if not str(block.get("text", "")).strip():
                add("SCREENPLAY_TEXT_MISSING", "error", block_id, "Сценарний блок порожній.", "Додайте текст або вилучіть блок.", "screenplay")
            record_refs = list(dict.fromkeys(scene.get("record_refs", []) + block.get("record_refs", [])))
            claim_refs = list(dict.fromkeys(scene.get("claim_refs", []) + block.get("claim_refs", [])))
            interpretation_refs = list(dict.fromkeys(scene.get("interpretation_refs", []) + block.get("interpretation_refs", [])))
            simulation_refs = list(dict.fromkeys(scene.get("simulation_refs", []) + block.get("simulation_refs", [])))
            if certainty == "fact" and not record_refs:
                add("SCREENPLAY_FACT_TRACE_MISSING", "error", block_id, "Фактичний блок не має event trace.", "Додайте record_refs до перевірених подій.", "screenplay")
            if certainty == "claim" and not claim_refs:
                add("SCREENPLAY_CLAIM_TRACE_MISSING", "error", block_id, "Claim-блок не має claim trace.", "Додайте claim_refs.", "screenplay")
            if certainty == "interpretation" and not interpretation_refs:
                add("SCREENPLAY_INTERPRETATION_TRACE_MISSING", "error", block_id, "Інтерпретація не має interpretation trace.", "Додайте interpretation_refs.", "screenplay")
            if certainty == "simulation" and not simulation_refs:
                add("SCREENPLAY_SIMULATION_TRACE_MISSING", "error", block_id, "Умовна модель не має simulation trace.", "Додайте simulation_refs.", "screenplay")
            for record_id in record_refs:
                if record_id not in event_ids:
                    add("SCREENPLAY_EVENT_UNKNOWN", "error", block_id, f"Невідома подія {record_id}.", "Виправте record_refs.", "screenplay")
            for claim_id in claim_refs:
                if claim_id not in claim_ids:
                    add("SCREENPLAY_CLAIM_UNKNOWN", "error", block_id, f"Невідомий claim {claim_id}.", "Виправте claim_refs.", "screenplay")
            for interpretation_id in interpretation_refs:
                if interpretation_id not in interpretation_ids:
                    add("SCREENPLAY_INTERPRETATION_UNKNOWN", "error", block_id, f"Невідома інтерпретація {interpretation_id}.", "Виправте interpretation_refs.", "screenplay")
            for simulation_id in simulation_refs:
                if simulation_id not in simulation_ids:
                    add("SCREENPLAY_SIMULATION_UNKNOWN", "error", block_id, f"Невідома симуляція {simulation_id}.", "Виправте simulation_refs.", "screenplay")
            for evidence_id in list(dict.fromkeys(scene.get("evidence_ids", []) + block.get("evidence_ids", []))):
                if evidence_id not in evidence_by_id:
                    add("SCREENPLAY_EVIDENCE_UNKNOWN", "error", block_id, f"Невідомий evidence_id {evidence_id}.", "Додайте evidence span або приберіть посилання; event trace може використовувати inline evidence.", "screenplay")
            for source_id in list(dict.fromkeys(scene.get("source_ids", []) + block.get("source_ids", []))):
                if source_id not in source_by_id:
                    add("SCREENPLAY_SOURCE_UNKNOWN", "error", block_id, f"Невідомий source_id {source_id}.", "Виправте source_ids або додайте джерело до реєстру.", "screenplay")
            for use_id in list(dict.fromkeys(scene.get("screen_use_ids", []) + block.get("screen_use_ids", []))):
                if use_id not in screen_use_by_id:
                    add("SCREENPLAY_SCREEN_USE_UNKNOWN", "error", block_id, f"Невідомий screen use {use_id}.", "Додайте запис до rights.json або виправте ID.", "rights")
        if any(block.get("certainty") == "simulation" for block in scene.get("blocks", [])) and not scene.get("on_screen_label"):
            add("SCREENPLAY_SIMULATION_LABEL_MISSING", "error", scene_id, "Сцена з умовною моделлю не має постійного видимого титру.", "Додайте on_screen_label на рівні сцени.", "ethics")

    for use in screen_uses:
        use_id = use.get("use_id", "use")
        if use.get("source_id") and use.get("source_id") not in source_by_id:
            add("RIGHTS_SOURCE_UNKNOWN", "error", use_id, f"Screen use посилається на невідоме джерело {use.get('source_id')}.", "Виправте source_id.", "rights")
        if use.get("evidence_id") and use.get("evidence_id") not in evidence_by_id:
            add("RIGHTS_EVIDENCE_UNKNOWN", "error", use_id, f"Screen use посилається на невідомий evidence_id {use.get('evidence_id')}.", "Виправте evidence_id.", "rights")
        status = use.get("status", "review_required")
        if status not in SCREEN_USE_STATUSES:
            add("RIGHTS_STATUS_INVALID", "error", use_id, f"Невідомий rights status {status}.", "Використайте cleared, not_applicable, review_required або blocked.", "rights")
        elif status not in {"cleared", "not_applicable"}:
            add("RIGHTS_NOT_CLEARED", "error", use_id, "Заплановане екранне використання не очищене юридично.", "Отримайте дозвіл/ліцензію або зафіксуйте перевірений виняток і proof.", "rights")
        if schema_v2 and status == "cleared" and (not use.get("legal_basis") or not use.get("territories") or not use.get("proof")):
            add("RIGHTS_CLEARANCE_INCOMPLETE", "error", use_id, "Статус cleared не має legal basis, територій або підтвердження.", "Заповніть legal_basis, territories і proof.", "rights")

    for item in qa_items:
        qa_id = item.get("qa_id", "qa")
        required_records = item.get("required_record_ids", [])
        required_evidence = item.get("required_evidence_ids", [])
        if len(set(required_records)) < int(item.get("min_hops", 1)):
            add("QA_HOPS_INSUFFICIENT", "error", qa_id, "QA item не має заявленої кількості незалежних кроків.", "Додайте потрібні record IDs або зменште min_hops із поясненням.", "qa")
        for record_id in required_records:
            if record_id not in known_record_ids:
                add("QA_RECORD_UNKNOWN", "error", qa_id, f"QA item посилається на невідомий запис {record_id}.", "Виправте required_record_ids.", "qa")
        for evidence_id in required_evidence:
            if evidence_id not in evidence_by_id:
                add("QA_EVIDENCE_UNKNOWN", "error", qa_id, f"QA item посилається на невідомий evidence_id {evidence_id}.", "Виправте required_evidence_ids.", "qa")
        adjudication = item.get("adjudication", {})
        status = adjudication.get("status", "pending")
        if status not in QA_STATUSES:
            add("QA_STATUS_INVALID", "error", qa_id, f"Невідомий QA status {status}.", "Використайте pending, agent_pass, human_pass або failed.", "qa")
        required_status = "human_pass" if config.get("script_acceptance", {}).get("qa_human_required", schema_v2) else "agent_pass"
        if (required_status == "human_pass" and status != "human_pass") or (required_status == "agent_pass" and status not in {"agent_pass", "human_pass"}):
            add("QA_ADJUDICATION_PENDING", "error", qa_id, f"QA item не досяг статусу {required_status}.", "Проведіть незалежну перевірку відповіді та evidence trace.", "qa")
        if status == "human_pass" and (not adjudication.get("reviewer") or not adjudication.get("reviewed_at")):
            add("QA_REVIEW_METADATA_MISSING", "error", qa_id, "Human-pass не має reviewer/reviewed_at.", "Додайте метадані незалежного adjudication.", "qa")

    minimum_qa = int(config.get("script_acceptance", {}).get("min_qa_items", 0))
    if schema_v2 and len(qa_items) < minimum_qa:
        add("QA_SET_TOO_SMALL", "error", config.get("case_id", "case"), f"Є {len(qa_items)} QA items; потрібно щонайменше {minimum_qa}.", "Додайте single-hop і multi-hop питання з gold evidence.", "qa")

    for qid, count in coverage.items():
        if count == 0:
            add("QUESTION_UNCOVERED", "error", qid, "Питання не має жодної прив'язаної події.", "Додайте події/claims, що відповідають на питання.", "coverage")

    review_passes: dict[str, bool] = {}
    if schema_v2:
        required_reviews = config.get("script_acceptance", {}).get("required_reviews", ["source", "domain", "editorial", "legal_ethics"])
        reviews = config.get("reviews", {})
        for review_name in required_reviews:
            review = reviews.get(review_name, {})
            status = review.get("status", "pending")
            review_passes[review_name] = status in {"approved", "not_required"}
            if status not in REVIEW_STATUSES:
                add("REVIEW_STATUS_INVALID", "error", review_name, f"Невідомий review status {status}.", "Використайте pending, approved, rejected або not_required.", "approval")
            elif status not in {"approved", "not_required"}:
                add("REVIEW_PENDING", "error", review_name, f"Обов'язковий {review_name} review не затверджено.", "Проведіть людський review і зафіксуйте scope та рішення.", "approval")
            elif status == "approved":
                if not review.get("reviewer") or not review.get("reviewed_at") or not review.get("scope"):
                    add("REVIEW_METADATA_MISSING", "error", review_name, "Approved review не має reviewer, reviewed_at або scope.", "Додайте повні метадані sign-off.", "approval")
                if review.get("reviewed_target_hash") != review_target_hash:
                    add("REVIEW_HASH_STALE", "error", review_name, "Review підписує іншу версію канонічних входів.", f"Повторіть review для target hash {review_target_hash}.", "approval")
    else:
        approved = config.get("human_review", {}).get("status") == "approved"
        review_passes["editorial"] = approved
        if not approved:
            add("CASE_HUMAN_REVIEW_PENDING", "error", config.get("case_id", "case"), "Фінальний огляд кейсу не затверджено людиною.", "Після змістової перевірки встановіть human_review.status=approved.", "approval")

    issue_dicts = [asdict(i) for i in issues]
    errors = [i for i in issues if i.severity == "error"]
    mechanism_errors = [i for i in errors if i.category not in {"evidence", "rights", "approval", "coverage", "claim", "epistemic", "bitemporal"}]
    content_errors = [i for i in errors if i.category in {"evidence", "claim", "bitemporal", "qa"}]
    rights_errors = [i for i in errors if i.category in {"rights", "ethics"}]
    narrative_errors = [i for i in errors if i.category in {"narrative", "simulation"}]
    screenplay_errors = [i for i in errors if i.category == "screenplay"]
    storyspace_errors = [i for i in errors if i.category == "storyspace"]
    hypothesis_errors = [i for i in errors if i.category == "hypothesis"]
    world_atlas_errors = [i for i in errors if i.category == "world_atlas"]
    artwork_error_codes = {"ARTWORKS_REQUIRED", "ARTWORK_PLACE_UNKNOWN", "ARTWORK_ENTITY_UNKNOWN", "ARTWORK_IMAGE_RIGHTS_MISSING"}
    artwork_errors = [
        i for i in world_atlas_errors
        if i.record_id in artwork_ids or i.code in artwork_error_codes
    ]
    map_network_errors = [i for i in world_atlas_errors if i not in artwork_errors]
    approval_errors = [i for i in errors if i.category == "approval"]
    result = {
        "case_id": config.get("case_id", bundle["case_dir"].name),
        "schema_version": config.get("schema_version", "legacy"),
        "input_modes": bundle["modes"],
        "counts": {
            "sources": len(sources), "evidence_items": len(evidence_items), "entities": len(entities), "events": len(events),
            "claims": len(claims), "interpretations": len(interpretations), "simulations": len(simulations),
            "threads": len(threads), "scenes": len(scenes),
            "screenplay_scenes": len(script_scenes),
            "screenplay_blocks": sum(len(scene.get("blocks", [])) for scene in script_scenes),
            "story_paths": len(storyspace.get("story_paths", [])),
            "world_forces": len(storyspace.get("world_forces", [])),
            "timeline_lanes": len(storyspace.get("timeline_lanes", [])),
            "scene_ideas": len(storyspace.get("scene_ideas", [])),
            "visual_ideas": len(storyspace.get("visual_atlas", [])),
            "source_constellations": len(storyspace.get("source_constellations", [])),
            "hypotheses": len(hypotheses), "hypothesis_nodes": len(hypothesis_nodes),
            "hypothesis_relations": len(hypothesis_relations),
            "places": len(places), "place_routes": len(place_routes), "artworks": len(artworks), "world_relations": len(world_relations),
            "qa_items": len(qa_items), "screen_uses": len(screen_uses), "errors": len(errors),
            "warnings": sum(i.severity == "warning" for i in issues),
        },
        "gates": {
            "mechanism_pass": not mechanism_errors,
            "content_pass": not content_errors,
            "question_coverage_pass": all(coverage.values()) if coverage else False,
            "narrative_trace_pass": bool(scenes) and not narrative_errors,
            "screenplay_trace_pass": (not screenplay_required and not script_scenes) or (bool(script_scenes) and not screenplay_errors),
            "storyspace_trace_pass": (not storyspace_required and not storyspace) or (bool(storyspace.get("story_paths")) and not storyspace_errors),
            "hypothesis_trace_pass": (not hypotheses_required and not (hypotheses or hypothesis_nodes or hypothesis_relations)) or (bool(hypotheses and hypothesis_nodes and hypothesis_relations) and not hypothesis_errors),
            "world_atlas_trace_pass": (not world_atlas_required and not (places or world_relations)) or (bool(places and world_relations) and not map_network_errors),
            "artworks_trace_pass": (not artworks_required and not artworks) or (bool(artworks) and not artwork_errors),
            "rights_ethics_pass": bool(screen_uses) and not rights_errors,
            "qa_pass": bool(qa_items) and not any(i.category == "qa" for i in errors),
            "human_review_pass": not approval_errors and all(review_passes.values()),
            "script_ready": not errors,
        },
        "question_coverage": coverage,
        "review_passes": review_passes,
        "review_target_hash": review_target_hash,
        "issues": issue_dicts,
    }
    result["input_hash"] = stable_hash({
        "config": config, "sources": sources, "evidence_items": evidence_items, "entities": entities,
        "events": events, "claims": claims, "interpretations": interpretations, "simulations": simulations,
        "threads": threads, "scenes": scenes, "screenplay": screenplay, "storyspace": storyspace,
        "hypotheses": hypotheses, "hypothesis_nodes": hypothesis_nodes,
        "hypothesis_relations": hypothesis_relations,
        "places": places, "place_routes": place_routes, "artworks": artworks, "world_relations": world_relations,
        "qa_items": qa_items, "screen_uses": screen_uses,
    })
    return result


def set_path(target: dict[str, Any], path: str, value: Any) -> None:
    parts = [p for p in path.strip("/").split("/") if p]
    cursor = target
    for part in parts[:-1]:
        cursor = cursor.setdefault(part, {})
    if parts:
        cursor[parts[-1]] = value


def get_path(target: dict[str, Any], path: str, default: Any = None) -> Any:
    cursor: Any = target
    for part in [p for p in path.strip("/").split("/") if p]:
        if not isinstance(cursor, dict) or part not in cursor:
            return default
        cursor = cursor[part]
    return cursor


def apply_effect(state: dict[str, Any], effect: dict[str, Any]) -> None:
    op = effect.get("op")
    if op in {"set", "add", "remove"}:
        entity_id = effect.get("entity_id")
        entity = state["entities"].setdefault(entity_id, {"entity_id": entity_id, "attributes": {}})
        path = effect.get("path", "/attributes")
        if op == "set":
            set_path(entity, path, deepcopy(effect.get("value")))
        else:
            current = get_path(entity, path, [])
            if not isinstance(current, list):
                current = [current]
            if op == "add" and effect.get("value") not in current:
                current.append(deepcopy(effect.get("value")))
            elif op == "remove" and effect.get("value") in current:
                current.remove(effect.get("value"))
            set_path(entity, path, current)
    elif op == "transfer":
        key = f"{effect.get('asset_id')}#{effect.get('portion_id') or 'whole'}"
        state["custody"][key] = effect.get("to")
    elif op == "know":
        knower = str(effect.get("knower_id"))
        fact_id = str(effect.get("fact_id"))
        state["knowledge"].setdefault(knower, {})[fact_id] = {
            "status": effect.get("status"),
            "source_event_id": effect.get("source_event_id"),
        }
    elif op == "relate":
        relation_id = str(effect.get("relation_id"))
        state["relations"][relation_id] = {
            "relation_id": relation_id,
            "from_id": effect.get("from_id"),
            "to_id": effect.get("to_id"),
            "relation_type": effect.get("relation_type"),
            "status": effect.get("status", "active"),
        }


def fold_events(bundle: dict[str, Any], at: str | None = None) -> dict[str, Any]:
    entities = {
        e["entity_id"]: {
            "entity_id": e["entity_id"],
            "name": e.get("name", e["entity_id"]),
            "entity_type": e.get("entity_type", "unspecified"),
            "attributes": deepcopy(e.get("attributes", {})),
        }
        for e in bundle["entities"] if e.get("entity_id")
    }
    state: dict[str, Any] = {"entities": entities, "custody": {}, "knowledge": {}, "relations": {}, "event_history": []}
    transitions = []
    events = sorted(bundle["events"], key=lambda e: (time_key(e.get("valid_time", {}).get("start")), str(e.get("event_id"))))
    for index, event in enumerate(events):
        if event.get("record_type", "fact") != "fact":
            continue
        if at is not None and time_key(event.get("valid_time", {}).get("start"))[:3] > cutoff_key(at)[:3]:
            continue
        before = deepcopy(state)
        for effect in event.get("effects", []):
            effect_with_source = {**effect, "source_event_id": event.get("event_id")}
            apply_effect(state, effect_with_source)
        state["event_history"].append(event.get("event_id"))
        transitions.append({
            "index": index,
            "event_id": event.get("event_id"),
            "valid_time": event.get("valid_time", {}).get("start"),
            "before": before,
            "after": deepcopy(state),
        })
    return {"at": at, "final_state": state, "transitions": transitions}


def replay_bundle(bundle: dict[str, Any], mode: str, at: str | None, audience: str | None = None) -> dict[str, Any]:
    """Replay one of the three clocks without pretending they answer the same question."""
    if mode not in {"world", "research", "epistemic"}:
        raise ValueError(f"Unknown replay mode: {mode}")
    scoped = deepcopy(bundle)
    source_by_id = {source.get("source_id"): source for source in scoped["sources"]}
    excluded: list[dict[str, str]] = []
    kept: list[dict[str, Any]] = []
    for event in scoped["events"]:
        event_id = str(event.get("event_id"))
        if event.get("record_type", "fact") != "fact":
            excluded.append({"event_id": event_id, "reason": "noncanonical_record"})
            continue
        if mode == "world":
            if at is not None and time_key(event.get("valid_time", {}).get("start"))[:3] > cutoff_key(at)[:3]:
                excluded.append({"event_id": event_id, "reason": "world_event_after_cutoff"})
                continue
            kept.append(event)
            continue
        if mode == "research":
            recorded_at = event.get("recorded_at")
            if not valid_time(recorded_at) or time_key(recorded_at)[:3] > cutoff_key(at)[:3]:
                excluded.append({"event_id": event_id, "reason": "recorded_after_cutoff_or_undated"})
                continue
            kept.append(event)
            continue
        refs = evidence_refs_for(event, scoped)
        unavailable = []
        for ref in refs:
            source = source_by_id.get(ref.get("source_id"), {})
            available = source.get("source_available_from")
            if not valid_time(available) or time_key(available)[:3] > cutoff_key(at)[:3]:
                unavailable.append(str(ref.get("source_id")))
        if time_key(event.get("valid_time", {}).get("start"))[:3] > cutoff_key(at)[:3] or unavailable:
            reason = "world_event_after_cutoff" if not unavailable else "source_unavailable:" + ",".join(unavailable)
            excluded.append({"event_id": event_id, "reason": reason})
            continue
        kept.append(event)
    scoped["events"] = kept
    folded = fold_events(scoped, at=at if mode in {"world", "epistemic"} else None)
    result = {
        "mode": mode,
        "at": at,
        "audience": audience,
        "input_hash": stable_hash({"events": bundle["events"], "sources": bundle["sources"], "evidence_items": bundle["evidence_items"]}),
        "included_event_ids": [event.get("event_id") for event in kept],
        "excluded": excluded,
        **folded,
    }
    if mode == "epistemic":
        knowledge = folded["final_state"].get("knowledge", {})
        result["epistemic_state"] = knowledge.get(audience, {}) if audience else knowledge
        result["warning"] = "Це знання, змодельоване лише явними know-effects і доступними на cutoff джерелами; відсутність запису не доводить незнання."
    return result


def build_graph(bundle: dict[str, Any]) -> dict[str, Any]:
    nodes = []
    edges = []
    for entity in bundle["entities"]:
        nodes.append({"id": entity.get("entity_id"), "kind": "entity", "label": entity.get("name"), "type": entity.get("entity_type")})
    for event in bundle["events"]:
        eid = event.get("event_id")
        nodes.append({"id": eid, "kind": "event", "label": event.get("summary"), "time": event.get("valid_time", {}).get("start")})
        for actor in event.get("actor_ids", []):
            edges.append({"from": actor, "to": eid, "relation": "acted_in"})
        for subject in event.get("subject_ids", []):
            edges.append({"from": eid, "to": subject, "relation": "subject"})
        for obj in event.get("object_ids", []):
            edges.append({"from": eid, "to": obj, "relation": "object"})
        for place in event.get("place_ids", []):
            edges.append({"from": eid, "to": place, "relation": "place"})
        for effect in event.get("effects", []):
            if effect.get("op") == "relate":
                edges.append({
                    "id": effect.get("relation_id"), "from": effect.get("from_id"), "to": effect.get("to_id"),
                    "relation": effect.get("relation_type"), "source_event_id": eid,
                })
    return {"nodes": nodes, "edges": edges}


def build_lineage(bundle: dict[str, Any]) -> dict[str, Any]:
    """Trace source -> span -> record -> scene -> screen use without conflating the layers."""
    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    for source in bundle["sources"]:
        nodes.append({"id": source.get("source_id"), "kind": "source", "label": source.get("citation")})
    for item in bundle["evidence_items"]:
        evidence_id = item.get("evidence_id")
        nodes.append({"id": evidence_id, "kind": "evidence", "label": locator_text(item.get("locator"))})
        edges.append({"from": item.get("source_id"), "to": evidence_id, "relation": "contains_span"})
        for link in item.get("links", []):
            edges.append({"from": evidence_id, "to": link.get("record_id"), "relation": link.get("relation", "supports"), "alignment": link.get("alignment")})
    for event in bundle["events"]:
        nodes.append({"id": event.get("event_id"), "kind": "event", "label": event.get("summary")})
        for ref in evidence_refs_for(event, bundle):
            if ref.get("evidence_id"):
                edges.append({"from": ref.get("evidence_id"), "to": event.get("event_id"), "relation": ref.get("support", "supports")})
            elif ref.get("source_id"):
                edges.append({"from": ref.get("source_id"), "to": event.get("event_id"), "relation": "legacy_inline_evidence", "locator": ref.get("locator")})
    for claim in bundle["claims"]:
        nodes.append({"id": claim.get("claim_id"), "kind": "claim", "label": claim.get("question")})
        for version in claim.get("versions", []):
            nodes.append({"id": version.get("version_id"), "kind": "claim_version", "label": version.get("text")})
            edges.append({"from": version.get("version_id"), "to": claim.get("claim_id"), "relation": "version_of"})
            for ref in evidence_refs_for(version, bundle):
                origin = ref.get("evidence_id") or ref.get("source_id")
                if origin:
                    edges.append({"from": origin, "to": version.get("version_id"), "relation": ref.get("support", "supports"), "locator": ref.get("locator")})
    for key, id_field, kind, label_fields in (
        ("places", "place_id", "place", ("name", "place_id")),
        ("artworks", "artwork_id", "artwork", ("title_uk", "title", "artwork_id")),
        ("place_routes", "route_id", "route", ("title", "route_id")),
    ):
        for item in bundle.get(key, []):
            item_id = item.get(id_field)
            if key == "place_routes":
                label = next((item.get(field) for field in label_fields if item.get(field)), item_id)
                nodes.append({"id": item_id, "kind": kind, "label": label})
                for place_id in item.get("place_ids", []):
                    edges.append({"from": item_id, "to": place_id, "relation": "route_stop"})
            for ref in evidence_refs_for(item, bundle):
                origin = ref.get("evidence_id") or ref.get("source_id")
                if origin:
                    edges.append({"from": origin, "to": item_id, "relation": ref.get("support", "supports"), "locator": ref.get("locator")})
    for relation in bundle.get("world_relations", []):
        edges.append({
            "from": relation.get("from_id"), "to": relation.get("to_id"),
            "relation": relation.get("relation_type"), "relation_id": relation.get("relation_id"),
            "status": relation.get("status", "candidate"), "source_ids": relation.get("source_ids", []),
        })
    for interpretation in bundle["interpretations"]:
        nodes.append({"id": interpretation.get("interpretation_id"), "kind": "interpretation", "label": interpretation.get("thesis")})
        for record_id in interpretation.get("based_on_event_ids", []) + interpretation.get("based_on_claim_ids", []):
            edges.append({"from": record_id, "to": interpretation.get("interpretation_id"), "relation": "supports_interpretation"})
    for simulation in bundle["simulations"]:
        nodes.append({"id": simulation.get("simulation_id"), "kind": "simulation", "label": simulation.get("question")})
        edges.append({"from": simulation.get("diverges_from_event_id"), "to": simulation.get("simulation_id"), "relation": "noncanonical_branch"})
    for scene in bundle["scenes"]:
        nodes.append({"id": scene.get("scene_id"), "kind": "scene", "label": scene.get("title"), "screen_order": scene.get("screen_order")})
        for record_id in scene.get("record_refs", []):
            edges.append({"from": record_id, "to": scene.get("scene_id"), "relation": "used_in_scene"})
        for evidence_id in scene.get("evidence_ids", []):
            edges.append({"from": evidence_id, "to": scene.get("scene_id"), "relation": "shown_or_quoted_in_scene"})
        for use_id in scene.get("screen_use_ids", []):
            edges.append({"from": use_id, "to": scene.get("scene_id"), "relation": "clears_screen_use"})
    for use in bundle["screen_uses"]:
        nodes.append({"id": use.get("use_id"), "kind": "screen_use", "label": use.get("asset_description"), "status": use.get("status")})
        if use.get("source_id"):
            edges.append({"from": use.get("source_id"), "to": use.get("use_id"), "relation": "rights_for"})
    for scene in screenplay_scenes(bundle.get("screenplay", {})):
        scene_id = scene.get("scene_id")
        for block in scene.get("blocks", []):
            block_id = block.get("block_id")
            nodes.append({"id": block_id, "kind": "screenplay_block", "label": block.get("text"), "certainty": block.get("certainty")})
            edges.append({"from": scene_id, "to": block_id, "relation": "contains_block"})
            for record_id in block.get("record_refs", []) + block.get("claim_refs", []) + block.get("interpretation_refs", []) + block.get("simulation_refs", []):
                edges.append({"from": record_id, "to": block_id, "relation": "used_in_block"})
            for evidence_id in block.get("evidence_ids", []):
                edges.append({"from": evidence_id, "to": block_id, "relation": "supports_block"})
            for use_id in block.get("screen_use_ids", []):
                edges.append({"from": use_id, "to": block_id, "relation": "clears_block_use"})
    return {"nodes": nodes, "edges": edges}


def record_id_for(record: dict[str, Any]) -> str:
    return str(
        record.get("event_id") or record.get("version_id") or record.get("claim_id")
        or record.get("interpretation_id") or record.get("simulation_id")
        or record.get("place_id") or record.get("route_id") or record.get("artwork_id")
        or record.get("relation_id") or record.get("scene_id") or record.get("block_id") or "record"
    )


def normalized_evidence_for(record: dict[str, Any], bundle: dict[str, Any]) -> list[dict[str, Any]]:
    """Give legacy inline evidence stable generated IDs without upgrading its status."""
    record_id = record_id_for(record)
    source_by_id = {source.get("source_id"): source for source in bundle["sources"]}
    result: list[dict[str, Any]] = []
    for index, ref in enumerate(evidence_refs_for(record, bundle), 1):
        source = source_by_id.get(ref.get("source_id"), {})
        result.append({
            **ref,
            "evidence_id": ref.get("evidence_id") or f"INLINE-{record_id}-{index:02d}",
            "record_id": record_id,
            "generated_from_inline": not bool(ref.get("evidence_id")),
            "source": {
                "source_id": source.get("source_id"),
                "citation": source.get("citation"),
                "kind": source.get("kind"),
                "verification_status": source.get("verification_status", "unverified"),
                "source_available_from": source.get("source_available_from"),
                "independence_group": source.get("independence_group"),
                "identifiers": source.get("identifiers", {}),
                "quality_appraisal": source.get("quality_appraisal"),
                "rights": source.get("rights", {}),
            },
        })
    return result


def support_assessment(record: dict[str, Any], bundle: dict[str, Any]) -> dict[str, Any]:
    """Assess trace sufficiency separately from truth and human sign-off."""
    record_type = record.get("record_type", "fact")
    if record_type != "fact" and record.get("event_id"):
        return {"status": "noncanonical", "agent_supported": False, "blockers": ["NONCANONICAL_RECORD"], "evidence": []}
    refs = normalized_evidence_for(record, bundle)
    source_by_id = {source.get("source_id"): source for source in bundle["sources"]}
    blockers: list[str] = []
    direct = 0
    contextual = 0
    human = bool(refs)
    schema_v2 = str(bundle["config"].get("schema_version", "")).startswith("2.")
    for ref in refs:
        source = source_by_id.get(ref.get("source_id"))
        if source is None:
            blockers.append("SOURCE_UNKNOWN")
        elif VERIFICATION_ORDER.get(source.get("verification_status", "unverified"), 0) < VERIFICATION_ORDER["content_verified"]:
            blockers.append("SOURCE_CONTENT_UNVERIFIED")
        if not str(ref.get("locator", "")).strip():
            blockers.append("LOCATOR_MISSING")
        if not str(ref.get("quote", "")).strip():
            blockers.append("QUOTE_MISSING")
        verification = ref.get("verification", "unverified")
        if VERIFICATION_ORDER.get(verification, 0) < VERIFICATION_ORDER["agent_verified"]:
            blockers.append("QUOTE_NOT_AGENT_VERIFIED")
        if verification != "human_verified":
            human = False
        alignment = ref.get("alignment")
        semantic_review = ref.get("semantic_review")
        if schema_v2 and alignment in {None, "pending", "unsupported"}:
            blockers.append("SEMANTIC_ALIGNMENT_PENDING")
        if schema_v2 and VERIFICATION_ORDER.get(semantic_review or "unverified", 0) < VERIFICATION_ORDER["agent_verified"]:
            blockers.append("SEMANTIC_REVIEW_PENDING")
        polarity = ref.get("support", "supports")
        if polarity == "supports" and alignment not in {"contradicts", "unsupported"}:
            direct += 1
        elif polarity == "context" or alignment in {"qualified", "context"}:
            contextual += 1
        elif polarity == "contradicts" or alignment == "contradicts":
            blockers.append("EVIDENCE_CONTRADICTS_RECORD")
    blockers = list(dict.fromkeys(blockers))
    if blockers or not refs or not direct:
        status = "qualified" if refs and not blockers and contextual else "candidate_unsupported"
    elif human:
        status = "human_supported" if schema_v2 else "human_supported_legacy"
    else:
        status = "agent_supported" if schema_v2 else "agent_supported_legacy"
    return {
        "status": status,
        "agent_supported": status in {"agent_supported", "human_supported", "agent_supported_legacy", "human_supported_legacy"},
        "human_supported": status in {"human_supported", "human_supported_legacy"},
        "legacy_compatibility": not schema_v2,
        "blockers": blockers,
        "direct_support_count": direct,
        "context_count": contextual,
        "evidence": refs,
        "notice": "Це оцінка повноти доказового trace, а не автоматичний висновок про істину.",
    }


def flatten_state(value: Any, prefix: str = "") -> dict[str, Any]:
    """Flatten JSON state for stable before/after diffs."""
    if isinstance(value, dict):
        flattened: dict[str, Any] = {}
        for key in sorted(value):
            path = f"{prefix}/{key}" if prefix else f"/{key}"
            flattened.update(flatten_state(value[key], path))
        return flattened
    if isinstance(value, list):
        return {prefix or "/": deepcopy(value)}
    return {prefix or "/": deepcopy(value)}


def state_diff(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, Any]]:
    left = flatten_state(before)
    right = flatten_state(after)
    changes = []
    for path in sorted(set(left) | set(right)):
        if left.get(path) != right.get(path):
            changes.append({"path": path, "before": left.get(path), "after": right.get(path)})
    return changes


def event_order_uncertain(event: dict[str, Any], events: list[dict[str, Any]]) -> bool:
    start = str(event.get("valid_time", {}).get("start", ""))
    precision = event.get("valid_time", {}).get("precision")
    year = start[:4]
    if precision in {"year", "legacy"}:
        return any(other is not event and str(other.get("valid_time", {}).get("start", ""))[:4] == year for other in events)
    if precision == "month" and len(start) >= 7:
        return any(other is not event and str(other.get("valid_time", {}).get("start", ""))[:7] == start[:7] for other in events)
    return False


def fold_for_events(bundle: dict[str, Any], events: list[dict[str, Any]], *, include_initial_attributes: bool = True) -> dict[str, Any]:
    entities = bundle["entities"] if include_initial_attributes else [{**entity, "attributes": {}} for entity in bundle["entities"]]
    scoped = {**bundle, "events": events, "entities": entities}
    return fold_events(scoped)


def checkpoint_projection(
    bundle: dict[str, Any], events: list[dict[str, Any]], trust_view: str,
    assessments: dict[str, dict[str, Any]], blocked_by: list[str] | None = None,
) -> dict[str, Any]:
    include_initial = trust_view == "candidate"
    folded = fold_for_events(bundle, events, include_initial_attributes=include_initial)
    empty = fold_for_events(bundle, [], include_initial_attributes=include_initial)["final_state"]
    checkpoints = [{
        "checkpoint_id": f"CP-{trust_view.upper()}-000",
        "sequence": 0,
        "trust_view": trust_view,
        "valid_time": None,
        "after_event_id": None,
        "world_state": empty,
        "changed_paths": [],
        "blocked_by": blocked_by or [],
    }]
    transitions = []
    event_by_id = {event.get("event_id"): event for event in events}
    for sequence, transition in enumerate(folded["transitions"], 1):
        event = event_by_id.get(transition["event_id"], {})
        assessment = assessments.get(str(transition["event_id"]), {})
        changed = state_diff(transition["before"], transition["after"])
        checkpoint_id = f"CP-{trust_view.upper()}-{sequence:03d}"
        checkpoints.append({
            "checkpoint_id": checkpoint_id,
            "sequence": sequence,
            "trust_view": trust_view,
            "valid_time": transition.get("valid_time"),
            "after_event_id": transition.get("event_id"),
            "event_support_status": assessment.get("status"),
            "world_state": transition["after"],
            "changed_paths": changed,
            "unknowns": event.get("unknowns", []),
            "blocked_by": assessment.get("blockers", []),
        })
        transitions.append({
            "event_id": transition.get("event_id"),
            "valid_time": transition.get("valid_time"),
            "before_checkpoint": checkpoints[-2]["checkpoint_id"],
            "after_checkpoint": checkpoint_id,
            "support": assessment,
            "effects": deepcopy(event.get("effects", [])),
            "changed_paths": changed,
        })
    return {
        "trust_view": trust_view,
        "blocked_by": blocked_by or [],
        "event_count": len(events),
        "checkpoints": checkpoints,
        "transitions": transitions,
        "current_state": folded["final_state"],
    }


def resolve_record(bundle: dict[str, Any], record_id: str) -> dict[str, Any] | None:
    for event in bundle["events"]:
        if event.get("event_id") == record_id:
            return event
    for claim in bundle["claims"]:
        if claim.get("claim_id") == record_id:
            return claim
        for version in claim.get("versions", []):
            if version.get("version_id") == record_id:
                return version
    for item in bundle["interpretations"]:
        if item.get("interpretation_id") == record_id:
            return item
    for item in bundle["simulations"]:
        if item.get("simulation_id") == record_id:
            return item
    for key, field in (("places", "place_id"), ("place_routes", "route_id"), ("artworks", "artwork_id"), ("world_relations", "relation_id")):
        for item in bundle.get(key, []):
            if item.get(field) == record_id:
                return item
    return None


def record_trace(record_id: str, bundle: dict[str, Any]) -> dict[str, Any]:
    record = resolve_record(bundle, record_id)
    if record is None:
        return {"record_id": record_id, "kind": "unknown", "evidence": [], "source_ids": [], "status": "unknown"}
    if record.get("claim_id") and record.get("versions"):
        evidence = [ref for version in record.get("versions", []) for ref in normalized_evidence_for(version, bundle)]
        version_status = [support_assessment(version, bundle) for version in record.get("versions", [])]
        return {
            "record_id": record_id, "kind": "claim", "status": record.get("status"),
            "evidence": evidence, "source_ids": list(dict.fromkeys(ref.get("source_id") for ref in evidence if ref.get("source_id"))),
            "version_support": version_status,
        }
    if record.get("event_id"):
        assessment = support_assessment(record, bundle)
        return {"record_id": record_id, "kind": "event", "status": assessment["status"], "evidence": assessment["evidence"], "source_ids": list(dict.fromkeys(ref.get("source_id") for ref in assessment["evidence"] if ref.get("source_id"))), "assessment": assessment}
    if record.get("interpretation_id"):
        basis = record.get("based_on_event_ids", []) + record.get("based_on_claim_ids", [])
        return {"record_id": record_id, "kind": "interpretation", "status": record.get("status", "draft"), "evidence": [], "source_ids": [], "basis_record_ids": basis}
    if record.get("simulation_id"):
        source_ids = list(dict.fromkeys(source_id for phase in record.get("outputs", []) for source_id in phase.get("evidence_basis", [])))
        return {"record_id": record_id, "kind": "simulation", "status": record.get("status"), "evidence": [], "source_ids": source_ids, "canonical": False}
    if record.get("place_id") or record.get("route_id") or record.get("artwork_id") or record.get("relation_id"):
        kind = "place" if record.get("place_id") else "route" if record.get("route_id") else "artwork" if record.get("artwork_id") else "world_relation"
        assessment = support_assessment(record, bundle)
        return {"record_id": record_id, "kind": kind, "status": assessment["status"], "evidence": assessment["evidence"], "source_ids": list(dict.fromkeys(ref.get("source_id") for ref in assessment["evidence"] if ref.get("source_id"))), "assessment": assessment}
    evidence = normalized_evidence_for(record, bundle)
    return {"record_id": record_id, "kind": "claim_version", "status": support_assessment(record, bundle)["status"], "evidence": evidence, "source_ids": list(dict.fromkeys(ref.get("source_id") for ref in evidence if ref.get("source_id")))}


def annotate_screenplay(bundle: dict[str, Any]) -> dict[str, Any]:
    screenplay = deepcopy(bundle.get("screenplay", {}))
    use_by_id = {use.get("use_id"): use for use in bundle["screen_uses"]}
    for sequence in screenplay.get("sequences", []):
        for scene in sequence.get("scenes", []):
            for block in scene.get("blocks", []):
                refs = {
                    "events": list(dict.fromkeys(scene.get("record_refs", []) + block.get("record_refs", []))),
                    "claims": list(dict.fromkeys(scene.get("claim_refs", []) + block.get("claim_refs", []))),
                    "interpretations": list(dict.fromkeys(scene.get("interpretation_refs", []) + block.get("interpretation_refs", []))),
                    "simulations": list(dict.fromkeys(scene.get("simulation_refs", []) + block.get("simulation_refs", []))),
                }
                traces = [record_trace(record_id, bundle) for values in refs.values() for record_id in values]
                source_ids = list(dict.fromkeys([
                    *[source_id for trace in traces for source_id in trace.get("source_ids", []) if source_id],
                    *scene.get("source_ids", []),
                    *block.get("source_ids", []),
                ]))
                use_ids = list(dict.fromkeys(scene.get("screen_use_ids", []) + block.get("screen_use_ids", [])))
                fact_ready = bool(refs["events"]) and all(trace.get("status") in {"agent_supported", "human_supported", "agent_supported_legacy", "human_supported_legacy"} for trace in traces if trace.get("kind") == "event")
                block["trace"] = {
                    "refs": refs,
                    "records": traces,
                    "source_ids": source_ids,
                    "screen_uses": [use_by_id[use_id] for use_id in use_ids if use_id in use_by_id],
                    "factual_voiceover_ready": fact_ready if block.get("certainty") == "fact" else False,
                    "canonical": block.get("certainty") == "fact",
                    "disclosure": block.get("disclosure") or scene.get("on_screen_label"),
                    "lineage": [*source_ids, *[record_id for values in refs.values() for record_id in values], block.get("block_id")],
                }
    return screenplay


def compile_story_studio(
    bundle: dict[str, Any], annotated_screenplay: dict[str, Any], branches: list[dict[str, Any]],
) -> dict[str, Any]:
    """Translate the evidence model into a human-facing documentary writing room."""
    raw = deepcopy(bundle.get("storyspace") or {})
    sources = bundle["sources"]
    source_by_id = {source.get("source_id"): source for source in sources}
    entity_by_id = {entity.get("entity_id"): entity for entity in bundle["entities"]}
    event_by_id = {event.get("event_id"): event for event in bundle["events"]}
    scene_by_id = {scene.get("scene_id"): scene for scene in screenplay_scenes(annotated_screenplay)}

    record_by_id: dict[str, dict[str, Any]] = {**event_by_id}
    for claim in bundle["claims"]:
        if claim.get("claim_id"):
            record_by_id[claim["claim_id"]] = claim
        for version in claim.get("versions", []):
            if version.get("version_id"):
                record_by_id[version["version_id"]] = version
    record_by_id.update({item.get("interpretation_id"): item for item in bundle["interpretations"] if item.get("interpretation_id")})
    record_by_id.update({item.get("simulation_id"): item for item in bundle["simulations"] if item.get("simulation_id")})
    record_by_id.update({item.get("place_id"): item for item in bundle.get("places", []) if item.get("place_id")})
    record_by_id.update({item.get("route_id"): item for item in bundle.get("place_routes", []) if item.get("route_id")})
    record_by_id.update({item.get("artwork_id"): item for item in bundle.get("artworks", []) if item.get("artwork_id")})
    record_by_id.update({item.get("relation_id"): item for item in bundle.get("world_relations", []) if item.get("relation_id")})

    def record_label(record: dict[str, Any]) -> str:
        return str(
            record.get("summary") or record.get("text") or record.get("thesis")
            or record.get("question") or record.get("title_uk") or record.get("title")
            or record.get("name") or "Опора без назви"
        )

    def record_kind(record: dict[str, Any]) -> str:
        if record.get("event_id"):
            return "Подія"
        if record.get("claim_id") or record.get("version_id"):
            return "Версія твердження"
        if record.get("interpretation_id"):
            return "Авторська інтерпретація"
        if record.get("simulation_id"):
            return "Умовна модель"
        if record.get("place_id"):
            return "Місце"
        if record.get("route_id"):
            return "Маршрут"
        if record.get("artwork_id"):
            return "Твір"
        if record.get("relation_id"):
            return "Зв'язок"
        return "Опора"

    def record_view(record_id: str) -> dict[str, Any] | None:
        record = record_by_id.get(record_id)
        if not record:
            return None
        trace = record_trace(record_id, bundle)
        status = trace.get("status", "unknown")
        status_label = (
            "Перевірено в джерелі" if status in {"agent_supported", "human_supported", "agent_supported_legacy", "human_supported_legacy"}
            else "Умовна модель" if trace.get("kind") == "simulation"
            else "Потребує перевірки"
        )
        return {
            "record_id": record_id,
            "label": record_label(record),
            "kind": record_kind(record),
            "time": record.get("valid_time", {}).get("start") if isinstance(record.get("valid_time"), dict) else None,
            "status": status,
            "status_label": status_label,
            "source_ids": trace.get("source_ids", []),
        }

    linked_by_source: dict[str, list[dict[str, Any]]] = {str(source_id): [] for source_id in source_by_id if source_id}
    for record_id in record_by_id:
        view = record_view(record_id)
        if not view:
            continue
        for source_id in view.get("source_ids", []):
            linked_by_source.setdefault(str(source_id), [])
            if view["record_id"] not in {item["record_id"] for item in linked_by_source[str(source_id)]}:
                linked_by_source[str(source_id)].append(view)
    for simulation in bundle["simulations"]:
        view = record_view(str(simulation.get("simulation_id")))
        for phase in simulation.get("outputs", []):
            for source_id in phase.get("evidence_basis", []):
                if view and view["record_id"] not in {item["record_id"] for item in linked_by_source.setdefault(str(source_id), [])}:
                    linked_by_source[str(source_id)].append(view)

    kind_labels = {
        "primary_document": "Первинний документ", "official_report": "Офіційний звіт",
        "official_audit": "Незалежний державний аудит", "official_guidance": "Настанова",
        "official_strategy": "Публічна стратегія", "official_public_guidance": "Публічна інструкція",
        "official_public_health_guidance": "Публічна профільна настанова", "official_risk_assessment": "Оцінка ризиків",
        "peer_reviewed_article": "Наукова стаття", "peer_reviewed_review": "Науковий огляд",
        "peer_reviewed_experiment": "Експериментальне дослідження", "peer_reviewed_qualitative_study": "Якісне дослідження",
        "peer_reviewed_mixed_methods": "Змішане дослідження", "research_report": "Дослідницький звіт",
        "consensus_report": "Консенсусний звіт", "expert_consensus_report": "Експертний консенсус",
        "international_official_guidance": "Міжнародна настанова", "international_safety_guide": "Міжнародний стандарт",
        "catalogue_raisonne": "Каталог-резоне", "scholarly_monograph": "Наукова монографія",
        "scholarly_exhibition_catalogue": "Науковий каталог виставки",
        "edited_scholarly_volume": "Колективна наукова монографія",
        "museum_exhibition_and_catalogue": "Музейна виставка й каталог",
        "primary_document_transmitted_in_scholarship": "Первинний документ у науковій публікації",
        "museum_research_dossier": "Музейне дослідницьке досьє",
        "scholarly_reference_work": "Наукове довідкове видання",
    }

    def source_limit(source: dict[str, Any]) -> str:
        limitations = (source.get("quality_appraisal") or {}).get("limitations", [])
        if limitations:
            return " ".join(str(item) for item in limitations[:2])
        kind = str(source.get("kind", ""))
        if "audit" in kind:
            return "Аудит оцінює визначений об’єкт, процедуру й період; його висновок не можна автоматично поширювати на всю систему."
        if "guidance" in kind or "strategy" in kind:
            return "Описує рекомендовану або заявлену практику; не доводить її фактичне виконання в конкретному випадку."
        if "peer_reviewed" in kind or "research" in kind:
            return "Висновки обмежені дизайном, вибіркою та умовами конкретного дослідження."
        if "primary" in kind:
            return "Фіксує позицію автора й історичний зріз; не замінює незалежного аудиту."
        return "Потребує читання в межах власного жанру, часу та інституційної позиції."

    constellations = deepcopy(raw.get("source_constellations", []))
    if not constellations:
        buckets: dict[str, dict[str, Any]] = {
            "documents": {"constellation_id": "auto-documents", "title": "Первинні документи й інституційна історія", "question": "Що зафіксували учасники та установи у відповідний час?", "source_ids": []},
            "research": {"constellation_id": "auto-research", "title": "Академічні дослідження й синтези", "question": "Які процеси пояснює дослідження і де закінчується його застосовність?", "source_ids": []},
            "experience": {"constellation_id": "auto-experience", "title": "Досвід, поведінка й комунікація", "question": "Як різні учасники переживають, описують і розуміють процес?", "source_ids": []},
            "accountability": {"constellation_id": "auto-accountability", "title": "Перевірка, критика й прогалини", "question": "Що перевірено незалежно, що оскаржується і чого бракує?", "source_ids": []},
        }
        for source in sources:
            kind = str(source.get("kind", ""))
            bucket = "accountability" if "audit" in kind else "experience" if any(token in kind for token in ("qualitative", "mixed", "communication", "interview", "oral")) else "research" if any(token in kind for token in ("peer_reviewed", "guidance", "consensus", "research", "monograph", "catalog")) else "documents"
            buckets[bucket]["source_ids"].append(source.get("source_id"))
        constellations = [bucket for bucket in buckets.values() if bucket["source_ids"]]

    constellation_by_source: dict[str, list[str]] = {}
    for constellation in constellations:
        for source_id in constellation.get("source_ids", []):
            constellation_by_source.setdefault(str(source_id), []).append(str(constellation.get("constellation_id")))

    def source_short_label(source: dict[str, Any]) -> str:
        explicit = str(source.get("short_label") or "").strip()
        if explicit:
            return explicit
        citation = re.sub(r"[*_`]+", "", str(source.get("citation") or source.get("source_id") or "Джерело"))
        citation = re.sub(r"\s+", " ", citation).strip()
        return citation if len(citation) <= 56 else citation[:53].rstrip(" ,.;:") + "…"

    evidence_by_source: dict[str, list[dict[str, Any]]] = {}
    seen_source_evidence: set[tuple[str, str]] = set()
    for record_id, record in record_by_id.items():
        for index, ref in enumerate(evidence_refs_for(record, bundle), 1):
            source_id = str(ref.get("source_id") or "")
            if not source_id:
                continue
            evidence_id = str(ref.get("evidence_id") or f"INLINE-{record_id}-{index:02d}")
            key = (source_id, evidence_id)
            if key in seen_source_evidence:
                continue
            seen_source_evidence.add(key)
            evidence_by_source.setdefault(source_id, []).append({
                "evidence_id": evidence_id,
                "record_id": record_id,
                "record_label": record_label(record),
                "quote": ref.get("quote", ""),
                "locator": locator_text(ref.get("locator")),
                "relation": ref.get("support", "supports"),
                "alignment": ref.get("alignment", "pending"),
                "verification": ref.get("verification", "unverified"),
                "exact_span": bool(str(ref.get("quote", "")).strip() and locator_text(ref.get("locator"))),
            })

    source_library = []
    for source in sources:
        source_id = str(source.get("source_id"))
        linked = linked_by_source.get(source_id, [])
        source_library.append({
            "source_id": source_id,
            "short_label": source_short_label(source),
            "citation": source.get("citation", "Джерело без бібліографічного опису"),
            "kind": source.get("kind", "unspecified"),
            "kind_label": kind_labels.get(source.get("kind"), "Джерело"),
            "url": (source.get("identifiers") or {}).get("url") or (source.get("identifiers") or {}).get("doi"),
            "verification_status": source.get("verification_status", "unverified"),
            "verification_label": {
                "human_verified": "Людиною підтверджено",
                "agent_verified": "Агентно підтверджено",
                "content_verified": "Агентно звірено",
                "existence_verified": "Існування звірено",
                "unverified": "Не перевірено",
            }.get(source.get("verification_status", "unverified"), "Не перевірено"),
            "rights": source.get("rights", {}),
            "source_role": (source.get("quality_appraisal") or {}).get("source_role") or source.get("purpose") or "Роль у дослідженні потребує уточнення.",
            "what_it_supports": [item["label"] for item in linked[:4]],
            "linked_records": linked,
            "evidence_spans": evidence_by_source.get(source_id, []),
            "exact_span_count": sum(item["exact_span"] for item in evidence_by_source.get(source_id, [])),
            "limits": source_limit(source),
            "constellation_ids": constellation_by_source.get(source_id, []),
        })

    source_library_by_id = {entry["source_id"]: entry for entry in source_library}

    def source_for_record(source_id: str, item: dict[str, Any]) -> dict[str, Any] | None:
        source = source_library_by_id.get(source_id)
        if not source:
            return None
        refs = [ref for ref in evidence_refs_for(item, bundle) if str(ref.get("source_id")) == source_id]
        eligible = any(
            bool(str(ref.get("quote", "")).strip())
            and bool(locator_text(ref.get("locator")))
            and VERIFICATION_ORDER.get(ref.get("verification", "unverified"), 0) >= VERIFICATION_ORDER["agent_verified"]
            and ref.get("alignment", "pending") not in {"pending", "unsupported"}
            for ref in refs
        )
        return {
            **source,
            "record_support": {
                "eligible": eligible,
                "evidence_ids": [ref.get("evidence_id") for ref in refs if ref.get("evidence_id")],
                "alignment": list(dict.fromkeys(ref.get("alignment", "pending") for ref in refs)),
                "note": "Зелений стан означає точний span + locator + agent semantic review саме для цього запису, а не лише авторитетність джерела.",
            },
        }

    def annotated_item(item: dict[str, Any]) -> dict[str, Any]:
        record_ids = list(dict.fromkeys(item.get("record_refs", []) + item.get("event_refs", []) + item.get("claim_refs", [])))
        records = [view for record_id in record_ids if (view := record_view(str(record_id)))]
        source_ids = list(dict.fromkeys(item.get("source_ids", []) + [source_id for view in records for source_id in view.get("source_ids", [])]))
        return {
            **item,
            "records": records,
            "sources": [bound for source_id in source_ids if (bound := source_for_record(source_id, item))],
            "source_count": len(source_ids),
            "support_label": "Має перевірені опори" if records and all(record["status_label"] == "Перевірено в джерелі" for record in records if record["kind"] != "Авторська інтерпретація") else "Змішаний рівень певності",
        }

    story_paths = deepcopy(raw.get("story_paths", []))
    if not story_paths:
        for index, thread in enumerate(bundle["threads"], 1):
            story_paths.append({
                "path_id": f"auto-path-{index}", "title": thread.get("question") or f"Лінія {index}",
                "dramatic_question": thread.get("question"), "promise": thread.get("promise"),
                "ending_question": thread.get("payoff"),
                "record_refs": [record_id for record_id in (thread.get("opened_by"), thread.get("resolved_by")) if record_id],
                "scene_refs": [], "visual_signature": "Потребує авторського рішення.",
            })

    world_forces = deepcopy(raw.get("world_forces", []))
    if not world_forces:
        for index, entity in enumerate(bundle["entities"][:12], 1):
            world_forces.append({
                "force_id": f"auto-force-{index}", "name": entity.get("name"),
                "role": entity.get("entity_type", "учасник світу"),
                "pressure": "Роль і тиск у драматургії ще треба сформулювати.",
                "entity_refs": [entity.get("entity_id")], "record_refs": [],
            })

    timeline_lanes = deepcopy(raw.get("timeline_lanes", []))
    if not timeline_lanes:
        lanes: dict[str, list[dict[str, Any]]] = {}
        for event in sorted(bundle["events"], key=lambda item: (time_key(item.get("valid_time", {}).get("start")), str(item.get("event_id")))):
            lanes.setdefault(str(event.get("lane") or "Головна лінія"), []).append({"event_ref": event.get("event_id")})
        timeline_lanes = [{"lane_id": f"auto-lane-{index}", "title": lane.replace("_", " ").title(), "purpose": "Окрема часова гілка світу.", "entries": entries} for index, (lane, entries) in enumerate(lanes.items(), 1)]
    for lane in timeline_lanes:
        annotated_entries = []
        for entry in lane.get("entries", []):
            record_ids = entry.get("record_refs", []) + ([entry.get("event_ref")] if entry.get("event_ref") else [])
            records = [view for record_id in record_ids if (view := record_view(str(record_id)))]
            source_ids = list(dict.fromkeys(entry.get("source_ids", []) + [source_id for record in records for source_id in record.get("source_ids", [])]))
            annotated_entries.append({
                **entry, "records": records,
                "time": entry.get("time") or (records[0].get("time") if records else None),
                "label": entry.get("label") or (records[0].get("label") if records else "Подія"),
                "sources": [source_library_by_id[source_id] for source_id in source_ids if source_id in source_library_by_id],
                "source_count": len(source_ids),
            })
        lane["entries"] = annotated_entries

    scene_ideas = deepcopy(raw.get("scene_ideas", []))
    if not scene_ideas:
        for index, scene in enumerate(screenplay_scenes(annotated_screenplay), 1):
            record_refs = list(dict.fromkeys(scene.get("record_refs", []) + scene.get("claim_refs", []) + scene.get("interpretation_refs", []) + scene.get("simulation_refs", [])))
            scene_ideas.append({
                "scene_idea_id": f"auto-scene-{index}", "title": scene.get("title"),
                "mode": scene.get("mode"), "story_function": scene.get("dramatic_action") or scene.get("focalization"),
                "visual": scene.get("visual_strategy") or "Потребує візуальної розробки.",
                "record_refs": record_refs, "scene_refs": [scene.get("scene_id")],
                "questions": [],
            })

    visual_atlas = deepcopy(raw.get("visual_atlas", []))
    if not visual_atlas:
        seen_visuals: set[str] = set()
        for event in bundle["events"]:
            for visual in (event.get("dramaturgy") or {}).get("visual_assets", []):
                if visual in seen_visuals:
                    continue
                seen_visuals.add(str(visual))
                visual_atlas.append({
                    "visual_id": f"auto-visual-{len(visual_atlas)+1}", "title": str(visual),
                    "family": "Архів / графічна опора", "cinematic_value": "Візуалізує зміну, яку інакше важко побачити.",
                    "treatment": "Використати як частину сцени, не як самодостатню інфографіку.",
                    "record_refs": [event.get("event_id")], "source_ids": [], "material_status": "Потрібен пошук матеріалу",
                })

    editorial_uses: dict[str, list[str]] = {}
    for label, items in (
        ("Траєкторія", story_paths), ("Сила світу", world_forces),
        ("Сцена", scene_ideas), ("Візуальна мова", visual_atlas),
    ):
        for item in items:
            item_label = item.get("title") or item.get("name") or label
            for source_id in item.get("source_ids", []):
                value = f"{label}: {item_label}"
                if value not in editorial_uses.setdefault(str(source_id), []):
                    editorial_uses[str(source_id)].append(value)
    for constellation in constellations:
        for source_id in constellation.get("source_ids", []):
            value = f'Джерельне сузір’я: {constellation.get("title", "тематична група")}'
            if value not in editorial_uses.setdefault(str(source_id), []):
                editorial_uses[str(source_id)].append(value)
    for label, items, title_fields in (
        ("Місце", bundle.get("places", []), ("name", "place_id")),
        ("Маршрут", bundle.get("place_routes", []), ("title", "route_id")),
        ("Твір", bundle.get("artworks", []), ("title_uk", "title", "artwork_id")),
        ("Зв'язок", bundle.get("world_relations", []), ("summary", "relation_type", "relation_id")),
    ):
        for item in items:
            item_label = next((str(item.get(field)) for field in title_fields if item.get(field)), label)
            for source_id in item.get("source_ids", []):
                value = f"{label}: {item_label}"
                if value not in editorial_uses.setdefault(str(source_id), []):
                    editorial_uses[str(source_id)].append(value)
    for source in source_library:
        merged = list(dict.fromkeys(source.get("what_it_supports", []) + editorial_uses.get(source["source_id"], [])))
        source["what_it_supports"] = merged[:8]
        source["story_uses"] = editorial_uses.get(source["source_id"], [])

    annotated_constellations = []
    for constellation in constellations:
        source_ids = constellation.get("source_ids", [])
        annotated_constellations.append({
            **constellation,
            "sources": [source_library_by_id[source_id] for source_id in source_ids if source_id in source_library_by_id],
            "source_count": len(source_ids),
        })

    annotated_hypothesis_nodes = []
    hypothesis_node_by_id: dict[str, dict[str, Any]] = {}
    for node in bundle.get("hypothesis_nodes", []):
        annotated = annotated_item(node)
        annotated["entities"] = [entity_by_id[entity_id] for entity_id in node.get("entity_refs", []) if entity_id in entity_by_id]
        annotated_hypothesis_nodes.append(annotated)
        hypothesis_node_by_id[str(node.get("node_id"))] = annotated

    annotated_relations = []
    for relation in bundle.get("hypothesis_relations", []):
        node = hypothesis_node_by_id.get(str(relation.get("node_id")), {})
        source_ids = list(dict.fromkeys(relation.get("source_ids", []) + [source.get("source_id") for source in node.get("sources", [])]))
        annotated_relations.append({
            **relation,
            "sources": [source_library_by_id[source_id] for source_id in source_ids if source_id in source_library_by_id],
            "source_count": len(source_ids),
        })

    annotated_hypotheses = []
    for hypothesis in bundle.get("hypotheses", []):
        annotated = annotated_item(hypothesis)
        annotated["about"] = [entity_by_id[entity_id] for entity_id in hypothesis.get("about_refs", []) if entity_id in entity_by_id]
        annotated["relations"] = [relation for relation in annotated_relations if relation.get("hypothesis_id") == hypothesis.get("hypothesis_id")]
        annotated_hypotheses.append(annotated)

    place_by_id = {str(item.get("place_id")): item for item in bundle.get("places", []) if item.get("place_id")}
    artwork_by_id = {str(item.get("artwork_id")): item for item in bundle.get("artworks", []) if item.get("artwork_id")}

    def world_annotated(item: dict[str, Any]) -> dict[str, Any]:
        enriched = deepcopy(item)
        enriched["record_refs"] = list(dict.fromkeys(
            enriched.get("record_refs", []) + enriched.get("event_ids", []) + enriched.get("claim_ids", [])
        ))
        return annotated_item(enriched)

    annotated_places = []
    for place in bundle.get("places", []):
        place_id = str(place.get("place_id"))
        related_events = [
            event for event in bundle["events"]
            if place_id in event.get("place_ids", []) or event.get("event_id") in place.get("event_ids", [])
        ]
        related_artworks = [
            artwork for artwork in bundle.get("artworks", [])
            if place_id in artwork.get("depicted_place_ids", []) + artwork.get("creation_place_ids", [])
        ]
        annotated = world_annotated(place)
        annotated.update({
            "events": [record_view(str(event.get("event_id"))) for event in related_events if event.get("event_id")],
            "artworks": [{"artwork_id": artwork.get("artwork_id"), "title": artwork.get("title_uk") or artwork.get("title")} for artwork in related_artworks],
            "event_count": len(related_events), "artwork_count": len(related_artworks),
        })
        annotated_places.append(annotated)
    annotated_place_by_id = {str(item.get("place_id")): item for item in annotated_places if item.get("place_id")}

    annotated_artworks = []
    for artwork in bundle.get("artworks", []):
        annotated = world_annotated(artwork)
        annotated.update({
            "creators": [entity_by_id[entity_id] for entity_id in artwork.get("creator_ids", []) if entity_id in entity_by_id],
            "subjects": [entity_by_id[entity_id] for entity_id in artwork.get("subject_ids", []) if entity_id in entity_by_id],
            "repositories": [entity_by_id[entity_id] for entity_id in artwork.get("repository_ids", []) if entity_id in entity_by_id],
            "depicted_places": [annotated_place_by_id[place_id] for place_id in artwork.get("depicted_place_ids", []) if place_id in annotated_place_by_id],
            "creation_places": [annotated_place_by_id[place_id] for place_id in artwork.get("creation_place_ids", []) if place_id in annotated_place_by_id],
        })
        annotated_artworks.append(annotated)

    world_nodes: dict[str, dict[str, Any]] = {
        str(entity_id): {"id": entity_id, "label": entity.get("name"), "kind": entity.get("entity_type", "entity")}
        for entity_id, entity in entity_by_id.items()
    }
    for place in annotated_places:
        world_nodes[str(place.get("place_id"))] = {"id": place.get("place_id"), "label": place.get("name"), "kind": "place"}
    for artwork in annotated_artworks:
        world_nodes[str(artwork.get("artwork_id"))] = {"id": artwork.get("artwork_id"), "label": artwork.get("title_uk") or artwork.get("title"), "kind": "artwork"}

    annotated_world_relations = []
    for relation in bundle.get("world_relations", []):
        annotated = world_annotated(relation)
        annotated["from_node"] = world_nodes.get(str(relation.get("from_id")), {"id": relation.get("from_id"), "label": relation.get("from_id"), "kind": "unknown"})
        annotated["to_node"] = world_nodes.get(str(relation.get("to_id")), {"id": relation.get("to_id"), "label": relation.get("to_id"), "kind": "unknown"})
        annotated_world_relations.append(annotated)

    annotated_routes = []
    for route in bundle.get("place_routes", []):
        annotated = world_annotated(route)
        annotated["stops"] = [annotated_place_by_id[place_id] for place_id in route.get("place_ids", []) if place_id in annotated_place_by_id]
        annotated_routes.append(annotated)

    orientation = raw.get("orientation", {})
    if not orientation:
        questions = bundle["config"].get("questions", [])
        orientation = {
            "essential_question": questions[0].get("text") if questions else f'Який фільм прихований у темі «{bundle["config"].get("title", "кейс") }»?',
            "central_tension": "Між тим, що корпус стверджує, і тим, що він справді дозволяє показати.",
            "narrative_promise": "Розкласти тему на зміни, сили, людей і відкриті питання.",
            "why_now": "Потребує авторського формулювання.",
            "audience_journey": ["Увійти у світ", "Побачити конфлікт", "Змінити початкове уявлення"],
        }

    entity_type_labels = {
        "person": "Людина", "population": "Група людей", "institution": "Установа",
        "place": "Місце", "object": "Об'єкт", "policy_system": "Система",
        "information_object": "Повідомлення / знання", "simulation_world": "Умовний світ",
    }
    participants = []
    for entity in bundle["entities"]:
        entity_id = entity.get("entity_id")
        related_events = sorted([
            event for event in bundle["events"]
            if entity_id in (
                event.get("actor_ids", []) + event.get("subject_ids", [])
                + event.get("object_ids", []) + event.get("place_ids", [])
            )
        ], key=lambda event: (time_key(event.get("valid_time", {}).get("start")), str(event.get("event_id"))))
        related_forces = [
            force.get("name") for force in world_forces
            if entity_id in force.get("entity_refs", []) and force.get("name")
        ]
        participants.append({
            "entity_id": entity_id,
            "name": entity.get("name", "Учасник без назви"),
            "entity_type": entity.get("entity_type", "other"),
            "type_label": entity_type_labels.get(entity.get("entity_type"), "Учасник світу"),
            "role_in_world": entity.get("role") or (
                "; ".join(related_forces) if related_forces
                else "Пов'язаний із хронологією та доказовою моделлю."
            ),
            "event_count": len(related_events),
            "story_moments": [record_label(event) for event in related_events[:4]],
            "timeline": [
                {
                    "event_id": event.get("event_id"),
                    "time": event.get("valid_time", {}).get("start"),
                    "label": record_label(event),
                    "status_label": (record_view(str(event.get("event_id"))) or {}).get("status_label", "Потребує перевірки"),
                }
                for event in related_events
            ],
            "force_names": related_forces,
        })

    return {
        "schema_version": "storypoledoc.story-studio/1.2",
        "orientation": orientation,
        "how_to_use": raw.get("how_to_use", [
            {"title": "Оберіть траєкторію", "body": "Почніть з одного драматичного питання, а не з готової структури актів."},
            {"title": "Пройдіть крізь світ", "body": "Перевірте сили, людей, місця й часові гілки, які цю траєкторію підтримують або ламають."},
            {"title": "Зберіть кіноматеріал", "body": "Додайте до добірки сцени, візуальні ідеї та джерела, які можна реально отримати або зняти."},
            {"title": "Згенеруйте brief", "body": "Добірка стає структурованим запитом для сценариста або агента; provenance лишається прикріпленим."},
        ]),
        "story_paths": [annotated_item(item) for item in story_paths],
        "world_forces": [
            {**annotated_item(item), "entities": [entity_by_id[entity_id] for entity_id in item.get("entity_refs", []) if entity_id in entity_by_id]}
            for item in world_forces
        ],
        "participants": participants,
        "timeline_lanes": timeline_lanes,
        "scene_ideas": [annotated_item(item) for item in scene_ideas],
        "visual_atlas": [annotated_item(item) for item in visual_atlas],
        "source_constellations": annotated_constellations,
        "source_library": source_library,
        "hypothesis_graph": {
            "evidence_nodes": annotated_hypothesis_nodes,
            "hypotheses": annotated_hypotheses,
            "relations": annotated_relations,
            "method_note": "Ребра показують напрям аргументу, а не числову ймовірність. Кількість джерел не перетворює гіпотезу на факт.",
        },
        "world_atlas": {
            "focus_entity_id": raw.get("orientation", {}).get("focus_entity_id") or bundle.get("config", {}).get("focus_entity_id"),
            "places": annotated_places,
            "routes": annotated_routes,
            "artworks": annotated_artworks,
            "relations": annotated_world_relations,
            "nodes": list(world_nodes.values()),
            "method_note": "Координати показують просторове наближення, а лінії route — послідовність підтверджених точок, не відновлений історичний шлях. Історична присутність, зображене місце, місце створення і сучасне зберігання залишаються різними зв'язками.",
        },
        "writing_room": raw.get("writing_room", {}),
        "conditional_branches": branches,
        "technical_note": "Внутрішні ID збережені для provenance, але не є основною мовою інтерфейсу.",
    }


def compile_operator_cockpit(
    bundle: dict[str, Any], report: dict[str, Any], studio: dict[str, Any],
    annotated_screenplay: dict[str, Any],
) -> dict[str, Any]:
    """Create a role-aware, human-readable case status without weakening gates."""
    gates = report.get("gates", {})
    counts = report.get("counts", {})
    sequences = annotated_screenplay.get("sequences", [])
    screen_uses = bundle.get("screen_uses", [])
    rights_open = sum(
        use.get("status", "review_required") not in {"cleared", "not_applicable"}
        for use in screen_uses
    )
    relations = studio.get("world_atlas", {}).get("relations", [])
    relation_counts: dict[str, int] = {}
    for relation in relations:
        for key in (relation.get("from_id"), relation.get("to_id")):
            if key:
                relation_counts[str(key)] = relation_counts.get(str(key), 0) + 1

    people = [
        participant for participant in studio.get("participants", [])
        if participant.get("entity_type") == "person"
    ]
    character_focus = []
    for participant in sorted(
        people,
        key=lambda item: (
            -relation_counts.get(str(item.get("entity_id")), 0),
            -int(item.get("event_count", 0)),
            str(item.get("name", "")),
        ),
    )[:6]:
        timeline = participant.get("timeline", [])
        character_focus.append({
            "entity_id": participant.get("entity_id"),
            "name": participant.get("name"),
            "role_in_world": participant.get("role_in_world"),
            "force_names": participant.get("force_names", []),
            "event_count": participant.get("event_count", 0),
            "relation_count": relation_counts.get(str(participant.get("entity_id")), 0),
            "first_anchor": timeline[0] if timeline else None,
            "latest_anchor": timeline[-1] if timeline else None,
        })

    next_decisions: list[dict[str, Any]] = []

    def add_decision(title: str, body: str, view: str, audience: str = "Уся команда") -> None:
        if title not in {item["title"] for item in next_decisions}:
            next_decisions.append({"title": title, "body": body, "view": view, "audience": audience})

    if len(studio.get("story_paths", [])) < 3:
        add_decision(
            "Розвести щонайменше три різні фільми",
            "Сформулюйте окремі драматичні питання, ставки, повороти й фінали, перш ніж обирати основну версію.",
            "paths", "Сценарист",
        )
    if not character_focus:
        add_decision(
            "Визначити людей і сили історії",
            "Додайте героїв, інституції, типізовані зв’язки та події, у яких змінюється їхній стан.",
            "people", "Сценарист / режисер",
        )
    if not studio.get("scene_ideas"):
        add_decision(
            "Перевести дослідження у спостережувані сцени",
            "Для кожної лінії зафіксуйте дію, простір, героя, звук, доступ і джерельну межу.",
            "scenes", "Режисер",
        )
    if not sequences:
        add_decision(
            "Зібрати першу монтажну вісь",
            "Після вибору траєкторії розкладіть її на послідовності й сцени з орієнтовним хронометражем.",
            "script", "Сценарист",
        )
    if rights_open:
        add_decision(
            "Закрити доступ і права для екранних матеріалів",
            f"{rights_open} запланованих використань ще потребують дозволу, іншої правової підстави або заміни.",
            "visuals", "Продюсер",
        )
    if not gates.get("human_review_pass"):
        add_decision(
            "Призначити людські перегляди поточного корпусу",
            "Окремо потрібні source, domain, editorial і legal/ethics рішення на актуальному хеші даних.",
            "sources", "Продюсер",
        )

    category_views = {
        "rights": "visuals", "ethics": "visuals", "screenplay": "script",
        "storyspace": "paths", "narrative": "scenes", "hypothesis": "hypotheses",
        "evidence": "sources", "source": "sources", "qa": "script",
        "world_atlas": "people", "approval": "sources",
    }
    covered_categories = set()
    if rights_open:
        covered_categories.update({"rights", "ethics"})
    if not gates.get("human_review_pass"):
        covered_categories.add("approval")
    if len(studio.get("story_paths", [])) < 3:
        covered_categories.add("storyspace")
    if not studio.get("scene_ideas"):
        covered_categories.add("narrative")
    if not sequences:
        covered_categories.add("screenplay")
    for issue in report.get("issues", []):
        if issue.get("severity") != "error":
            continue
        category = str(issue.get("category") or "")
        if category in covered_categories:
            continue
        add_decision(
            "Закрити критичну прогалину",
            str(issue.get("fix") or issue.get("message") or "Перевірте validation report."),
            category_views.get(category, "sources"),
            "Дослідник / продюсер",
        )
        covered_categories.add(category)
        if len(next_decisions) >= 6:
            break
    if not next_decisions:
        add_decision(
            "Обрати наступне авторське рішення",
            "Порівняйте траєкторії, зберіть сцени й опори до власної версії та зафіксуйте редакційний вибір.",
            "paths", "Уся команда",
        )

    roles = [
        {
            "id": "writer", "label": "Сценарист", "headline": "Від питання до драматургічної версії",
            "summary": "Порівнюйте різні фільми всередині матеріалу, стежте за дугами людей і збирайте сцени у власний brief.",
            "actions": [
                {"label": "Порівняти лінії історії", "view": "paths"},
                {"label": "Побачити героїв і зв’язки", "view": "people"},
                {"label": "Зібрати сцени", "view": "scenes"},
                {"label": "Читати монтажний драфт", "view": "script"},
            ],
        },
        {
            "id": "producer", "label": "Продюсер", "headline": "Від задуму до здійсненного виробництва",
            "summary": "Бачте стан корпусу, доступ до героїв і місць, права, людські рішення та конкретні блокери виробництва.",
            "actions": [
                {"label": "Перевірити стан і прогалини", "view": "sources"},
                {"label": "Оцінити місця й доступ", "view": "map"},
                {"label": "Перевірити матеріали й права", "view": "visuals"},
                {"label": "Оцінити монтажну структуру", "view": "script"},
            ],
        },
        {
            "id": "director", "label": "Режисер", "headline": "Від світу до спостережуваного кіно",
            "summary": "Шукайте людей у зміні, простори дії, матеріальні деталі, звук і способи показати невизначеність чесно.",
            "actions": [
                {"label": "Пройти картою світу", "view": "map"},
                {"label": "Побачити людей у мережі", "view": "people"},
                {"label": "Переглянути кіноматеріал", "view": "scenes"},
                {"label": "Зібрати візуальну мову", "view": "visuals"},
            ],
        },
    ]
    return {
        "schema_version": "storypoledoc.operator-cockpit/1.0",
        "roles": roles,
        "status": {
            "authoring": "Авторський драфт зібрано" if sequences else "Драфт ще не зібрано",
            "evidence": "Змістові опори пройдено" if gates.get("content_pass") else "Є доказові прогалини",
            "production": "Можна передавати у виробництво" if gates.get("script_ready") else "Виробниче очищення не завершено",
            "rights": "Права зафіксовано" if gates.get("rights_ethics_pass") else "Права або етика очікують рішення",
            "human_review": "Людські перегляди пройдено" if gates.get("human_review_pass") else "Людські перегляди очікуються",
        },
        "counts": {
            "story_paths": len(studio.get("story_paths", [])),
            "characters": len(people),
            "relations": len(relations),
            "places": len(studio.get("world_atlas", {}).get("places", [])),
            "scene_ideas": len(studio.get("scene_ideas", [])),
            "visual_ideas": len(studio.get("visual_atlas", [])),
            "sources": counts.get("sources", 0),
            "exact_spans": sum(item.get("exact_span_count", 0) for item in studio.get("source_library", [])),
            "screenplay_scenes": counts.get("screenplay_scenes", 0),
            "open_rights": rights_open,
            "errors": counts.get("errors", 0),
            "warnings": counts.get("warnings", 0),
        },
        "character_focus": character_focus,
        "next_decisions": next_decisions[:6],
        "boundary_note": "Статус описує поточний корпус. Кількість записів не дорівнює істині, а авторський драфт не дорівнює виробничому clearance.",
    }


def build_world_model_api(bundle: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    """Build a fail-closed, static read API for documentary story construction."""
    events = sorted(bundle["events"], key=lambda event: (time_key(event.get("valid_time", {}).get("start")), str(event.get("event_id"))))
    assessments = {str(event.get("event_id")): support_assessment(event, bundle) for event in events}
    supported_events = [event for event in events if assessments[str(event.get("event_id"))]["agent_supported"]]
    schema_v2 = str(bundle["config"].get("schema_version", "")).startswith("2.")
    production_ready = schema_v2 and report["gates"]["script_ready"]
    candidate = checkpoint_projection(bundle, events, "candidate", assessments)
    agent_supported = checkpoint_projection(
        bundle, supported_events, "agent_supported", assessments,
        ["NO_AGENT_SUPPORTED_EVENTS"] if events and not supported_events else [],
    )
    production = checkpoint_projection(
        bundle, supported_events if production_ready else [], "production_validated", assessments,
        [] if production_ready else ["SCHEMA_V2_AND_CONTENT_HUMAN_REVIEW_REQUIRED"],
    )
    issue_by_record: dict[str, list[dict[str, Any]]] = {}
    for issue in report["issues"]:
        issue_by_record.setdefault(str(issue.get("record_id")), []).append(issue)

    atoms = []
    for event in events:
        event_id = str(event.get("event_id"))
        assessment = assessments[event_id]
        for index, effect in enumerate(event.get("effects", []), 1):
            op = effect.get("op")
            target = (
                f'entity:{effect.get("entity_id")}{effect.get("path", "")}' if op in {"set", "add", "remove"}
                else f'custody:{effect.get("asset_id")}#{effect.get("portion_id") or "whole"}' if op == "transfer"
                else f'knowledge:{effect.get("knower_id")}:{effect.get("fact_id")}' if op == "know"
                else f'relation:{effect.get("relation_id")}' if op == "relate"
                else f'effect:{event_id}:{index}'
            )
            atoms.append({
                "state_atom_id": f"STATE-{event_id}-{index:02d}",
                "target": target,
                "operation": op,
                "value": effect.get("value") if op in {"set", "add", "remove"} else effect.get("to") if op == "transfer" else effect.get("status"),
                "valid_time": event.get("valid_time"),
                "recorded_at": event.get("recorded_at"),
                "derived_from_event_id": event_id,
                "evidence_ids": [ref["evidence_id"] for ref in assessment["evidence"]],
                "source_ids": list(dict.fromkeys(ref.get("source_id") for ref in assessment["evidence"] if ref.get("source_id"))),
                "support_status": assessment["status"],
                "blocking_issues": assessment["blockers"] + [issue["code"] for issue in issue_by_record.get(event_id, [])],
                "scope": event.get("scope"),
                "forbidden_inferences": event.get("forbidden_inferences", []) + ([] if assessment["agent_supported"] else ["Не подавати як перевірений факт."]),
            })

    candidate_state = candidate["current_state"]
    supported_state = agent_supported["current_state"]
    entity_dossiers = []
    for entity in bundle["entities"]:
        entity_id = entity.get("entity_id")
        appearances = []
        for event in events:
            roles = [field[:-4] for field in ("actor_ids", "subject_ids", "object_ids", "place_ids") if entity_id in event.get(field, [])]
            effects = [atom for atom in atoms if atom["derived_from_event_id"] == event.get("event_id") and (f":{entity_id}" in atom["target"] or atom["target"].startswith(f"entity:{entity_id}"))]
            if roles or effects:
                appearances.append({"event_id": event.get("event_id"), "valid_time": event.get("valid_time"), "roles": roles, "state_atom_ids": [atom["state_atom_id"] for atom in effects], "support_status": assessments[str(event.get("event_id"))]["status"]})
        entity_dossiers.append({
            **entity,
            "candidate_current_state": candidate_state.get("entities", {}).get(entity_id),
            "agent_supported_current_state": supported_state.get("entities", {}).get(entity_id),
            "appearances": appearances,
            "custody_history": [atom for atom in atoms if atom["target"].startswith("custody:") and any(entity_id == value for value in (next((effect for event in events if event.get("event_id") == atom["derived_from_event_id"] for effect in event.get("effects", []) if effect.get("op") == "transfer" and f'custody:{effect.get("asset_id")}#{effect.get("portion_id") or "whole"}' == atom["target"]), {}).get("asset_id"), atom.get("value")))],
            "knowledge_state": supported_state.get("knowledge", {}).get(entity_id, {}),
            "relations": [relation for relation in supported_state.get("relations", {}).values() if entity_id in {relation.get("from_id"), relation.get("to_id")}],
            "unknown_notice": "Відсутність knowledge/relation/custody запису означає 'не змодельовано', а не відсутність у світі.",
        })

    event_records = []
    for event in events:
        assessment = assessments[str(event.get("event_id"))]
        event_records.append({
            **event,
            "support": assessment,
            "order_uncertain_within_interval": event_order_uncertain(event, events),
            "validation_issues": issue_by_record.get(str(event.get("event_id")), []),
        })

    claim_records = []
    for claim in bundle["claims"]:
        versions = []
        for version in claim.get("versions", []):
            versions.append({**version, "support": support_assessment(version, bundle)})
        claim_records.append({**claim, "versions": versions})

    branches = []
    for simulation in bundle["simulations"]:
        branches.append({
            "branch_id": simulation.get("branch_id"), "simulation_id": simulation.get("simulation_id"),
            "canonical": False, "status": simulation.get("status"),
            "base_event_id": simulation.get("diverges_from_event_id"),
            "question": simulation.get("question"), "assumptions": simulation.get("assumptions", []),
            "checkpoints": [{
                "checkpoint_id": f'{simulation.get("simulation_id")}-{phase.get("phase_id")}',
                "phase_id": phase.get("phase_id"), "time": phase.get("time"),
                "world_state": phase.get("world_state"), "decision_gate": phase.get("decision"),
                "physical_state": phase.get("physical_state"),
                "knowledge_state": phase.get("knowledge_state"),
                "public_state": phase.get("public_state"),
                "institution_state": phase.get("institution_state"),
                "uncertainties": phase.get("uncertainties", []),
                "evidence_strength": phase.get("evidence_strength", "guidance_based_conditional"),
                "source_ids": phase.get("evidence_basis", []),
                "epistemic_status": "conditional_model",
            } for phase in simulation.get("outputs", [])],
            "disclosure": "CONDITIONAL MODEL · NOT A PREDICTION",
        })

    annotated_screenplay = annotate_screenplay(bundle)
    script_scenes = screenplay_scenes(annotated_screenplay)
    story_studio = compile_story_studio(bundle, annotated_screenplay, branches)
    story_studio["operator_cockpit"] = compile_operator_cockpit(
        bundle, report, story_studio, annotated_screenplay,
    )
    indices: dict[str, dict[str, list[str]]] = {
        "record_to_evidence": {}, "evidence_to_records": {}, "source_to_records": {},
        "record_to_scenes": {}, "record_to_blocks": {}, "scene_to_records": {},
        "use_to_scenes": {}, "use_to_blocks": {},
    }

    def add_index(name: str, key: Any, value: Any) -> None:
        if key and value:
            values = indices[name].setdefault(str(key), [])
            if str(value) not in values:
                values.append(str(value))

    for event in event_records:
        for ref in event["support"]["evidence"]:
            add_index("record_to_evidence", event["event_id"], ref["evidence_id"])
            add_index("evidence_to_records", ref["evidence_id"], event["event_id"])
            add_index("source_to_records", ref.get("source_id"), event["event_id"])
    for claim in claim_records:
        for version in claim.get("versions", []):
            for ref in version["support"]["evidence"]:
                add_index("record_to_evidence", version.get("version_id"), ref["evidence_id"])
                add_index("record_to_evidence", claim.get("claim_id"), ref["evidence_id"])
                add_index("evidence_to_records", ref["evidence_id"], version.get("version_id"))
                add_index("evidence_to_records", ref["evidence_id"], claim.get("claim_id"))
                add_index("source_to_records", ref.get("source_id"), version.get("version_id"))
                add_index("source_to_records", ref.get("source_id"), claim.get("claim_id"))
    for scene in script_scenes:
        scene_id = scene.get("scene_id")
        scene_records = scene.get("record_refs", []) + scene.get("claim_refs", []) + scene.get("interpretation_refs", []) + scene.get("simulation_refs", [])
        for block in scene.get("blocks", []):
            block_id = block.get("block_id")
            block_records = block.get("trace", {}).get("refs", {})
            block_records_flat = [record_id for values in block_records.values() for record_id in values]
            for record_id in block_records_flat:
                add_index("record_to_scenes", record_id, scene_id)
                add_index("record_to_blocks", record_id, block_id)
                add_index("scene_to_records", scene_id, record_id)
            for use in block.get("trace", {}).get("screen_uses", []):
                add_index("use_to_scenes", use.get("use_id"), scene_id)
                add_index("use_to_blocks", use.get("use_id"), block_id)
        for record_id in scene_records:
            add_index("record_to_scenes", record_id, scene_id)
            add_index("scene_to_records", scene_id, record_id)
        for use_id in scene.get("screen_use_ids", []):
            add_index("use_to_scenes", use_id, scene_id)

    evidence_catalog: dict[str, dict[str, Any]] = {}
    for record in event_records:
        for ref in record["support"]["evidence"]:
            evidence_catalog[ref["evidence_id"]] = ref
    for claim in claim_records:
        for version in claim.get("versions", []):
            for ref in version["support"]["evidence"]:
                evidence_catalog[ref["evidence_id"]] = ref

    error_groups: dict[str, list[str]] = {}
    for issue in report["issues"]:
        if issue["severity"] == "error":
            error_groups.setdefault(issue["code"], []).append(issue["record_id"])

    return {
        "schema_version": "storypoledoc.world-api/1.1",
        "case_id": report["case_id"],
        "title": bundle["config"].get("title"),
        "engine_version": ENGINE_VERSION,
        "input_hash": report["input_hash"],
        "review_target_hash": report["review_target_hash"],
        "generated_from": "canonical case JSON; this file is derived and must not be edited by hand",
        "default_trust_view": "agent_supported",
        "trust_contract": {
            "candidate": "Усі fact-records, включно з непідтвердженими; лише для дослідження прогалин.",
            "agent_supported": "Лише записи з джерелом, локатором, цитатою та agent-verified trace; legacy compatibility records мають окремий status і не мають v2 artifact guarantee.",
            "production_validated": "Schema v2 agent-supported records лише після content + human review; не означає clearance екранних матеріалів.",
        },
        "gates": report["gates"],
        "completeness": {
            "candidate_events": len(events), "agent_supported_events": len(supported_events),
            "production_validated_events": len(production["transitions"]),
            "entities": len(bundle["entities"]), "claims": len(bundle["claims"]),
            "places": len(bundle.get("places", [])), "place_routes": len(bundle.get("place_routes", [])),
            "artworks": len(bundle.get("artworks", [])), "world_relations": len(bundle.get("world_relations", [])),
            "screenplay_scenes": len(script_scenes),
            "screenplay_blocks": sum(len(scene.get("blocks", [])) for scene in script_scenes),
        },
        "clocks": {
            "world": {"field": "valid_time", "question": "Що сталося у світі до T?"},
            "research": {"field": "recorded_at", "question": "Що було внесено у дослідження до D?"},
            "epistemic": {"fields": ["source_available_from", "knowledge effects"], "question": "Що конкретна аудиторія могла знати?", "absence_rule": "not_modelled != did_not_know"},
            "screen": {"field": "screen_order", "question": "Коли глядач дізнається це у фільмі?"},
        },
        "world_views": {"candidate": candidate, "agent_supported": agent_supported, "production_validated": production},
        "state_atoms": atoms,
        "entities": entity_dossiers,
        "events": event_records,
        "claims": claim_records,
        "interpretations": bundle["interpretations"],
        "simulation_branches": branches,
        "narrative": {"threads": bundle["threads"], "scenes": bundle["scenes"]},
        "screenplay": annotated_screenplay,
        "story_studio": story_studio,
        "world_atlas": story_studio.get("world_atlas", {}),
        "evidence": list(evidence_catalog.values()),
        "sources": bundle["sources"],
        "rights": bundle["screen_uses"],
        "qa": bundle["qa_items"],
        "indices": indices,
        "gaps": {
            "error_groups": {code: sorted(set(records)) for code, records in sorted(error_groups.items())},
            "issues": report["issues"],
            "global_unknowns": bundle["config"].get("known_unknowns", []),
            "notice": "Відсутність запису є прогалиною корпусу, доки не доведено інше.",
        },
        "method_basis": {
            "narrative_world_model": {
                "reference": "Saifullah et al. 2026, arXiv:2607.05577v1, CC BY 4.0",
                "adopted": ["causal cutoff", "typed temporal state", "event order vs reveal order", "query-conditioned evidence packets", "multi-hop QA"],
                "not_claimed": ["external validation of StorypoleDoc", "validated documentary generation", "reproduction of proprietary backend/private corpus"],
            }
        },
    }


def world_model_query(model: dict[str, Any], *, trust_view: str = "agent_supported", at: str | None = None) -> dict[str, Any]:
    if trust_view not in model.get("world_views", {}):
        raise ValueError(f"Unknown trust view: {trust_view}")
    view = model["world_views"][trust_view]
    checkpoints = view.get("checkpoints", [])
    selected = checkpoints[0] if checkpoints else None
    for checkpoint in checkpoints:
        if checkpoint.get("valid_time") is None:
            selected = checkpoint
        elif at is None or time_key(checkpoint.get("valid_time"))[:3] <= cutoff_key(at)[:3]:
            selected = checkpoint
    return {
        "case_id": model.get("case_id"), "input_hash": model.get("input_hash"),
        "trust_view": trust_view, "at": at, "blocked_by": view.get("blocked_by", []),
        "checkpoint": selected,
        "notice": model.get("trust_contract", {}).get(trust_view),
    }


def trace_world_model(model: dict[str, Any], record_id: str) -> dict[str, Any]:
    indices = model.get("indices", {})
    evidence_ids = indices.get("record_to_evidence", {}).get(record_id, [])
    evidence_by_id = {item.get("evidence_id"): item for item in model.get("evidence", [])}
    records = [item for group in (model.get("events", []), model.get("claims", []), model.get("interpretations", []), model.get("simulation_branches", [])) for item in group if record_id in {item.get("event_id"), item.get("claim_id"), item.get("interpretation_id"), item.get("simulation_id")}]
    return {
        "case_id": model.get("case_id"), "record_id": record_id,
        "records": records,
        "evidence": [evidence_by_id[evidence_id] for evidence_id in evidence_ids if evidence_id in evidence_by_id],
        "scenes": indices.get("record_to_scenes", {}).get(record_id, []),
        "blocks": indices.get("record_to_blocks", {}).get(record_id, []),
        "found": bool(records or evidence_ids or indices.get("record_to_blocks", {}).get(record_id)),
    }


QUERY_STOPWORDS = {
    "і", "й", "та", "у", "в", "на", "до", "що", "як", "який", "яка", "які", "це", "чи", "з", "із", "за", "для",
    "the", "a", "an", "of", "to", "in", "on", "and", "or", "is", "was", "were", "what", "how", "who", "when",
}


def query_tokens(value: Any) -> set[str]:
    return {
        token for token in re.findall(r"[0-9A-Za-zА-Яа-яІіЇїЄєҐґ_-]{2,}", str(value).lower())
        if token not in QUERY_STOPWORDS
    }


def query_evidence_assessment(ref: dict[str, Any], bundle: dict[str, Any]) -> dict[str, Any]:
    """Fail closed when a retrieved citation is not a usable evidence span.

    Retrieval relevance and evidence validity are deliberately separate. A
    bibliographic match may remain visible as an excluded lead, but it cannot
    turn an abstention into an evidence packet.
    """
    source_by_id = {source.get("source_id"): source for source in bundle["sources"]}
    source = source_by_id.get(ref.get("source_id"))
    blockers: list[str] = []
    if source is None:
        blockers.append("SOURCE_UNKNOWN")
    elif VERIFICATION_ORDER.get(source.get("verification_status", "unverified"), 0) < VERIFICATION_ORDER["content_verified"]:
        blockers.append("SOURCE_CONTENT_UNVERIFIED")
    if not locator_text(ref.get("locator")):
        blockers.append("LOCATOR_MISSING")
    if not str(ref.get("quote", "")).strip():
        blockers.append("QUOTE_MISSING")
    if VERIFICATION_ORDER.get(ref.get("verification", "unverified"), 0) < VERIFICATION_ORDER["agent_verified"]:
        blockers.append("QUOTE_NOT_AGENT_VERIFIED")
    if str(bundle["config"].get("schema_version", "")).startswith("2."):
        if ref.get("alignment") in {None, "pending", "unsupported"}:
            blockers.append("SEMANTIC_ALIGNMENT_PENDING")
        if VERIFICATION_ORDER.get(ref.get("semantic_review", "unverified"), 0) < VERIFICATION_ORDER["agent_verified"]:
            blockers.append("SEMANTIC_REVIEW_PENDING")
    return {
        "eligible": not blockers,
        "blockers": list(dict.fromkeys(blockers)),
        "notice": "Придатність span не є автоматичним висновком про істинність твердження.",
    }


def query_evidence_packet(
    bundle: dict[str, Any], question: str, *, mode: str = "world", at: str | None = None,
    audience: str | None = None, limit: int = 12,
) -> dict[str, Any]:
    """Build a bounded, query-conditioned packet. It retrieves evidence; it does not invent an answer."""
    allowed_events = {event.get("event_id") for event in bundle["events"] if event.get("record_type", "fact") == "fact"}
    if at:
        allowed_events = set(replay_bundle(bundle, mode, at, audience).get("included_event_ids", []))
    restricted = at is not None

    def research_record_available(record: dict[str, Any]) -> bool:
        recorded_at = record.get("recorded_at")
        return bool(at and valid_time(recorded_at) and time_key(recorded_at)[:3] <= cutoff_key(at)[:3])

    eligible_claims = [
        claim for claim in bundle["claims"]
        if not restricted or mode == "world" or (mode == "research" and research_record_available(claim))
    ]
    eligible_interpretations = [
        item for item in bundle["interpretations"]
        if not restricted or mode == "world" or (mode == "research" and research_record_available(item))
    ]
    eligible_scenes = [
        item for item in bundle["scenes"]
        if not restricted or (mode == "research" and research_record_available(item))
    ]
    eligible_threads = [
        item for item in bundle["threads"]
        if not restricted or (mode == "research" and research_record_available(item))
    ]
    allowed_evidence_ids: set[str] = set()
    allowed_source_ids: set[str] = set()
    for event in bundle["events"]:
        if event.get("event_id") in allowed_events:
            for ref in evidence_refs_for(event, bundle):
                if ref.get("evidence_id"):
                    allowed_evidence_ids.add(str(ref["evidence_id"]))
                if ref.get("source_id"):
                    allowed_source_ids.add(str(ref["source_id"]))
    for claim in eligible_claims:
        for version in claim.get("versions", []):
            for ref in evidence_refs_for(version, bundle):
                if ref.get("evidence_id"):
                    allowed_evidence_ids.add(str(ref["evidence_id"]))
                if ref.get("source_id"):
                    allowed_source_ids.add(str(ref["source_id"]))
    entity_names = {entity.get("entity_id"): entity.get("name", "") for entity in bundle["entities"]}
    records: list[dict[str, Any]] = []

    for event in bundle["events"]:
        event_id = event.get("event_id")
        if event_id not in allowed_events:
            continue
        refs = evidence_refs_for(event, bundle)
        participant_text = " ".join(entity_names.get(pid, pid) for field in ("actor_ids", "subject_ids", "object_ids", "place_ids") for pid in event.get(field, []))
        records.append({
            "id": event_id, "kind": "event", "label": event.get("summary", ""),
            "text": " ".join([event.get("summary", ""), event.get("event_type", ""), participant_text, " ".join(ref.get("quote", "") for ref in refs)]),
            "evidence": refs, "connections": [ref.get("evidence_id") for ref in refs if ref.get("evidence_id")] + [ref.get("source_id") for ref in refs if ref.get("source_id")],
            "time": event.get("valid_time", {}).get("start"),
        })
    for item in bundle["evidence_items"]:
        if restricted and str(item.get("evidence_id")) not in allowed_evidence_ids:
            continue
        records.append({
            "id": item.get("evidence_id"), "kind": "evidence", "label": item.get("quote", "")[:160],
            "text": " ".join([item.get("quote", ""), locator_text(item.get("locator")), item.get("source_id", "")]),
            "evidence": [{
                "evidence_id": item.get("evidence_id"), "source_id": item.get("source_id"),
                "locator": locator_text(item.get("locator")), "quote": item.get("quote", ""),
                "verification": item.get("verification", {}).get("quote_status", "unverified"),
            }],
            "connections": [item.get("source_id")] + [link.get("record_id") for link in item.get("links", [])],
        })
    for source in bundle["sources"]:
        if restricted and str(source.get("source_id")) not in allowed_source_ids:
            continue
        records.append({
            "id": source.get("source_id"), "kind": "source", "label": source.get("citation", ""),
            "text": " ".join([source.get("citation", ""), source.get("kind", ""), " ".join(source.get("quality_appraisal", {}).get("limitations", []))]),
            "evidence": [], "connections": [],
        })
    for claim in eligible_claims:
        for version in claim.get("versions", []):
            refs = evidence_refs_for(version, bundle)
            records.append({
                "id": version.get("version_id"), "kind": "claim", "label": version.get("text", ""),
                "text": " ".join([claim.get("question", ""), version.get("text", ""), " ".join(ref.get("quote", "") for ref in refs)]),
                "evidence": refs, "connections": [claim.get("claim_id")] + [ref.get("evidence_id") or ref.get("source_id") for ref in refs],
            })
    for interpretation in eligible_interpretations:
        records.append({
            "id": interpretation.get("interpretation_id"), "kind": "interpretation", "label": interpretation.get("thesis", ""),
            "text": " ".join([interpretation.get("thesis", ""), " ".join(interpretation.get("limitations", []))]),
            "evidence": [], "connections": interpretation.get("based_on_event_ids", []) + interpretation.get("based_on_claim_ids", []),
        })
    for scene in eligible_scenes:
        records.append({
            "id": scene.get("scene_id"), "kind": "scene", "label": scene.get("title", ""),
            "text": " ".join([scene.get("title", ""), scene.get("beat", ""), scene.get("narrative_function", ""), scene.get("visual_strategy", "")]),
            "evidence": [evidence_refs_for({"evidence_ids": scene.get("evidence_ids", []), "scene_id": scene.get("scene_id")}, bundle)],
            "connections": scene.get("record_refs", []) + scene.get("evidence_ids", []) + scene.get("thread_ids", []),
            "screen_order": scene.get("screen_order"),
        })
    for thread in eligible_threads:
        records.append({
            "id": thread.get("thread_id"), "kind": "thread", "label": thread.get("question", ""),
            "text": " ".join([thread.get("question", ""), thread.get("promise", ""), thread.get("payoff", "")]),
            "evidence": [], "connections": [thread.get("opened_by"), thread.get("resolved_by")],
        })

    query_set = query_tokens(question)
    normalized_question = question.strip().lower()
    by_id = {record["id"]: record for record in records if record.get("id")}
    ranked: list[tuple[int, dict[str, Any]]] = []
    for record in records:
        record_tokens = query_tokens(record.get("text", ""))
        overlap = query_set & record_tokens
        score = len(overlap) * 3
        if normalized_question and normalized_question in str(record.get("text", "")).lower():
            score += 12
        if str(record.get("id", "")).lower() in query_set:
            score += 6
        if score:
            ranked.append((score, record))
    ranked.sort(key=lambda item: (-item[0], str(item[1].get("id"))))
    anchor_count = max(1, min(5, limit // 2))
    anchors = [{**record, "score": score} for score, record in ranked[:anchor_count]]
    packet_records: list[dict[str, Any]] = []
    seen: set[str] = set()
    for anchor in anchors:
        if anchor["id"] not in seen:
            packet_records.append(anchor)
            seen.add(anchor["id"])
        for connected_id in anchor.get("connections", []):
            connected = by_id.get(connected_id)
            if connected and connected_id not in seen and len(packet_records) < limit:
                packet_records.append({**connected, "expanded_from": anchor["id"]})
                seen.add(connected_id)
    evidence_candidates: list[dict[str, Any]] = []
    evidence_seen: set[tuple[str, str, str]] = set()
    for record in packet_records:
        raw_evidence = record.get("evidence", [])
        if raw_evidence and isinstance(raw_evidence[0], list):
            raw_evidence = raw_evidence[0]
        for ref in raw_evidence:
            key = (str(ref.get("source_id")), str(ref.get("locator")), str(ref.get("quote")))
            if key not in evidence_seen:
                evidence_candidates.append(ref)
                evidence_seen.add(key)
    evidence_flat: list[dict[str, Any]] = []
    excluded_evidence: list[dict[str, Any]] = []
    for ref in evidence_candidates:
        assessment = query_evidence_assessment(ref, bundle)
        enriched = {**ref, "packet_eligibility": assessment}
        if assessment["eligible"]:
            evidence_flat.append(enriched)
        else:
            excluded_evidence.append(enriched)
    abstain = not bool(anchors) or not bool(evidence_flat)
    query_id = "QRY-" + stable_hash({"question": question, "mode": mode, "at": at, "audience": audience, "input": stable_hash(bundle["events"])})[:12]
    return {
        "query_id": query_id,
        "question": question, "mode": mode, "at": at, "audience": audience,
        "input_hash": stable_hash({"config": bundle["config"], "sources": bundle["sources"], "evidence_items": bundle["evidence_items"], "events": bundle["events"], "claims": bundle["claims"]}),
        "retrieval": {
            "method": "deterministic lexical ranking + one-hop typed expansion",
            "limit": limit,
            "query_tokens": sorted(query_set),
            "retrieved_evidence_count": len(evidence_candidates),
            "eligible_evidence_count": len(evidence_flat),
            "excluded_evidence_count": len(excluded_evidence),
        },
        "anchors": [{"id": item["id"], "kind": item["kind"], "score": item["score"]} for item in anchors],
        "records": packet_records,
        "evidence": evidence_flat,
        "excluded_evidence": excluded_evidence,
        "decision": "abstain" if abstain else "evidence_packet",
        "abstain_required": abstain,
        "notice": "Пакет є доказовим контекстом під питання, а не автоматичною відповіддю. Лише span із джерелом, локатором, цитатою та agent-verified trace знімає abstain; бібліографічні збіги лишаються excluded leads.",
    }


def query_packet_markdown(packet: dict[str, Any]) -> str:
    lines = [
        "# Query-conditioned evidence packet", "",
        f'- Question: {packet["question"]}', f'- Mode: `{packet["mode"]}`; cutoff: `{packet.get("at") or "none"}`; audience: `{packet.get("audience") or "none"}`',
        f'- Input hash: `{packet["input_hash"]}`', f'- Abstain required: **{"YES" if packet["abstain_required"] else "NO"}**', "",
        "> Це обмежений доказовий пакет. Він не є згенерованою відповіддю і не підвищує статус матеріалу.", "", "## Records", "",
    ]
    for record in packet["records"]:
        lines.append(f'- **{record.get("id")} · {record.get("kind")}** {record.get("label", "")}' + (f' — expanded from `{record.get("expanded_from")}`' if record.get("expanded_from") else ""))
    lines += ["", "## Evidence", ""]
    if not packet["evidence"]:
        lines.append("- GAP: придатного доказового фрагмента не знайдено.")
    for ref in packet["evidence"]:
        lines.append(f'- **{ref.get("source_id")} · {ref.get("locator")}** — “{ref.get("quote", "")}” (`{ref.get("verification", "unverified")}`)')
    if packet.get("excluded_evidence"):
        lines += ["", "## Excluded evidence leads", "", "> Ці збіги не можуть підтримувати відповідь, доки не закриті зазначені blockers.", ""]
        for ref in packet["excluded_evidence"]:
            blockers = ", ".join(ref.get("packet_eligibility", {}).get("blockers", [])) or "UNKNOWN"
            lines.append(f'- **{ref.get("source_id") or "unknown source"} · {ref.get("locator") or "no locator"}** — `{blockers}`')
    return "\n".join(lines) + "\n"


def mermaid_id(value: str) -> str:
    return "n_" + re.sub(r"[^A-Za-z0-9_]", "_", value)


def event_graph_mermaid(events: list[dict[str, Any]]) -> str:
    lines = ["flowchart LR", '  S0["State 0"]']
    for idx, event in enumerate(sorted(events, key=lambda e: (time_key(e.get("valid_time", {}).get("start")), str(e.get("event_id"))))):
        eid = mermaid_id(str(event.get("event_id")))
        label = str(event.get("summary", "")).replace('"', "'")[:80]
        lines.append(f'  {eid}["{event.get("event_id")} · {label}"]')
        lines.append(f'  S{idx} --> {eid} --> S{idx + 1}["State {idx + 1}"]')
    return "\n".join(lines) + "\n"


def relations_mermaid(graph: dict[str, Any]) -> str:
    lines = ["flowchart LR"]
    labels = {n["id"]: n.get("label") or n["id"] for n in graph["nodes"]}
    for node_id, label in labels.items():
        safe = str(label).replace('"', "'")[:70]
        lines.append(f'  {mermaid_id(str(node_id))}["{safe}"]')
    for edge in graph["edges"]:
        lines.append(f'  {mermaid_id(str(edge["from"]))} -- "{edge["relation"]}" --> {mermaid_id(str(edge["to"]))}')
    return "\n".join(lines) + "\n"


def validation_markdown(report: dict[str, Any]) -> str:
    gate = report["gates"]
    lines = [
        f'# Validation report — {report["case_id"]}', "",
        f'- Input hash: `{report["input_hash"]}`',
        f'- Review target hash: `{report["review_target_hash"]}`',
        f'- Mechanism-pass: **{"YES" if gate["mechanism_pass"] else "NO"}**',
        f'- Content-pass: **{"YES" if gate["content_pass"] else "NO"}**',
        f'- Question coverage: **{"YES" if gate["question_coverage_pass"] else "NO"}**',
        f'- Narrative trace: **{"YES" if gate["narrative_trace_pass"] else "NO"}**',
        f'- Screenplay block trace: **{"YES" if gate.get("screenplay_trace_pass") else "NO"}**',
        f'- World atlas trace: **{"YES" if gate.get("world_atlas_trace_pass") else "NO"}**',
        f'- Artworks trace: **{"YES" if gate.get("artworks_trace_pass") else "NO"}**',
        f'- QA: **{"YES" if gate["qa_pass"] else "NO"}**',
        f'- Rights & ethics: **{"YES" if gate["rights_ethics_pass"] else "NO"}**',
        f'- Human review: **{"YES" if gate["human_review_pass"] else "NO"}**',
        f'- SCRIPT-READY: **{"YES" if gate["script_ready"] else "NO"}**', "",
        "## Counts", "",
        "| Sources | Evidence spans | Events | Claims | Places | Routes | Artworks | Relations | Scenes | Script blocks | QA | Screen uses | Errors | Warnings |",
        "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        f'| {report["counts"]["sources"]} | {report["counts"]["evidence_items"]} | {report["counts"]["events"]} | {report["counts"]["claims"]} | {report["counts"].get("places", 0)} | {report["counts"].get("place_routes", 0)} | {report["counts"].get("artworks", 0)} | {report["counts"].get("world_relations", 0)} | {report["counts"]["scenes"]} | {report["counts"].get("screenplay_blocks", 0)} | {report["counts"]["qa_items"]} | {report["counts"]["screen_uses"]} | {report["counts"]["errors"]} | {report["counts"]["warnings"]} |',
        "", "## Issue groups", "",
    ]
    if not report["issues"]:
        lines.append("No issues.")
    else:
        groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for issue in report["issues"]:
            groups.setdefault((issue["severity"], issue["code"]), []).append(issue)
        lines.extend(["| Severity | Code | Count | Example records | Fix |", "|---|---|---:|---|---|"])
        for (severity, code), group in sorted(groups.items(), key=lambda item: (item[0][0] != "error", item[0][1])):
            records = ", ".join(dict.fromkeys(x["record_id"] for x in group))
            if len(records) > 90:
                records = records[:87] + "..."
            cells = [severity, code, len(group), records, group[0]["fix"]]
            lines.append("| " + " | ".join(str(x).replace("|", "\\|").replace("\n", " ") for x in cells) + " |")
        lines += ["", "Повний атомарний список збережено в `validation_report.json`."]
    return "\n".join(lines) + "\n"


def screenplay_packet(bundle: dict[str, Any], report: dict[str, Any], folded: dict[str, Any]) -> str:
    config = bundle["config"]
    events = sorted(bundle["events"], key=lambda e: (time_key(e.get("valid_time", {}).get("start")), str(e.get("event_id"))))
    sources = {s.get("source_id"): s for s in bundle["sources"]}
    lines = [
        f'# Script research packet — {config.get("title", config.get("case_id"))}', "",
        f'**SCRIPT-READY: {"YES" if report["gates"]["script_ready"] else "NO"}**', "",
        "> Цей пакет є основою для treatment. Якщо SCRIPT-READY = NO, будь-який факт із помилкою доказовості мусить мати маркер [НЕПЕРЕВІРЕНО].", "",
        "## 1. Дослідницькі питання", "",
    ]
    for q in config.get("questions", []):
        lines.append(f'- **{q.get("id")}** {q.get("text")} — подій: {report["question_coverage"].get(q.get("id"), 0)}; готовність: {q.get("done_when", "не задано")}')
    lines += ["", "## 2. Хронологічний хребет", "", "| Час | Подія | Рівень | Докази | Питання |", "|---|---|---|---|---|"]
    for event in events:
        refs = evidence_refs_for(event, bundle)
        verified = refs and all(r.get("quote") and r.get("locator") and VERIFICATION_ORDER.get(r.get("verification", "unverified"), 0) >= VERIFICATION_ORDER["agent_verified"] for r in refs)
        level = "FACT" if verified else "НЕПЕРЕВІРЕНО"
        srcs = "; ".join(f'{r.get("evidence_id") or "inline"} → {r.get("source_id", "?")} · {r.get("locator", "?")}' for r in refs) or "—"
        row = [event.get("valid_time", {}).get("start", "?"), event.get("summary", ""), level, srcs, ", ".join(event.get("question_ids", [])) or "—"]
        lines.append("| " + " | ".join(str(x).replace("|", "\\|").replace("\n", " ") for x in row) + " |")

    lines += ["", "### Evidence spans", ""]
    for event in events:
        for ref in evidence_refs_for(event, bundle):
            lines.append(f'- **{event.get("event_id")} ← {ref.get("evidence_id") or "inline"} ← {ref.get("source_id")} · {ref.get("locator")}** — “{ref.get("quote", "")}” (`{ref.get("verification", "unverified")}`)')

    lines += ["", "## 3. Стани й переходи", "", f'- Застосовано канонічних подій: {len(folded["transitions"])}.', f'- Сутностей у фінальному стані: {len(folded["final_state"]["entities"])}.', "- Custody на фінальному стані:"]
    if folded["final_state"]["custody"]:
        for asset, holder in folded["final_state"]["custody"].items():
            lines.append(f'  - `{asset}` → `{holder}`')
    else:
        lines.append("  - немає змодельованих передач")

    lines += ["", "## 4. Поле суперечок", ""]
    if not bundle["claims"]:
        lines.append("Claims не внесені.")
    for claim in bundle["claims"]:
        lines.append(f'### {claim.get("claim_id")} — {claim.get("question")}')
        lines.append(f'Статус: `{claim.get("status", "active")}`')
        for version in claim.get("versions", []):
            lines.append(f'- **{version.get("version_id")}** {version.get("text")}')
        if claim.get("resolution_path") or claim.get("resolution_rule"):
            lines.append(f'- Шлях розв’язання: {claim.get("resolution_path") or claim.get("resolution_rule")}')
        lines.append("")

    candidates = [e for e in events if e.get("dramaturgy") or e.get("event_type") in {"died", "rejected", "accepted", "transferred", "reframed", "discovered"}]
    lines += ["## 5. Сценарна партитура", ""]
    if bundle["scenes"]:
        lines += ["| № | Сцена | Режим | Story time | Trace | Екранні права |", "|---:|---|---|---|---|---|"]
        for scene in sorted(bundle["scenes"], key=lambda item: item.get("screen_order", 9999)):
            row = [scene.get("screen_order"), scene.get("title"), scene.get("mode"), scene.get("story_time", "—"), ", ".join(scene.get("record_refs", []) + scene.get("evidence_ids", [])), ", ".join(scene.get("screen_use_ids", [])) or "—"]
            lines.append("| " + " | ".join(str(x).replace("|", "\\|").replace("\n", " ") for x in row) + " |")
    elif not candidates:
        lines.append("Немає структурованих сцен. Заповніть `data/narrative.json`; самі події ще не задають порядок розкриття.")
    else:
        lines.append("Канонічний scene layer ще не заповнений; нижче лише кандидати з подій:")
        for event in candidates:
            d = event.get("dramaturgy", {})
            lines.append(f'- **{event.get("valid_time", {}).get("start")} · {event.get("event_id")}** {event.get("summary")}')
            lines.append(f'  - функція: {d.get("function", "кандидат на поворот")}; ставки: {d.get("stakes", "потрібна авторська розробка")}; візуальні активи: {", ".join(d.get("visual_assets", [])) or "не внесені"}')

    rights_unknown = [sid for sid, s in sources.items() if s.get("rights", {}).get("status") in {None, "unknown"}]
    unresolved_uses = [use.get("use_id") for use in bundle["screen_uses"] if use.get("status") not in {"cleared", "not_applicable"}]
    lines += ["", "## 6. Візуальні й правові обмеження", "", f'- Research sources із невідомим загальним статусом: {", ".join(rights_unknown) or "немає"}.', f'- Заплановані screen uses без clearance: {", ".join(unresolved_uses) or "немає"}.', "- Наявність джерела в дослідженні не означає дозвіл показувати його на екрані; production gate читає `data/rights.json`.", "- Реконструйований діалог позначати як реконструкцію; дослівним може бути лише перевірений transcript/лист."]

    lines += ["", "## 7. Перевірочні питання", ""]
    if not bundle["qa_items"]:
        lines.append("QA benchmark не внесений; багатокрокова відповідність матеріалу питанням не перевірена.")
    for item in bundle["qa_items"]:
        lines.append(f'- **{item.get("qa_id")} · {item.get("category", "unspecified")} · {item.get("min_hops", 1)} hop** {item.get("question")} — `{item.get("adjudication", {}).get("status", "pending")}`')

    error_codes = sorted({i["code"] for i in report["issues"] if i["severity"] == "error"})
    lines += ["", "## 8. Блокери сценарію", ""]
    if error_codes:
        lines.append("- " + "\n- ".join(error_codes))
    else:
        lines.append("Блокерів немає; потрібне авторське рішення щодо структури.")

    lines += ["", "## 9. Контракт із сценаристом", "", "1. Не перетворювати claim на факт без зміни його статусу й доказу.", "2. Не виводити мотив із послідовності подій без маркера [ІНТЕРПРЕТАЦІЯ].", "3. Не використовувати відсутність запису як доказ відсутності події.", "4. Кожну сцену прив'язати до scene_id → record_id → evidence_id → source_id.", "5. Порядок подій у світі та порядок розкриття на екрані зберігати окремо.", "6. Після зміни канонічних JSON перебудувати пакет; outputs руками не редагувати."]
    return "\n".join(lines) + "\n"


def scenario_packet(bundle: dict[str, Any]) -> str:
    """Render explicitly non-canonical forward and counterfactual branches."""
    lines = [
        f'# Scenario branches — {bundle["config"].get("title", bundle["config"].get("case_id"))}', "",
        "> Усі гілки в цьому файлі є **неканонічними моделями**, а не прогнозами чи встановленими подіями. Конкретні параметри інциденту мають надходити з вимірювань і офіційних рішень.", "",
    ]
    if not bundle["simulations"]:
        return "\n".join(lines + ["Сценарні гілки не внесені.", ""])
    for simulation in bundle["simulations"]:
        lines += [
            f'## {simulation.get("simulation_id")} · {simulation.get("branch_id")}', "",
            f'- Статус: `{simulation.get("status", "missing")}`',
            f'- Точка розходження: `{simulation.get("diverges_from_event_id", "missing")}`',
            f'- Питання: {simulation.get("question", "")}', "",
            "### Припущення", "",
        ]
        for assumption in simulation.get("assumptions", []):
            lines.append(f'- {assumption}')
        lines += ["", "### Хронологічні стани", "", "| Час | Стан світу | Decision gate | Evidence basis |", "|---|---|---|---|"]
        for phase in simulation.get("outputs", []):
            row = [phase.get("time", ""), phase.get("world_state", ""), phase.get("decision", ""), ", ".join(phase.get("evidence_basis", []))]
            lines.append("| " + " | ".join(str(x).replace("|", "\\|").replace("\n", " ") for x in row) + " |")
        lines.append("")
    return "\n".join(lines)


def screenplay_draft_markdown(model: dict[str, Any], report: dict[str, Any]) -> str:
    screenplay = model.get("screenplay", {})
    lines = [
        f'# {screenplay.get("title") or model.get("title") or "Документальний сценарій"}', "",
        f'**Draft:** `{screenplay.get("draft_id", "missing")}` · **status:** `{screenplay.get("status", "research_draft")}` · **target:** {screenplay.get("duration_target_min", "—")} хв', "",
        f'**Input hash:** `{model.get("input_hash")}`', "",
        f'> PRODUCTION-READY: **{"YES" if report["gates"]["script_ready"] else "NO"}**. Це provenance-first дослідницький драфт. Фактичні блоки можуть бути agent-supported, але людські source/domain/editorial/legal review та clearance не підміняються цим файлом.', "",
        "## Контракт читання", "",
        "- `[FACT]` — фактичне формулювання з event trace; дивіться статус evidence.",
        "- `[CLAIM]` — версія або суперечка, а не встановлена істина.",
        "- `[INTERPRETATION]` — авторський смисловий міст.",
        "- `[CONDITIONAL MODEL]` — неканонічна сценарна гілка, не прогноз.",
        "- `[PRODUCTION NOTE]` — завдання для зйомки/інтерв'ю, не репліка реальної людини.", "",
    ]
    if screenplay.get("logline"):
        lines += ["## Логлайн", "", screenplay["logline"], ""]
    for sequence in screenplay.get("sequences", []):
        lines += [f'## {sequence.get("act", "")}: {sequence.get("title", sequence.get("sequence_id"))}', ""]
        if sequence.get("dramatic_question"):
            lines += [f'**Драматичне питання:** {sequence["dramatic_question"]}', ""]
        for scene in sequence.get("scenes", []):
            label = scene.get("on_screen_label")
            order = scene.get("screen_order")
            order_label = f"{order:02d}" if isinstance(order, int) else "—"
            lines += [f'### {order_label}. {scene.get("scene_id")} — {scene.get("title")}', ""]
            lines.append(f'`STORY TIME: {scene.get("story_time", "—")}` · `MODE: {scene.get("mode", "documentary")}`' + (f' · `ON SCREEN: {label}`' if label else ""))
            if scene.get("dramatic_action"):
                lines += ["", f'*{scene["dramatic_action"]}*']
            lines.append("")
            for block in scene.get("blocks", []):
                certainty = block.get("certainty", "unknown")
                visible = {
                    "fact": "FACT", "claim": "CLAIM", "interpretation": "INTERPRETATION",
                    "simulation": "CONDITIONAL MODEL", "production_note": "PRODUCTION NOTE", "unknown": "UNKNOWN",
                }.get(certainty, certainty.upper())
                lines += [f'**{block.get("block_id")} · {block.get("type", "block").upper()} · [{visible}]**', "", block.get("text", ""), ""]
                trace = block.get("trace", {})
                refs = trace.get("refs", {})
                record_ids = [record_id for values in refs.values() for record_id in values]
                if record_ids:
                    lines.append(f'`RECORD TRACE: {" → ".join(record_ids)}`')
                profiles = [f'{record.get("record_id")}={record.get("status", "unknown")}' for record in trace.get("records", [])]
                if profiles:
                    lines.append(f'`SUPPORT PROFILE: {"; ".join(profiles)}`')
                evidence_bits: list[str] = []
                for record in trace.get("records", []):
                    for ref in record.get("evidence", []):
                        bit = f'{ref.get("evidence_id")} ← {ref.get("source_id")} · {ref.get("locator")} · {ref.get("verification", "unverified")}'
                        if bit not in evidence_bits:
                            evidence_bits.append(bit)
                for bit in evidence_bits:
                    lines.append(f'`EVIDENCE: {bit}`')
                if trace.get("source_ids") and not evidence_bits:
                    lines.append(f'`SOURCE BASIS: {", ".join(trace["source_ids"])}`')
                if trace.get("screen_uses"):
                    lines.append("`RIGHTS: " + "; ".join(f'{use.get("use_id")}={use.get("status")}' for use in trace["screen_uses"]) + "`")
                if block.get("forbidden_inferences"):
                    lines.append("`DO NOT INFER: " + "; ".join(block["forbidden_inferences"]) + "`")
                lines.append("")
    lines += ["## Джерельні нотатки", ""]
    used_sources = set()
    for scene in screenplay_scenes(screenplay):
        for block in scene.get("blocks", []):
            used_sources.update(block.get("trace", {}).get("source_ids", []))
    source_by_id = {source.get("source_id"): source for source in model.get("sources", [])}
    for source_id in sorted(used_sources):
        source = source_by_id.get(source_id, {})
        identifiers = source.get("identifiers", {})
        locator = identifiers.get("doi") or identifiers.get("url") or identifiers.get("archive") or identifiers.get("local_path") or "identifier missing"
        lines.append(f'- **{source_id}.** {source.get("citation", "Unknown source")} — `{locator}`; research rights: `{source.get("rights", {}).get("status", "unknown")}`.')
    lines += ["", "## Незакриті гейти", ""]
    blockers = [issue for issue in report["issues"] if issue["severity"] == "error"]
    if not blockers:
        lines.append("- Механічних блокерів немає; авторська й редакторська відповідальність лишається.")
    else:
        grouped: dict[str, list[str]] = {}
        for issue in blockers:
            grouped.setdefault(issue["code"], []).append(issue["record_id"])
        for code, records in sorted(grouped.items()):
            lines.append(f'- **{code}:** {", ".join(sorted(set(records)))}')
    return "\n".join(lines) + "\n"


def documentary_screenplay_markdown(model: dict[str, Any], report: dict[str, Any]) -> str:
    """Render the same traced screenplay as a readable author/production draft."""
    screenplay = model.get("screenplay", {})
    block_labels = {
        "scene_heading": "МІСЦЕ Й ЧАС", "visual": "КАДР", "voiceover": "ЗА КАДРОМ",
        "sync": "СИНХРОН", "interview": "ПИТАННЯ ДЛЯ ІНТЕРВ'Ю", "onscreen": "ТИТР",
        "sound": "ЗВУК", "transition": "ПЕРЕХІД", "production_note": "ВИРОБНИЦТВО",
    }
    certainty_labels = {
        "fact": "ФАКТ", "claim": "ВЕРСІЯ / СУПЕРЕЧНІСТЬ", "interpretation": "ІНТЕРПРЕТАЦІЯ",
        "simulation": "УМОВНА МОДЕЛЬ", "production_note": "ВИРОБНИЧА НОТАТКА", "unknown": "НЕ ВСТАНОВЛЕНО",
    }
    lines = [
        f'# {screenplay.get("title") or model.get("title") or "Документальний сценарій"}', "",
        f'**Робоча версія:** `{screenplay.get("draft_id", "missing")}` · **хронометраж:** {screenplay.get("duration_target_min", "—")} хв · **статус:** `{screenplay.get("status", "research_draft")}`', "",
        "> Це повний авторський драфт, а не picture-lock. Фактичні репліки мають агентне трасування; людський source/domain/editorial/legal review і clearance конкретних файлів залишаються обов'язковими.", "",
    ]
    if screenplay.get("central_question"):
        lines += ["## Драматичне питання", "", screenplay["central_question"], ""]
    if screenplay.get("logline"):
        lines += ["## Логлайн", "", screenplay["logline"], ""]
    if screenplay.get("story_promise"):
        lines += ["## Обіцянка глядачеві", "", screenplay["story_promise"], ""]
    lines += [
        "## Як читати драфт", "",
        "- `[ФАКТ]` — може звучати як факт лише після людського звірення прикріплених опор.",
        "- `[ВЕРСІЯ / СУПЕРЕЧНІСТЬ]` — потребує атрибуції або збереження кількох версій.",
        "- `[ІНТЕРПРЕТАЦІЯ]` — авторське або експертне читання, не прихований факт.",
        "- `[НЕ ВСТАНОВЛЕНО]` — межа знання; її не заповнює реконструкція.", "",
    ]
    for sequence in screenplay.get("sequences", []):
        tc = f'{sequence.get("timecode_start", "—")}–{sequence.get("timecode_end", "—")}'
        lines += [f'## {sequence.get("act", "")} · {tc} · {sequence.get("title", sequence.get("sequence_id"))}', ""]
        if sequence.get("dramatic_question"):
            lines += [f'**Питання послідовності:** {sequence["dramatic_question"]}', ""]
        if sequence.get("narrative_function"):
            lines += [f'**Драматична функція:** {sequence["narrative_function"]}', ""]
        if sequence.get("turning_point"):
            lines += [f'**Поворот:** {sequence["turning_point"]}', ""]
        for scene in sequence.get("scenes", []):
            scene_tc = f'{scene.get("timecode_start", "—")}–{scene.get("timecode_end", "—")}'
            lines += [f'### {scene_tc} · {scene.get("title", scene.get("scene_id"))}', ""]
            lines.append(f'`{scene.get("story_time", "—")}` · `{scene.get("duration_min", "—")} хв` · `{scene.get("mode", "documentary")}`')
            if scene.get("dramatic_action"):
                lines += ["", f'*{scene["dramatic_action"]}*']
            if scene.get("on_screen_label"):
                lines += ["", f'**ПОСТІЙНИЙ ТИТР:** {scene["on_screen_label"]}']
            lines.append("")
            for block in scene.get("blocks", []):
                label = block_labels.get(block.get("type"), "СЦЕНАРНИЙ БЛОК")
                certainty = certainty_labels.get(block.get("certainty"), "ПОТРІБНА ПЕРЕВІРКА")
                lines += [f'**{label} · [{certainty}]**', "", block.get("text", ""), ""]
                trace = block.get("trace", {})
                record_ids = list(dict.fromkeys(record_id for values in trace.get("refs", {}).values() for record_id in values))
                source_ids = list(dict.fromkeys(trace.get("source_ids", [])))
                if record_ids or source_ids:
                    trace_bits = []
                    if record_ids:
                        trace_bits.append("записи: " + ", ".join(record_ids))
                    if source_ids:
                        trace_bits.append("джерела: " + ", ".join(source_ids))
                    lines += [f'> Опори — {"; ".join(trace_bits)}.', ""]
                if trace.get("screen_uses"):
                    lines += ["> Права — " + "; ".join(f'{use.get("use_id")}: {use.get("status")}' for use in trace["screen_uses"]) + ".", ""]
                if block.get("forbidden_inferences"):
                    lines += ["> Не виводити — " + "; ".join(block["forbidden_inferences"]) + ".", ""]
    lines += ["## Стан перед записом і picture-lock", ""]
    lines.append(f'- Авторський драфт: **{"є" if screenplay.get("sequences") else "немає"}**.')
    lines.append(f'- Механічне трасування сценарію: **{"пройдено" if report["gates"].get("screenplay_trace_pass") else "не пройдено"}**.')
    lines.append(f'- Людський перегляд: **{"пройдено" if report["gates"].get("human_review_pass") else "очікує"}**.')
    lines.append(f'- Права й етика: **{"пройдено" if report["gates"].get("rights_ethics_pass") else "очікують"}**.')
    lines.append(f'- Виробниче очищення: **{"пройдено" if report["gates"].get("script_ready") else "не пройдено"}**.')
    return "\n".join(lines) + "\n"


def world_api_readme(model: dict[str, Any]) -> str:
    return f"""# StorypoleDoc World Model API — {model.get('case_id')}

Це статичний file API, згенерований з канонічних JSON-входів. Не редагуйте файли в `outputs/api/` вручну: після зміни входів виконайте `storypoledoc build`.

## Trust views

- `candidate` — усі записані fact-records; неперевірені записи лишаються кандидатами.
- `agent_supported` — записи з джерелом, локатором, цитатою і agent-verified trace; legacy status не має v2 pinned-artifact guarantee.
- `production_validated` — лише schema v2 після content + human review. Екранні права перевіряються окремо.

За замовчуванням читач повинен використовувати `agent_supported`. Для кейсу з непройденим evidence gate цей view може бути порожнім — це правильний fail-closed результат.

## Resources

| Файл | Зміст |
|---|---|
| `index.json` | версія, hashes, gates, completeness, карта ресурсів |
| `world.json` | чотири годинники, checkpoints, transitions, state atoms, gaps |
| `entities.json` | entity dossiers з candidate/agent-supported станами |
| `events.json` | події, support assessment, before/after trace |
| `claims.json` | claims, конкурентні версії, falsifiers і evidence |
| `narrative.json` | threads, scene score, screenplay blocks і simulation branches |
| `provenance.json` | sources, normalized evidence, indices для trace |
| `rights.json` | конкретні screen uses; attribution не дорівнює clearance |
| `qa.json` | single-hop, multi-hop та abstention benchmark |
| `world_model.json` | агрегований документ з усіма ресурсами |
| `WORLD_MODEL_REPORT.md` | детальний людський звіт про події, atoms, сутності, claims, branches і gaps |

## Логічні endpoints

Це не HTTP-сервер, але структура відповідає таким read-запитам:

```text
stateAt(trust_view, at)
stateBefore(event_id)
stateAfter(event_id)
diff(before_checkpoint, after_checkpoint)
trace(record_id)
uses(record_id | scene_id | block_id)
ready(block_id)
```

CLI:

```bash
./storypoledoc world cases/{model.get('case_id')} --trust-view agent_supported --at 2019
./storypoledoc trace cases/{model.get('case_id')} E010
```

## Непорушні межі

1. `simulation_branches[*].canonical` завжди `false`.
2. `not_modelled` не перетворюється на `false` або `did_not_know`.
3. Зміна канонічного input hash інвалідовує derived API і попередній review hash.
4. World order (`valid_time`) і reveal order (`screen_order`) не змішуються.
5. NWM (arXiv:2607.05577) є методологічною опорою для causal/query/state design, але не сертифікацією цього кейсу.
"""


def world_model_report_markdown(model: dict[str, Any]) -> str:
    def compact(value: Any, limit: int = 220) -> str:
        text = json.dumps(value, ensure_ascii=False, sort_keys=True)
        return text if len(text) <= limit else text[:limit - 1] + "…"

    lines = [
        f'# World Model Report — {model.get("title") or model.get("case_id")}', "",
        f'- Case: `{model.get("case_id")}`',
        f'- Schema: `{model.get("schema_version")}` · engine `{model.get("engine_version")}`',
        f'- Input hash: `{model.get("input_hash")}`',
        f'- Default trust view: `{model.get("default_trust_view")}`',
        f'- SCRIPT-READY: **{"YES" if model.get("gates", {}).get("script_ready") else "NO"}**', "",
        "> Цей звіт описує модель і статус доказів. `candidate` не є історично валідованою реальністю; `agent_supported_legacy` не має v2 pinned-artifact guarantee; порожній view є допустимим fail-closed результатом.", "",
        "## 1. Trust views", "",
        "| View | Events | Final event | Blocked by |",
        "|---|---:|---|---|",
    ]
    for name in ("candidate", "agent_supported", "production_validated"):
        view = model.get("world_views", {}).get(name, {})
        history = view.get("current_state", {}).get("event_history", [])
        lines.append(f'| `{name}` | {view.get("event_count", 0)} | {history[-1] if history else "—"} | {", ".join(view.get("blocked_by", [])) or "—"} |')

    transition_by_event = {transition.get("event_id"): transition for transition in model.get("world_views", {}).get("candidate", {}).get("transitions", [])}
    lines += ["", "## 2. Event-state ledger", "", "| Time | Event | Evidence status | State changes | Summary |", "|---|---|---|---:|---|"]
    for event in model.get("events", []):
        transition = transition_by_event.get(event.get("event_id"), {})
        row = [
            event.get("valid_time", {}).get("start", "—"), event.get("event_id"),
            event.get("support", {}).get("status", "unknown"), len(transition.get("changed_paths", [])),
            event.get("summary", ""),
        ]
        lines.append("| " + " | ".join(str(value).replace("|", "\\|").replace("\n", " ") for value in row) + " |")
        if event.get("order_uncertain_within_interval"):
            lines.append(f'| ↳ | `{event.get("event_id")}` | order uncertain | — | Точний порядок у межах часової точності не встановлено. |')
        blockers = event.get("support", {}).get("blockers", [])
        if blockers:
            lines.append(f'| ↳ | `{event.get("event_id")}` | blocked | — | {", ".join(blockers)} |')

    lines += ["", "## 3. State atoms", ""]
    if not model.get("state_atoms"):
        lines.append("Детермінованих effects немає.")
    for atom in model.get("state_atoms", []):
        lines += [
            f'### {atom.get("state_atom_id")} · {atom.get("target")}', "",
            f'- Operation/value: `{atom.get("operation")}` → `{compact(atom.get("value"))}`',
            f'- Valid time: `{compact(atom.get("valid_time"))}`; recorded: `{atom.get("recorded_at") or "missing"}`',
            f'- Derived from: `{atom.get("derived_from_event_id")}`; status: `{atom.get("support_status")}`',
            f'- Evidence: {", ".join(atom.get("evidence_ids", [])) or "none"}',
            f'- Blockers: {", ".join(atom.get("blocking_issues", [])) or "none"}', "",
        ]

    lines += ["## 4. Entity dossiers", ""]
    for entity in model.get("entities", []):
        candidate = entity.get("candidate_current_state", {})
        supported = entity.get("agent_supported_current_state", {})
        lines += [
            f'### {entity.get("entity_id")} — {entity.get("name")}', "",
            f'- Type: `{entity.get("entity_type")}`',
            f'- Candidate attributes: `{compact(candidate.get("attributes", {}))}`',
            f'- Agent-supported attributes: `{compact(supported.get("attributes", {}))}`',
            f'- Event appearances: {", ".join(item.get("event_id") for item in entity.get("appearances", [])) or "none"}',
            f'- Custody atoms: {", ".join(item.get("state_atom_id") for item in entity.get("custody_history", [])) or "none"}',
            f'- Knowledge: `{compact(entity.get("knowledge_state", {}))}`',
            f'- Relations: `{compact(entity.get("relations", []))}`',
            f'- Boundary: {entity.get("unknown_notice")}', "",
        ]

    lines += ["## 5. Claims and versions", ""]
    if not model.get("claims"):
        lines.append("Claims не внесені.")
    for claim in model.get("claims", []):
        lines += [f'### {claim.get("claim_id")} — {claim.get("question")}', "", f'- Status: `{claim.get("status")}`']
        for version in claim.get("versions", []):
            lines.append(f'- **{version.get("version_id")} · {version.get("support", {}).get("status")}** — {version.get("text")}')
        lines += [f'- Resolution rule: {claim.get("resolution_rule") or claim.get("resolution_path") or "not specified"}', ""]

    lines += ["## 6. Noncanonical branches", ""]
    if not model.get("simulation_branches"):
        lines.append("Симуляційних гілок немає.")
    for branch in model.get("simulation_branches", []):
        lines += [f'### {branch.get("simulation_id")} · {branch.get("branch_id")}', "", f'- Canonical: `{branch.get("canonical")}`; disclosure: `{branch.get("disclosure")}`', f'- Base event: `{branch.get("base_event_id")}`', f'- Question: {branch.get("question")}', ""]
        for checkpoint in branch.get("checkpoints", []):
            lines.append(f'- **{checkpoint.get("time")} · {checkpoint.get("phase_id")}** — {checkpoint.get("world_state")} Decision: {checkpoint.get("decision_gate")} Sources: {", ".join(checkpoint.get("source_ids", []))}.')
        lines.append("")

    lines += ["## 7. Gaps and forbidden shortcuts", ""]
    groups = model.get("gaps", {}).get("error_groups", {})
    if not groups:
        lines.append("Механічних error groups немає.")
    for code, records in groups.items():
        lines.append(f'- **{code}** — {len(records)} records: {", ".join(records)}')
    lines += ["", "- Відсутність події в корпусі не доводить, що події не було.", "- Порожній knowledge state не доводить незнання.", "- Screen order не створює причинності.", "- Research citation не очищає screen use.", "- Симуляція не зливається з canonical checkpoints.", ""]
    return "\n".join(lines)


def screenplay_reader_html(model: dict[str, Any]) -> str:
    template_path = Path(__file__).with_name("screenplay_reader_template.html")
    if not template_path.exists():
        raise FileNotFoundError(f"Missing screenplay reader template: {template_path}")
    raw = json.dumps(model, ensure_ascii=False, sort_keys=True).replace("</", "<\\/")
    return (
        template_path.read_text(encoding="utf-8")
        .replace("{{TITLE}}", html.escape(str(model.get("title") or model.get("case_id")), quote=True))
        .replace("{{PAYLOAD_JSON}}", raw)
    )


def story_atlas_markdown(model: dict[str, Any]) -> str:
    """Render a human-readable writing atlas without exposing internal IDs as prose."""
    studio = model.get("story_studio", {})
    orientation = studio.get("orientation", {})
    lines = [
        f'# Story Atlas — {model.get("title") or model.get("case_id")}', "",
        "> Авторська панорама для development. Факти, інтерпретації й умовні моделі не зливаються; точний provenance лишається в Story Studio.", "",
        "## Головне питання", "", str(orientation.get("essential_question") or "Потребує формулювання."), "",
        "## Центральна напруга", "", str(orientation.get("central_tension") or "Потребує формулювання."), "",
        "## Обіцянка фільму", "", str(orientation.get("narrative_promise") or "Потребує формулювання."), "",
    ]
    if orientation.get("research_status"):
        lines += ["## Стан дослідження", "", str(orientation["research_status"]), ""]

    lines += ["## Можливі траєкторії", ""]
    for path in studio.get("story_paths", []):
        lines += [
            f'### {path.get("title", "Траєкторія")}', "",
            f'**Драматичне питання:** {path.get("dramatic_question", "—")}', "",
            str(path.get("premise") or ""), "",
            f'**Обіцянка:** {path.get("promise", "—")}', "",
        ]
        if path.get("stakes"):
            lines += ["**Ставки:**", *[f'- {item}' for item in path["stakes"]], ""]
        if path.get("turning_points"):
            lines += ["**Повороти:**", *[f'{index}. {item}' for index, item in enumerate(path["turning_points"], 1)], ""]
        lines += [f'**Можливий фінал-питання:** {path.get("ending_question", "—")}', "", f'**Візуальний підпис:** {path.get("visual_signature", "—")}', ""]

    lines += ["## Сили світу", ""]
    for force in studio.get("world_forces", []):
        lines += [f'### {force.get("name", "Сила")}', "", f'*{force.get("role", "Роль уточнюється")}*', "", str(force.get("pressure") or ""), ""]

    lines += ["## Люди, групи, установи й місця", ""]
    participant_groups: dict[str, list[dict[str, Any]]] = {}
    for participant in studio.get("participants", []):
        participant_groups.setdefault(str(participant.get("type_label") or "Учасники світу"), []).append(participant)
    for group, participants in participant_groups.items():
        lines += [f'### {group}', ""]
        for participant in participants:
            lines.append(f'- **{participant.get("name", "Учасник")}** — {participant.get("role_in_world", "Роль уточнюється")} Видимість у корпусі: {participant.get("event_count", 0)} подій.')
        lines.append("")

    lines += ["## Часові доріжки", ""]
    for lane in studio.get("timeline_lanes", []):
        suffix = " — умовна модель, не прогноз" if lane.get("conditional") else ""
        lines += [f'### {lane.get("title", "Часова доріжка")}{suffix}', "", str(lane.get("purpose") or ""), ""]
        for entry in lane.get("entries", []):
            lines.append(f'- **{entry.get("time") or "Час уточнюється"}:** {entry.get("label") or "Подія"}')
        lines.append("")

    lines += ["## Сцени для development", ""]
    for scene in studio.get("scene_ideas", []):
        lines += [
            f'### {scene.get("title", "Сцена")}', "",
            f'**Форма:** {scene.get("mode", "—")}  ',
            f'**Місце:** {scene.get("location", "—")}  ',
            f'**Дія:** {scene.get("action", "—")}', "",
            f'**Навіщо у фільмі:** {scene.get("story_function", "—")}', "",
            f'**Кадр:** {scene.get("visual", "—")}  ',
            f'**Звук:** {scene.get("sound", "—")}', "",
            f'**Доступ і межі:** {scene.get("acquisition", "Потрібно уточнити")}', "",
        ]
        if scene.get("questions"):
            lines += ["**Питання:**", *[f'- {item}' for item in scene["questions"]], ""]

    lines += ["## Візуальна й звукова мова", ""]
    current_family = None
    for visual in studio.get("visual_atlas", []):
        if visual.get("family") != current_family:
            current_family = visual.get("family")
            lines += [f'### {current_family or "Інше"}', ""]
        lines += [f'**{visual.get("title", "Візуальний хід")}** — {visual.get("cinematic_value", "")}', "", f'*Використання:* {visual.get("treatment", "—")}  ', f'*Стан:* {visual.get("material_status", "—")}', ""]

    room = studio.get("writing_room", {})
    lines += ["## Кімната сценариста", ""]
    for title, key in (("Можливі початки", "possible_openings"), ("Можливі фінали", "possible_endings"), ("Мотиви", "motifs"), ("Не стверджувати", "do_not_claim"), ("Дослідницький фронтир", "research_frontier")):
        if room.get(key):
            lines += [f'### {title}', "", *[f'- {item}' for item in room[key]], ""]

    lines += ["## Джерельний ландшафт", ""]
    for constellation in studio.get("source_constellations", []):
        lines += [f'### {constellation.get("title", "Група джерел")}', "", str(constellation.get("question") or ""), ""]
        for source in constellation.get("sources", []):
            lines.append(f'- **{source.get("kind_label", "Джерело")}** — {source.get("citation", "")}. Межа: {source.get("limits", "") or "потребує окремої оцінки"}')
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def visualization_html(bundle: dict[str, Any], report: dict[str, Any]) -> str:
    config = bundle["config"]
    template_path = Path(__file__).with_name("workbench_template.html")
    if not template_path.exists():
        raise FileNotFoundError(f"Missing workbench template: {template_path}")
    payload = {
        "config": config,
        "report": report,
        "sources": bundle["sources"],
        "evidence_items": bundle["evidence_items"],
        "entities": bundle["entities"],
        "events": [{**event, "resolved_evidence": evidence_refs_for(event, bundle)} for event in bundle["events"]],
        "claims": bundle["claims"],
        "interpretations": bundle["interpretations"],
        "simulations": bundle["simulations"],
        "threads": bundle["threads"],
        "scenes": bundle["scenes"],
        "qa_items": bundle["qa_items"],
        "screen_uses": bundle["screen_uses"],
        "world": fold_events(bundle)["final_state"],
        "graph": build_graph(bundle),
        "lineage": build_lineage(bundle),
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).replace("</", "<\\/")
    return (
        template_path.read_text(encoding="utf-8")
        .replace("{{TITLE}}", html.escape(str(config.get("title", config.get("case_id"))), quote=True))
        .replace("{{PAYLOAD_JSON}}", raw)
    )


def case_entry_html(model: dict[str, Any]) -> str:
    """Render a stable case-root door into the rebuildable Story Studio."""
    title = html.escape(str(model.get("title") or model.get("case_id") or "StorypoleDoc case"), quote=True)
    target = "outputs/screenplay/STORY_STUDIO.html"
    return f"""<!doctype html>
<html lang="uk">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <link rel="icon" href="data:,">
  <meta http-equiv="refresh" content="0;url={target}">
  <title>{title} — відкрити кейс</title>
  <style>
    body{{max-width:680px;margin:12vh auto;padding:24px;color:#17212b;background:#f4f6f8;font:16px/1.55 system-ui,sans-serif}}
    main{{background:#fff;border:1px solid #d9e0e6;border-radius:10px;padding:28px}}
    h1{{margin-top:0}}a{{color:#145ea8;font-weight:700;text-underline-offset:3px}}code{{font-size:.9em}}
  </style>
</head>
<body><main><p>Відкриваємо кабінет кейсу…</p><h1>{title}</h1><p>Якщо перехід не спрацював, <a href="{target}">відкрийте Story Studio</a>.</p><p><small>Цей файл є стабільним входом. Вміст кабінету перебудовує команда <code>storypoledoc build</code>.</small></p></main></body>
</html>
"""


def case_home_markdown(model: dict[str, Any]) -> str:
    cockpit = model.get("story_studio", {}).get("operator_cockpit", {})
    status = cockpit.get("status", {})
    return "\n".join([
        f'# {model.get("title") or model.get("case_id")} — кабінет кейсу', "",
        "## Відкрити", "",
        "[Відкрити Story Studio](OPEN_CASE.html)", "",
        "Почніть із **Кабінету**: оберіть погляд сценариста, продюсера або режисера, потім перейдіть до людей, зв’язків, траєкторій, сцен і джерел.", "",
        "## Поточний стан", "",
        f'- Авторська робота: {status.get("authoring", "стан не зібрано")}.',
        f'- Доказова база: {status.get("evidence", "стан не зібрано")}.',
        f'- Виробництво: {status.get("production", "стан не зібрано")}.', "",
        "## Межа", "",
        str(cockpit.get("boundary_note") or "Авторський драфт і виробниче очищення є різними станами."), "",
        "`outputs/` є похідним шаром; канонічні дані лежать у `data/`, а ізольовані агентні пропозиції — у `research/agent_packets/`.", "",
    ])


def build_case(case_dir: Path) -> dict[str, Any]:
    bundle = load_case(case_dir)
    report = validate_case(bundle)
    folded = fold_events(bundle)
    graph = build_graph(bundle)
    lineage = build_lineage(bundle)
    world_model = build_world_model_api(bundle, report)
    outputs = case_dir / "outputs"
    write_json(outputs / "validation_report.json", report)
    (outputs / "validation_report.md").write_text(validation_markdown(report), encoding="utf-8")
    write_json(outputs / "world_state.json", {"input_hash": report["input_hash"], **folded["final_state"]})
    write_json(outputs / "event_states.json", {"input_hash": report["input_hash"], "transitions": folded["transitions"]})
    write_json(outputs / "claim_state.json", {"claims": bundle["claims"]})
    write_json(outputs / "interpretation_state.json", {"interpretations": bundle["interpretations"]})
    write_json(outputs / "simulation_state.json", {"simulations": bundle["simulations"]})
    write_json(outputs / "narrative_state.json", {"threads": bundle["threads"], "scenes": bundle["scenes"]})
    write_json(outputs / "screenplay_state.json", {"screenplay": world_model["screenplay"]})
    write_json(outputs / "qa_state.json", {"items": bundle["qa_items"]})
    write_json(outputs / "rights_state.json", {"screen_uses": bundle["screen_uses"]})
    write_json(outputs / "control_state.json", {"case_id": report["case_id"], "engine_version": ENGINE_VERSION, "engine_hash": engine_hash(), "schema_version": report["schema_version"], "gates": report["gates"], "counts": report["counts"], "input_hash": report["input_hash"], "review_target_hash": report["review_target_hash"]})
    write_json(outputs / "graph.json", graph)
    write_json(outputs / "lineage.json", lineage)
    write_json(outputs / "world_api.json", world_model)
    api = outputs / "api"
    resource_map = {
        "world": "world.json", "entities": "entities.json", "events": "events.json",
        "claims": "claims.json", "narrative": "narrative.json", "provenance": "provenance.json",
        "rights": "rights.json", "qa": "qa.json", "aggregate": "world_model.json",
        "story_studio": "story_studio.json", "world_atlas": "world_atlas.json", "human_report": "WORLD_MODEL_REPORT.md",
    }
    write_json(api / "index.json", {
        "schema_version": world_model["schema_version"], "case_id": world_model["case_id"],
        "title": world_model["title"], "engine_version": ENGINE_VERSION,
        "input_hash": world_model["input_hash"], "review_target_hash": world_model["review_target_hash"],
        "default_trust_view": world_model["default_trust_view"], "gates": world_model["gates"],
        "completeness": world_model["completeness"], "resources": resource_map,
    })
    write_json(api / "world.json", {
        "case_id": world_model["case_id"], "input_hash": world_model["input_hash"],
        "trust_contract": world_model["trust_contract"], "clocks": world_model["clocks"],
        "world_views": world_model["world_views"], "state_atoms": world_model["state_atoms"],
        "simulation_branches": world_model["simulation_branches"], "gaps": world_model["gaps"],
    })
    write_json(api / "entities.json", {"case_id": world_model["case_id"], "entities": world_model["entities"]})
    write_json(api / "events.json", {"case_id": world_model["case_id"], "events": world_model["events"]})
    write_json(api / "claims.json", {"case_id": world_model["case_id"], "claims": world_model["claims"], "interpretations": world_model["interpretations"]})
    write_json(api / "narrative.json", {"case_id": world_model["case_id"], "narrative": world_model["narrative"], "screenplay": world_model["screenplay"], "simulation_branches": world_model["simulation_branches"]})
    write_json(api / "story_studio.json", {"case_id": world_model["case_id"], **world_model["story_studio"]})
    write_json(api / "world_atlas.json", {"case_id": world_model["case_id"], **world_model.get("world_atlas", {})})
    write_json(api / "provenance.json", {"case_id": world_model["case_id"], "sources": world_model["sources"], "evidence": world_model["evidence"], "indices": world_model["indices"], "method_basis": world_model["method_basis"]})
    write_json(api / "rights.json", {"case_id": world_model["case_id"], "screen_uses": world_model["rights"]})
    write_json(api / "qa.json", {"case_id": world_model["case_id"], "items": world_model["qa"]})
    write_json(api / "world_model.json", world_model)
    write_json(outputs / "story_studio.json", world_model["story_studio"])
    (api / "README.md").write_text(world_api_readme(world_model), encoding="utf-8")
    (api / "WORLD_MODEL_REPORT.md").write_text(world_model_report_markdown(world_model), encoding="utf-8")
    (outputs / "event_graph.mmd").write_text(event_graph_mermaid(bundle["events"]), encoding="utf-8")
    (outputs / "relations_graph.mmd").write_text(relations_mermaid(graph), encoding="utf-8")
    (outputs / "screenplay" / "SCRIPT_PACKET.md").parent.mkdir(parents=True, exist_ok=True)
    (outputs / "screenplay" / "SCRIPT_PACKET.md").write_text(screenplay_packet(bundle, report, folded), encoding="utf-8")
    (outputs / "screenplay" / "SCENARIO_BRANCHES.md").write_text(scenario_packet(bundle), encoding="utf-8")
    (outputs / "screenplay" / "SCREENPLAY_DRAFT.md").write_text(screenplay_draft_markdown(world_model, report), encoding="utf-8")
    (outputs / "screenplay" / "DOCUMENTARY_SCREENPLAY_45MIN.md").write_text(documentary_screenplay_markdown(world_model, report), encoding="utf-8")
    (outputs / "screenplay" / "STORY_ATLAS.md").write_text(story_atlas_markdown(world_model), encoding="utf-8")
    write_json(outputs / "screenplay" / "screenplay.json", world_model["screenplay"])
    studio_html = screenplay_reader_html(world_model)
    (outputs / "screenplay" / "STORY_STUDIO.html").write_text(studio_html, encoding="utf-8")
    (outputs / "screenplay" / "READER.html").write_text(studio_html, encoding="utf-8")
    (case_dir / "OPEN_CASE.html").write_text(case_entry_html(world_model), encoding="utf-8")
    (case_dir / "CASE_HOME.md").write_text(case_home_markdown(world_model), encoding="utf-8")
    (outputs / "visualizations").mkdir(parents=True, exist_ok=True)
    (outputs / "visualizations" / "index.html").write_text(visualization_html(bundle, report), encoding="utf-8")
    return {"bundle": bundle, "report": report, "folded": folded, "world_model": world_model, "outputs": outputs}


def derived_status(case_dir: Path) -> dict[str, Any]:
    bundle = load_case(case_dir)
    current = validate_case(bundle)
    control = read_json(case_dir / "outputs" / "control_state.json", {})
    return {
        "current_input_hash": current["input_hash"],
        "built_input_hash": control.get("input_hash"),
        "engine_version": ENGINE_VERSION,
        "built_engine_version": control.get("engine_version"),
        "engine_hash": engine_hash(),
        "built_engine_hash": control.get("engine_hash"),
        "stale": control.get("input_hash") != current["input_hash"] or control.get("engine_version") != ENGINE_VERSION or control.get("engine_hash") != engine_hash(),
    }


def run_case(
    case_dir: Path, *, reason: str, operator: str, question: str | None = None,
    mode: str = "world", at: str | None = None, audience: str | None = None,
    execution_kind: str = "human",
) -> dict[str, Any]:
    """Create a tamper-evident, hash-pinned run after rebuilding mutable working outputs."""
    case_dir = case_dir.resolve()
    if execution_kind not in {"human", "agent", "hybrid"}:
        raise ValueError("execution_kind must be human, agent, or hybrid")
    from storypoledoc_release import verify_case_release

    system_root = Path(__file__).resolve().parents[1]
    release_status = verify_case_release(case_dir, system_root, ENGINE_VERSION)
    if not release_status["ok"]:
        raise RuntimeError("Case release check failed: " + "; ".join(release_status["errors"]))
    build = build_case(case_dir)
    report = build["report"]
    now = datetime.now(timezone.utc)
    run_id = f'{now.strftime("%Y%m%dT%H%M%SZ")}-{report["case_id"]}-{report["input_hash"][:10]}'
    runs_root = case_dir / "runs"
    target = runs_root / run_id
    staging = runs_root / f".{run_id}.staging"
    if target.exists() or staging.exists():
        raise FileExistsError(f"Run already exists: {target}")
    staging.mkdir(parents=True)
    inputs_dir = staging / "inputs"
    artifacts_dir = staging / "artifacts"
    inputs_dir.mkdir()
    artifacts_dir.mkdir()
    input_files = [case_dir / "case.json"] + sorted((case_dir / "data").glob("*.json"))
    input_files += sorted((case_dir / "protocol").glob("*.json"))
    input_files += sorted((case_dir / "research" / "promotion_receipts").glob("*.json"))
    for source_path in input_files:
        if source_path.is_file():
            relative = source_path.relative_to(case_dir)
            destination = inputs_dir / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_path, destination)
    output_files = sorted(path for path in build["outputs"].rglob("*") if path.is_file())
    for source_path in output_files:
        relative = source_path.relative_to(build["outputs"])
        destination = artifacts_dir / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, destination)
    query_packet = None
    if question:
        query_packet = query_evidence_packet(build["bundle"], question, mode=mode, at=at, audience=audience)
        write_json(staging / "query_packet.json", query_packet)
        (staging / "query_packet.md").write_text(query_packet_markdown(query_packet), encoding="utf-8")
    core_dir = Path(__file__).resolve().parent
    code_paths = [
        core_dir / "storypoledoc_core.py", core_dir / "storypoledoc.py",
        core_dir / "storypoledoc_packets.py", core_dir / "storypoledoc_release.py",
        core_dir / "method_benchmark.py",
        core_dir / "workbench_template.html", core_dir / "screenplay_reader_template.html",
    ]
    evidence_artifacts: list[dict[str, Any]] = []
    sealed_evidence_dir = staging / "evidence_artifacts"
    for item in build["bundle"].get("evidence_items", []):
        ref = item.get("artifact_ref") or {}
        raw_path = ref.get("text_snapshot_path") or ref.get("path")
        if not raw_path:
            continue
        try:
            artifact_path = resolve_case_path(case_dir, str(raw_path))
        except ValueError:
            continue
        record = {
            "evidence_id": item.get("evidence_id"),
            "case_path": str(artifact_path.relative_to(case_dir)),
            "sha256": file_sha256(artifact_path) if artifact_path.is_file() else None,
            "declared_sha256": ref.get("sha256"),
            "seal_mode": ref.get("seal_mode", "hash_only"),
        }
        if artifact_path.is_file() and record["seal_mode"] == "copy":
            destination = sealed_evidence_dir / artifact_path.relative_to(case_dir)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(artifact_path, destination)
            record["sealed_path"] = str(destination.relative_to(staging))
        evidence_artifacts.append(record)
    receipt_paths = sorted((case_dir / "research" / "promotion_receipts").glob("*.json"))
    manifest_core = {
        "run_id": run_id, "case_id": report["case_id"], "created_at": now.isoformat(),
        "engine_version": ENGINE_VERSION, "schema_version": report["schema_version"],
        "operator": operator, "reason": reason, "execution_kind": execution_kind,
        "agent_execution": execution_kind in {"agent", "hybrid"},
        "system_release": release_status.get("pinned") or {
            "release_id": release_status.get("live", {}).get("release_id"),
            "release_hash": release_status.get("live", {}).get("release_hash"),
        },
        "input_hash": report["input_hash"], "review_target_hash": report["review_target_hash"],
        "gates": report["gates"],
        "query": ({"question": question, "mode": mode, "at": at, "audience": audience,
                   "packet_hash": stable_hash(query_packet)} if query_packet else None),
        "inputs": hash_files(inputs_dir, [path for path in inputs_dir.rglob("*") if path.is_file()]),
        "artifacts": hash_files(artifacts_dir, [path for path in artifacts_dir.rglob("*") if path.is_file()]),
        "evidence_artifacts": evidence_artifacts,
        "process": {
            "promotion_receipts": {
                path.name: file_sha256(path) for path in receipt_paths if path.is_file()
            },
            "protocol_files": {
                path.name: file_sha256(path) for path in sorted((case_dir / "protocol").glob("*.json")) if path.is_file()
            },
        },
        "code": {path.name: file_sha256(path) for path in code_paths if path.is_file()},
        "runtime": {"python": sys.version.split()[0], "platform": platform.platform()},
    }
    manifest_core_hash = stable_hash(manifest_core)
    entries = [
        audit_entry(1, "run_started", {"run_id": run_id, "operator": operator, "reason": reason}, None),
    ]
    entries.append(audit_entry(2, "validation_completed", {"gates": report["gates"], "errors": report["counts"]["errors"], "warnings": report["counts"]["warnings"]}, entries[-1]["hash"]))
    entries.append(audit_entry(3, "artifacts_materialized", {"artifact_count": len(manifest_core["artifacts"]), "input_hash": report["input_hash"]}, entries[-1]["hash"]))
    entries.append(audit_entry(4, "audit_sealed", {"manifest_core_hash": manifest_core_hash}, entries[-1]["hash"]))
    audit_ok, audit_message = verify_audit_entries(entries)
    if not audit_ok:
        raise RuntimeError(audit_message)
    manifest = {**manifest_core, "manifest_core_hash": manifest_core_hash, "audit": {"status": "sealed", "last_hash": entries[-1]["hash"], "entries": len(entries)}}
    write_json(staging / "manifest.json", manifest)
    (staging / "audit.jsonl").write_text("".join(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n" for entry in entries), encoding="utf-8")
    write_json(staging / "run.json", {"run_id": run_id, "status": "complete", "script_ready": report["gates"]["script_ready"], "query_packet": bool(query_packet)})
    staging.rename(target)
    runs_root.mkdir(parents=True, exist_ok=True)
    write_json(runs_root / "latest.json", {"run_id": run_id, "path": str(target), "input_hash": report["input_hash"], "manifest_core_hash": manifest_core_hash})
    return {"run_id": run_id, "path": target, "manifest": manifest, "report": report, "query_packet": query_packet}
