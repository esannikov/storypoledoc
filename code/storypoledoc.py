#!/usr/bin/env python3
"""Command-line entrypoint for StorypoleDoc."""

from __future__ import annotations

import argparse
import html
import json
import os
import shutil
import sys
import webbrowser
from datetime import date
from pathlib import Path

from storypoledoc_core import (
    ENGINE_VERSION,
    build_case,
    derived_status,
    load_case,
    query_evidence_packet,
    query_packet_markdown,
    replay_bundle,
    run_case,
    trace_world_model,
    validate_case,
    validation_markdown,
    world_model_query,
    write_json,
)
from storypoledoc_packets import (
    ROLE_FILES,
    init_packet,
    packet_hash,
    promote_packet,
    validate_packet,
)
from storypoledoc_release import (
    check_release_manifest,
    pinned_release_for_case,
    write_release_manifest,
)

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "templates" / "case"
PACKET_TEMPLATE = ROOT / "templates" / "agent_packet"
DEFAULT_EXTERNAL_ROOT = Path.home() / "Desktop" / "Supervault2"
CASES_ROOT = Path(os.environ.get(
    "STORYPOLEDOC_CASES_ROOT",
    DEFAULT_EXTERNAL_ROOT / "Shared" / "Projects" / "StorypoleDoc_Cases",
)).expanduser().resolve()
ARCHIVE_ROOT = Path(os.environ.get(
    "STORYPOLEDOC_ARCHIVE_ROOT",
    DEFAULT_EXTERNAL_ROOT / "Archive" / "StorypoleDoc",
)).expanduser().resolve()


def resolve_case(value: str | Path) -> Path:
    """Accept either a path or a case slug from the configured external library."""
    raw = Path(value).expanduser()
    candidates = [raw, CASES_ROOT / raw]
    for candidate in candidates:
        resolved = candidate.resolve()
        if (resolved / "case.json").is_file():
            return resolved
    raise SystemExit(
        f"Case not found: {value}. Expected a case path or a slug inside {CASES_ROOT}"
    )


def read_optional_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, json.JSONDecodeError):
        return {}


def case_library_html(case_root: Path) -> str:
    rows = []
    for case_dir in sorted(case_root.iterdir() if case_root.is_dir() else []):
        config = read_optional_json(case_dir / "case.json")
        if not config:
            continue
        control = read_optional_json(case_dir / "outputs" / "control_state.json")
        gates = control.get("gates", {})
        counts = control.get("counts", {})
        entry = case_dir / "OPEN_CASE.html"
        title = html.escape(str(config.get("title") or config.get("case_id") or case_dir.name))
        state = (
            "Виробниче очищення пройдено" if gates.get("script_ready")
            else "Авторський / дослідницький кейс"
        )
        href = f"{html.escape(case_dir.name)}/OPEN_CASE.html" if entry.is_file() else ""
        action = f'<a href="{href}">Відкрити кабінет →</a>' if href else "<span>Потрібна команда build</span>"
        rows.append(
            f'<article><div><p class="kicker">{html.escape(case_dir.name)}</p><h2>{title}</h2>'
            f'<p>{html.escape(state)} · {counts.get("story_paths", 0)} ліній · '
            f'{counts.get("screenplay_scenes", 0)} сценарних сцен · {counts.get("sources", 0)} джерел</p></div>{action}</article>'
        )
    body = "".join(rows) or "<p class=empty>Кейсів ще немає. Створіть перший через <code>storypoledoc init</code>.</p>"
    return f"""<!doctype html>
<html lang="uk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="data:,">
<title>StorypoleDoc — бібліотека кейсів</title><style>
body{{max-width:980px;margin:0 auto;padding:48px 24px 96px;background:#f4f6f8;color:#17212b;font:15px/1.55 system-ui,sans-serif}}
header{{margin-bottom:32px}}h1{{margin:0 0 8px;font-size:34px}}header p{{max-width:70ch;color:#52616d}}
section{{border-top:1px solid #cfd8df}}article{{display:grid;grid-template-columns:1fr auto;gap:24px;align-items:center;padding:22px 2px;border-bottom:1px solid #cfd8df}}
h2{{margin:3px 0 6px;font-size:20px}}article p{{margin:0;color:#52616d}}.kicker{{color:#145ea8;font-size:11px;font-weight:800;text-transform:uppercase}}
a{{min-height:40px;display:inline-flex;align-items:center;color:#145ea8;font-weight:750;text-underline-offset:3px}}code{{font-size:.9em}}.empty{{padding:24px;background:#fff}}
@media(max-width:640px){{article{{grid-template-columns:1fr}}}}
</style></head><body><header><p class="kicker">StorypoleDoc 3.4</p><h1>Бібліотека світів</h1><p>Відкрийте кейс як сценарист, продюсер або режисер. Канонічні дані й ізольовані агентні пакети лишаються за кабінетом; цей індекс їх не змінює.</p></header><section>{body}</section></body></html>
"""


def write_case_library(case_root: Path = CASES_ROOT) -> Path:
    case_root.mkdir(parents=True, exist_ok=True)
    target = case_root / "CASE_LIBRARY.html"
    target.write_text(case_library_html(case_root), encoding="utf-8")
    return target


def case_template_is_domain_empty() -> bool:
    expected_lists = {
        "sources.json": ("sources",), "evidence.json": ("evidence_items",),
        "entities.json": ("entities",), "events.json": ("events",),
        "claims.json": ("claims",), "interpretations.json": ("interpretations",),
        "simulations.json": ("simulations",), "narrative.json": ("threads", "scenes"),
        "qa.json": ("items",), "rights.json": ("screen_uses",),
        "places.json": ("places", "routes"), "artworks.json": ("artworks",),
        "relations.json": ("relations",),
        "hypotheses.json": ("evidence_nodes", "hypotheses", "relations"),
    }
    try:
        for filename, fields in expected_lists.items():
            payload = json.loads((TEMPLATE / "data" / filename).read_text(encoding="utf-8"))
            if any(payload.get(field) != [] for field in fields):
                return False
        storyspace = json.loads((TEMPLATE / "data" / "storyspace.json").read_text(encoding="utf-8"))["storyspace"]
        screenplay = json.loads((TEMPLATE / "data" / "screenplay.json").read_text(encoding="utf-8"))["screenplay"]
        return not storyspace["story_paths"] and not storyspace["scene_ideas"] and not screenplay["sequences"]
    except (OSError, KeyError, json.JSONDecodeError):
        return False


def replace_tokens(root: Path, replacements: dict[str, str]) -> None:
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for old, new in replacements.items():
            text = text.replace(old, new)
        path.write_text(text, encoding="utf-8")


def cmd_doctor(_: argparse.Namespace) -> int:
    release = check_release_manifest(ROOT, expected_engine_version=ENGINE_VERSION)
    checks = {
        "Python >= 3.10": sys.version_info >= (3, 10),
        "domain-empty case template": case_template_is_domain_empty(),
        "core module": (ROOT / "code" / "storypoledoc_core.py").exists(),
        "standalone workbench": (ROOT / "code" / "workbench_template.html").exists(),
        "Story Studio": (ROOT / "code" / "screenplay_reader_template.html").exists(),
        "method benchmark": (ROOT / "code" / "method_benchmark.py").exists(),
        "packet/promotion module": (ROOT / "code" / "storypoledoc_packets.py").exists(),
        "agent entrypoint": (ROOT / "AGENTS.md").exists() and (ROOT / "AGENT_START.md").exists(),
        "external case workspace": CASES_ROOT.is_dir(),
        "cases separated from system": not (ROOT / "cases").exists(),
        "frozen system release": release["ok"],
    }
    for label, ok in checks.items():
        print(f'{"PASS" if ok else "FAIL"}  {label}')
    print(f"CASE ROOT  {CASES_ROOT}")
    print(f"ARCHIVE ROOT  {ARCHIVE_ROOT}")
    return 0 if all(checks.values()) else 1


def cmd_init(args: argparse.Namespace) -> int:
    if not args.slug or any(char not in "abcdefghijklmnopqrstuvwxyz0123456789-" for char in args.slug):
        raise SystemExit("--slug may contain only lowercase letters, digits and hyphens")
    release = pinned_release_for_case(ROOT, ENGINE_VERSION)
    case_root = Path(args.case_root).expanduser().resolve() if args.case_root else CASES_ROOT
    try:
        case_root.relative_to(ROOT)
    except ValueError:
        pass
    else:
        raise SystemExit("Case root must be outside the frozen StorypoleDoc system directory")
    case_root.mkdir(parents=True, exist_ok=True)
    target = case_root / args.slug
    if target.exists():
        raise SystemExit(f"Case already exists: {target}")
    shutil.copytree(TEMPLATE, target)
    replace_tokens(target, {
        "{{CASE_ID}}": args.slug,
        "{{TITLE}}": args.title,
        "{{TODAY}}": date.today().isoformat(),
        "{{CLI_PATH}}": str(ROOT / "storypoledoc"),
        "{{SYSTEM_RELEASE_ID}}": release["release_id"],
        "{{SYSTEM_RELEASE_HASH}}": release["release_hash"],
    })
    build_case(target)
    library = write_case_library(case_root)
    print(f"Created {target}")
    print(f"Open case: {target / 'OPEN_CASE.html'}")
    print(f"Case library: {library}")
    print(f"Next research step: {ROOT / 'storypoledoc'} session {target}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    case_dir = resolve_case(args.case)
    report = validate_case(load_case(case_dir))
    outputs = case_dir / "outputs"
    outputs.mkdir(parents=True, exist_ok=True)
    write_json(outputs / "validation_report.json", report)
    (outputs / "validation_report.md").write_text(validation_markdown(report), encoding="utf-8")
    print(validation_markdown(report))
    return 0 if report["gates"]["script_ready"] else 2


def cmd_build(args: argparse.Namespace) -> int:
    case_dir = resolve_case(args.case)
    result = build_case(case_dir)
    write_case_library(case_dir.parent)
    report = result["report"]
    print(f'Built: {result["outputs"]}')
    print(f'Input hash: {report["input_hash"]}')
    print(f'SCRIPT-READY: {"YES" if report["gates"]["script_ready"] else "NO"}')
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    bundle = load_case(resolve_case(args.case))
    replay = replay_bundle(bundle, mode=args.mode, at=args.at, audience=args.audience)
    print(__import__("json").dumps(replay, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def cmd_query(args: argparse.Namespace) -> int:
    case_dir = resolve_case(args.case)
    packet = query_evidence_packet(
        load_case(case_dir), args.question, mode=args.mode, at=args.at,
        audience=args.audience, limit=args.limit,
    )
    rendered = query_packet_markdown(packet)
    if args.save:
        target = case_dir / "outputs" / "queries" / f'{packet["query_id"]}.md'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(rendered, encoding="utf-8")
        write_json(target.with_suffix(".json"), packet)
        print(f"Saved: {target}")
    print(rendered)
    return 0 if packet["decision"] == "evidence_packet" else 3


def cmd_run(args: argparse.Namespace) -> int:
    result = run_case(
        resolve_case(args.case), reason=args.reason, operator=args.operator,
        question=args.question, mode=args.mode, at=args.at, audience=args.audience,
        execution_kind=args.execution_kind,
    )
    print(f'Hash-sealed run: {result["path"]}')
    print(f'Manifest: {result["path"] / "manifest.json"}')
    print(f'SCRIPT-READY: {"YES" if result["report"]["gates"]["script_ready"] else "NO"}')
    return 0


def cmd_release_manifest(args: argparse.Namespace) -> int:
    manifest = write_release_manifest(ROOT, ENGINE_VERSION, Path(args.output) if args.output else None)
    print(json.dumps({
        "release_id": manifest["release_id"],
        "release_hash": manifest["release_hash"],
        "files": len(manifest["files"]),
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_release_check(args: argparse.Namespace) -> int:
    status = check_release_manifest(
        ROOT, Path(args.manifest) if args.manifest else None,
        expected_engine_version=ENGINE_VERSION,
    )
    print(json.dumps(status, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if status["ok"] else 6


def cmd_packet_init(args: argparse.Namespace) -> int:
    target = init_packet(
        resolve_case(args.case), PACKET_TEMPLATE, packet_id=args.packet_id,
        role=args.role, operator=args.operator, holdout_access=args.holdout_access,
    )
    print(f"Created isolated packet: {target}")
    print("Next: fill only allowed data/artifacts, set manifest status=submitted, then compute packet-hash.")
    return 0


def cmd_packet_status(args: argparse.Namespace) -> int:
    status = validate_packet(Path(args.packet), resolve_case(args.case) if args.case else None, require_review=not args.no_review)
    print(json.dumps(status, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if status["ok"] else 7


def cmd_packet_hash(args: argparse.Namespace) -> int:
    print(packet_hash(Path(args.packet)))
    return 0


def cmd_promote(args: argparse.Namespace) -> int:
    receipt = promote_packet(resolve_case(args.case), Path(args.packet), operator=args.operator)
    print(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def cmd_check_derived(args: argparse.Namespace) -> int:
    status = derived_status(resolve_case(args.case))
    print(__import__("json").dumps(status, ensure_ascii=False, indent=2, sort_keys=True))
    return 4 if status["stale"] else 0


def cmd_world(args: argparse.Namespace) -> int:
    result = build_case(resolve_case(args.case))
    payload = world_model_query(result["world_model"], trust_view=args.trust_view, at=args.at)
    print(__import__("json").dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def cmd_trace(args: argparse.Namespace) -> int:
    result = build_case(resolve_case(args.case))
    payload = trace_world_model(result["world_model"], args.record_id)
    print(__import__("json").dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if payload["found"] else 5


def cmd_session(args: argparse.Namespace) -> int:
    case_dir = resolve_case(args.case)
    result = build_case(case_dir)
    report = result["report"]
    counts = report["counts"]
    print(f'Case: {report["case_id"]}')
    print(f'Sources {counts["sources"]} · Events {counts["events"]} · Story paths {counts["story_paths"]} · Scene ideas {counts["scene_ideas"]} · Visual ideas {counts["visual_ideas"]}')
    print(f'Errors {counts["errors"]} · Warnings {counts["warnings"]}')
    print(f'SCRIPT-READY: {"YES" if report["gates"]["script_ready"] else "NO"}')
    errors = [i for i in report["issues"] if i["severity"] == "error"]
    if errors:
        first = errors[0]
        print(f'Next: [{first["code"]}] {first["fix"]}')
    else:
        print("Next: авторський перегляд SCRIPT_PACKET.md.")
    print(f'Open case: {case_dir / "OPEN_CASE.html"}')
    print(f'Story Studio: {result["outputs"] / "screenplay" / "STORY_STUDIO.html"}')
    print(f'Validation details: {result["outputs"] / "validation_report.md"}')
    print(f'Technical: engine {ENGINE_VERSION} · schema {report["schema_version"]} · review target {report["review_target_hash"][:12]}')
    return 0


def cmd_library(args: argparse.Namespace) -> int:
    case_root = Path(args.case_root).expanduser().resolve() if args.case_root else CASES_ROOT
    target = write_case_library(case_root)
    print(f"Case library: {target}")
    if args.open:
        webbrowser.open(target.as_uri())
    return 0


def cmd_open(args: argparse.Namespace) -> int:
    case_dir = resolve_case(args.case)
    if not args.no_build:
        build_case(case_dir)
    entry = case_dir / "OPEN_CASE.html"
    if not entry.is_file():
        raise SystemExit(f"Case entry is missing: {entry}. Run storypoledoc build {case_dir}")
    write_case_library(case_dir.parent)
    print(f"Open case: {entry}")
    if not args.print_only:
        webbrowser.open(entry.as_uri())
    return 0


def cmd_storage(_: argparse.Namespace) -> int:
    print(json.dumps({
        "system_root": str(ROOT),
        "cases_root": str(CASES_ROOT),
        "archive_root": str(ARCHIVE_ROOT),
        "environment_override": "STORYPOLEDOC_CASES_ROOT / STORYPOLEDOC_ARCHIVE_ROOT",
    }, ensure_ascii=False, indent=2))
    return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Evidence-to-world-state documentary research system")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("doctor", help="check local runtime")
    p.set_defaults(func=cmd_doctor)
    p = sub.add_parser("storage", help="show canonical system, case and archive roots")
    p.set_defaults(func=cmd_storage)
    p = sub.add_parser("library", help="refresh the human case library")
    p.add_argument("--case-root", help="advanced: library root; defaults to the configured external workspace")
    p.add_argument("--open", action="store_true", help="open the library in the default browser")
    p.set_defaults(func=cmd_library)
    p = sub.add_parser("open", help="build and open a case operator cockpit")
    p.add_argument("case", help="case slug or path")
    p.add_argument("--no-build", action="store_true", help="open the last built cockpit without rebuilding")
    p.add_argument("--print-only", action="store_true", help="print the entry path without launching a browser")
    p.set_defaults(func=cmd_open)
    p = sub.add_parser("init", help="create a case from the universal template")
    p.add_argument("title")
    p.add_argument("--slug", required=True, help="lowercase stable case id")
    p.add_argument("--case-root", help="advanced: external case workspace; must be outside the system directory")
    p.set_defaults(func=cmd_init)
    for name, func in (("validate", cmd_validate), ("build", cmd_build), ("session", cmd_session)):
        p = sub.add_parser(name)
        p.add_argument("case")
        p.set_defaults(func=func)
    p = sub.add_parser("replay", help="reconstruct a causally bounded world/research/epistemic state")
    p.add_argument("case")
    p.add_argument("--mode", choices=("world", "research", "epistemic"), default="world")
    p.add_argument("--at", help="causal cutoff: YYYY, YYYY-MM, or YYYY-MM-DD")
    p.add_argument("--audience", help="audience/researcher id for epistemic replay")
    p.set_defaults(func=cmd_replay)
    p = sub.add_parser("query", help="build a bounded evidence packet; abstain when evidence is absent")
    p.add_argument("case")
    p.add_argument("question")
    p.add_argument("--mode", choices=("world", "research", "epistemic"), default="research")
    p.add_argument("--at")
    p.add_argument("--audience")
    p.add_argument("--limit", type=int, default=8)
    p.add_argument("--save", action="store_true")
    p.set_defaults(func=cmd_query)
    p = sub.add_parser("run", help="seal inputs, outputs, code hashes and audit trail into a tamper-evident run")
    p.add_argument("case")
    p.add_argument("--reason", required=True)
    p.add_argument("--operator", required=True)
    p.add_argument("--question")
    p.add_argument("--mode", choices=("world", "research", "epistemic"), default="research")
    p.add_argument("--at")
    p.add_argument("--audience")
    p.add_argument("--execution-kind", choices=("human", "agent", "hybrid"), default="human")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("release-manifest", help="freeze the current case-free system release")
    p.add_argument("--output")
    p.set_defaults(func=cmd_release_manifest)
    p = sub.add_parser("release-check", help="verify every file in the frozen system release")
    p.add_argument("--manifest")
    p.set_defaults(func=cmd_release_check)
    p = sub.add_parser("packet-init", help="create an isolated agent work packet inside a case")
    p.add_argument("case")
    p.add_argument("--packet-id", required=True)
    p.add_argument("--role", choices=tuple(ROLE_FILES), required=True)
    p.add_argument("--operator", required=True)
    p.add_argument("--holdout-access", choices=("none", "metadata_only", "full"), default="none")
    p.set_defaults(func=cmd_packet_init)
    p = sub.add_parser("packet-status", help="validate packet scope, hashes, independence and review")
    p.add_argument("packet")
    p.add_argument("--case")
    p.add_argument("--no-review", action="store_true", help="inspect a draft before independent review")
    p.set_defaults(func=cmd_packet_status)
    p = sub.add_parser("packet-hash", help="compute the immutable review target for a submitted packet")
    p.add_argument("packet")
    p.set_defaults(func=cmd_packet_hash)
    p = sub.add_parser("promote", help="append an independently reviewed packet to canonical case data")
    p.add_argument("case")
    p.add_argument("packet")
    p.add_argument("--operator", required=True)
    p.set_defaults(func=cmd_promote)
    p = sub.add_parser("check-derived", help="fail when generated artifacts do not match current inputs/engine")
    p.add_argument("case")
    p.set_defaults(func=cmd_check_derived)
    p = sub.add_parser("world", help="read a fail-closed world checkpoint from the generated model API")
    p.add_argument("case")
    p.add_argument("--trust-view", choices=("candidate", "agent_supported", "production_validated"), default="agent_supported")
    p.add_argument("--at", help="world cutoff: YYYY, YYYY-MM, or YYYY-MM-DD")
    p.set_defaults(func=cmd_world)
    p = sub.add_parser("trace", help="trace a record to evidence, screenplay blocks and scenes")
    p.add_argument("case")
    p.add_argument("record_id")
    p.set_defaults(func=cmd_trace)
    return ap


if __name__ == "__main__":
    args = parser().parse_args()
    raise SystemExit(args.func(args))
