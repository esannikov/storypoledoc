#!/usr/bin/env python3
"""Dependency-free evaluator for frozen StorypoleDoc annotation sets."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any


def read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def safe_div(a: float, b: float) -> float:
    return a / b if b else 0.0


def score_sets(gold: set[str], candidate: set[str]) -> dict[str, Any]:
    tp = sorted(gold & candidate)
    fp = sorted(candidate - gold)
    fn = sorted(gold - candidate)
    precision = safe_div(len(tp), len(tp) + len(fp))
    recall = safe_div(len(tp), len(tp) + len(fn))
    return {
        "tp": len(tp), "fp": len(fp), "fn": len(fn),
        "precision": precision, "recall": recall,
        "f1": safe_div(2 * precision * recall, precision + recall),
        "false_positives": fp, "false_negatives": fn,
    }


def assertions(document: dict[str, Any]) -> dict[str, set[str]]:
    result = {"items": set(), "labels": set(), "evidence_links": set(), "record_links": set()}
    for item in document.get("items", []):
        item_id = str(item.get("item_id") or item.get("qa_id") or "")
        if not item_id:
            continue
        result["items"].add(item_id)
        if item.get("label") is not None:
            result["labels"].add(f'{item_id}::{item.get("label")}')
        for evidence_id in item.get("evidence_ids", []):
            result["evidence_links"].add(f"{item_id}::{evidence_id}")
        for record_id in item.get("record_ids", []):
            result["record_links"].add(f"{item_id}::{record_id}")
    return result


def cohen_kappa(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    labels_a = {str(item.get("item_id")): str(item.get("label", "MISSING")) for item in a.get("items", []) if item.get("item_id")}
    labels_b = {str(item.get("item_id")): str(item.get("label", "MISSING")) for item in b.get("items", []) if item.get("item_id")}
    ids = sorted(set(labels_a) | set(labels_b))
    if not ids:
        return {"n": 0, "observed_agreement": 0.0, "expected_agreement": 0.0, "cohen_kappa": 0.0}
    pairs = [(labels_a.get(i, "MISSING"), labels_b.get(i, "MISSING")) for i in ids]
    observed = safe_div(sum(x == y for x, y in pairs), len(pairs))
    ca, cb = Counter(x for x, _ in pairs), Counter(y for _, y in pairs)
    labels = set(ca) | set(cb)
    expected = sum(safe_div(ca[label], len(pairs)) * safe_div(cb[label], len(pairs)) for label in labels)
    kappa = safe_div(observed - expected, 1 - expected) if expected < 1 else 1.0
    return {"n": len(ids), "observed_agreement": observed, "expected_agreement": expected, "cohen_kappa": kappa}


def evaluate(gold: dict[str, Any], candidate: dict[str, Any], annotator_b: dict[str, Any] | None = None) -> dict[str, Any]:
    g, c = assertions(gold), assertions(candidate)
    result = {"schema": "storypoledoc-method-benchmark-1.0", "metrics": {key: score_sets(g[key], c[key]) for key in g}}
    if annotator_b is not None:
        result["inter_annotator_agreement"] = cohen_kappa(candidate, annotator_b)
    result["notice"] = "Exact-match harness: publish adjudication rules and error analysis; scores do not establish construct validity by themselves."
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Score frozen StorypoleDoc annotation sets")
    parser.add_argument("gold", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--annotator-b", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = evaluate(read(args.gold), read(args.candidate), read(args.annotator_b) if args.annotator_b else None)
    rendered = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
