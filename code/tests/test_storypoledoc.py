#!/usr/bin/env python3

import json
import shutil
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from storypoledoc_core import (
    build_case, build_world_model_api, derived_status, file_sha256, fold_events, load_case,
    query_evidence_packet, replay_bundle, run_case, stable_hash, validate_case,
    trace_world_model, verify_audit_entries, world_model_query,
)
from method_benchmark import evaluate
from storypoledoc_packets import (
    PacketError, init_packet, packet_hash, promote_packet, validate_packet,
)
from storypoledoc_release import check_release_manifest, verify_case_release, write_release_manifest


def write(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


class StorypoleDocTests(unittest.TestCase):
    def test_case_template_is_domain_empty(self):
        template = Path(__file__).resolve().parents[2] / "templates" / "case"
        expected_lists = {
            "sources.json": "sources", "evidence.json": "evidence_items",
            "entities.json": "entities", "events.json": "events", "claims.json": "claims",
            "interpretations.json": "interpretations", "simulations.json": "simulations",
            "qa.json": "items", "rights.json": "screen_uses", "places.json": "places",
            "artworks.json": "artworks", "relations.json": "relations",
        }
        for filename, key in expected_lists.items():
            document = json.loads((template / "data" / filename).read_text())
            self.assertEqual(document[key], [], f"{filename} must not seed a new domain")
        hypotheses = json.loads((template / "data" / "hypotheses.json").read_text())
        self.assertEqual(hypotheses["evidence_nodes"], [])
        self.assertEqual(hypotheses["hypotheses"], [])
        self.assertEqual(hypotheses["relations"], [])

    def fixture(self, root: Path):
        write(root / "case.json", {
            "schema_version": "1.1", "case_id": "fixture", "title": "Fixture",
            "questions": [{"id": "Q1", "text": "What?"}],
            "human_review": {"status": "approved"},
        })
        write(root / "data/sources.json", {"sources": [{
            "source_id": "S1", "citation": "Archive", "kind": "primary_document",
            "evidence_tier": "E5", "verification_status": "content_verified",
            "identifiers": {"archive": "A/1"}, "source_available_from": "1900",
            "independence_group": "A", "rights": {"status": "cleared"},
        }]})
        write(root / "data/entities.json", {"entities": [
            {"entity_id": "alice", "name": "Alice", "entity_type": "person", "attributes": {"alive": True}},
            {"entity_id": "asset", "name": "Asset", "entity_type": "object", "attributes": {}},
            {"entity_id": "bob", "name": "Bob", "entity_type": "person", "attributes": {}},
        ]})
        ref = {"source_id": "S1", "locator": "p.1", "quote": "Alice transferred the asset.", "support": "supports", "verification": "agent_verified"}
        write(root / "data/events.json", {"events": [
            {"event_id": "E1", "record_type": "fact", "valid_time": {"start": "1900", "end": None, "precision": "year"},
             "recorded_at": "2026-07-13", "event_type": "transferred", "actor_ids": ["alice"], "subject_ids": [],
             "object_ids": ["asset"], "place_ids": [], "question_ids": ["Q1"], "lane": "main", "summary": "Transfer",
             "effects": [{"op": "transfer", "asset_id": "asset", "portion_id": "whole", "from": None, "to": "bob"}],
             "evidence_refs": [ref], "dramaturgy": {}}
        ]})
        write(root / "data/claims.json", {"claims": []})
        write(root / "data/interpretations.json", {"interpretations": []})
        write(root / "data/simulations.json", {"simulations": []})

    def fixture_v2(self, root: Path):
        artifact = root / "artifacts/S1.txt"
        artifact.parent.mkdir(parents=True)
        artifact.write_text("Alice transferred the asset in 1900.", encoding="utf-8")
        config = {
            "schema_version": "2.0", "case_id": "fixture-v2", "title": "Fixture v2",
            "questions": [{"id": "Q1", "text": "What changed?"}],
            "script_acceptance": {"min_qa_items": 1, "qa_human_required": True,
                "required_reviews": ["source", "domain", "editorial", "legal_ethics"]},
            "reviews": {name: {"status": "pending"} for name in ("source", "domain", "editorial", "legal_ethics")},
        }
        write(root / "case.json", config)
        write(root / "data/sources.json", {"sources": [{
            "source_id": "S1", "citation": "Archive", "kind": "primary_document",
            "verification_status": "content_verified", "identifiers": {"archive": "A/1"},
            "source_available_from": "1900", "independence_group": "A",
            "quality_appraisal": {"source_role": "direct record", "limitations": ["single witness"]},
            "integrity": {"metadata_status": "verified", "checked_at": "2026-07-18"},
            "rights": {"status": "research_only"},
        }]})
        write(root / "data/entities.json", {"entities": [
            {"entity_id": "alice", "name": "Alice", "entity_type": "person", "attributes": {}},
            {"entity_id": "asset", "name": "Asset", "entity_type": "object", "attributes": {}},
            {"entity_id": "bob", "name": "Bob", "entity_type": "person", "attributes": {}},
        ]})
        write(root / "data/events.json", {"events": [{
            "event_id": "E1", "record_type": "fact", "valid_time": {"start": "1900"},
            "recorded_at": "2026-07-18", "event_type": "transferred", "actor_ids": ["alice"],
            "subject_ids": [], "object_ids": ["asset"], "place_ids": [], "question_ids": ["Q1"],
            "summary": "Alice transferred the asset", "evidence_ids": ["EV1"],
            "effects": [{"op": "transfer", "asset_id": "asset", "portion_id": "whole", "from": None, "to": "bob"}],
        }]})
        write(root / "data/evidence.json", {"evidence_items": [{
            "evidence_id": "EV1", "source_id": "S1", "locator": {"line": 1},
            "quote": "Alice transferred the asset in 1900.",
            "artifact_ref": {"text_snapshot_path": "artifacts/S1.txt", "sha256": file_sha256(artifact)},
            "verification": {"quote_status": "agent_verified", "checked_by": "tester", "checked_at": "2026-07-18"},
            "links": [{"record_id": "E1", "alignment": "direct", "review_status": "agent_verified"}],
        }]})
        write(root / "data/claims.json", {"claims": []})
        write(root / "data/interpretations.json", {"interpretations": []})
        write(root / "data/simulations.json", {"simulations": []})
        write(root / "data/narrative.json", {"threads": [{
            "thread_id": "T1", "question": "What changed?", "status": "resolved", "opened_by": "E1", "resolved_by": "E1"
        }], "scenes": [{
            "scene_id": "SC1", "screen_order": 1, "title": "Transfer", "mode": "documentary",
            "record_refs": ["E1"], "evidence_ids": ["EV1"], "thread_ids": ["T1"], "screen_use_ids": ["USE1"]
        }]})
        write(root / "data/qa.json", {"items": [{
            "qa_id": "QA1", "question": "What changed?", "min_hops": 1,
            "required_record_ids": ["E1"], "required_evidence_ids": ["EV1"],
            "adjudication": {"status": "human_pass", "reviewer": "reviewer", "reviewed_at": "2026-07-18"}
        }]})
        write(root / "data/rights.json", {"screen_uses": [{
            "use_id": "USE1", "asset_description": "research-derived text only", "source_id": "S1",
            "evidence_id": "EV1", "status": "not_applicable"
        }]})
        target_hash = validate_case(load_case(root))["review_target_hash"]
        config["reviews"] = {name: {
            "status": "approved", "reviewer": f"{name}-reviewer", "reviewed_at": "2026-07-18",
            "reviewed_target_hash": target_hash, "scope": name,
        } for name in ("source", "domain", "editorial", "legal_ethics")}
        write(root / "case.json", config)

    def test_valid_fixture_is_script_ready(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            report = validate_case(load_case(root))
            self.assertTrue(report["gates"]["script_ready"], report["issues"])

    def test_missing_quote_blocks_content_not_mechanism(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            doc = json.loads((root / "data/events.json").read_text())
            doc["events"][0]["evidence_refs"][0]["quote"] = ""
            write(root / "data/events.json", doc)
            report = validate_case(load_case(root))
            self.assertTrue(report["gates"]["mechanism_pass"])
            self.assertFalse(report["gates"]["content_pass"])
            self.assertIn("EVIDENCE_QUOTE_MISSING", {x["code"] for x in report["issues"]})

    def test_dead_actor_is_detected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            doc = json.loads((root / "data/events.json").read_text())
            ref = doc["events"][0]["evidence_refs"][0]
            doc["events"] = [
                {"event_id": "D", "record_type": "fact", "valid_time": {"start": "1899"}, "recorded_at": "2026-07-13",
                 "event_type": "died", "actor_ids": [], "subject_ids": ["alice"], "object_ids": [], "place_ids": [],
                 "question_ids": ["Q1"], "lane": "main", "summary": "Death", "effects": [{"op": "set", "entity_id": "alice", "path": "/attributes/alive", "value": False}], "evidence_refs": [ref]},
                doc["events"][0],
            ]
            write(root / "data/events.json", doc)
            report = validate_case(load_case(root))
            self.assertIn("DEAD_ACTOR", {x["code"] for x in report["issues"]})

    def test_partial_custody_requires_portion(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            doc = json.loads((root / "data/events.json").read_text())
            effect = doc["events"][0]["effects"][0]
            effect["portion_id"] = None
            effect["note"] = "часткова передача"
            write(root / "data/events.json", doc)
            report = validate_case(load_case(root))
            self.assertIn("PARTIAL_CUSTODY_UNMODELED", {x["code"] for x in report["issues"]})

    def test_fold_and_build_are_deterministic(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            bundle = load_case(root)
            first = fold_events(bundle)
            second = fold_events(bundle)
            self.assertEqual(stable_hash(first), stable_hash(second))
            a = build_case(root)["report"]["input_hash"]
            b = build_case(root)["report"]["input_hash"]
            self.assertEqual(a, b)
            self.assertTrue((root / "outputs/visualizations/index.html").exists())
            self.assertTrue((root / "outputs/screenplay/SCRIPT_PACKET.md").exists())
            self.assertTrue((root / "outputs/screenplay/SCENARIO_BRANCHES.md").exists())
            self.assertTrue((root / "outputs/screenplay/DOCUMENTARY_SCREENPLAY_45MIN.md").exists())
            self.assertTrue((root / "outputs/api/world_model.json").exists())
            self.assertTrue((root / "outputs/api/README.md").exists())
            self.assertTrue((root / "outputs/screenplay/READER.html").exists())
            self.assertTrue((root / "outputs/screenplay/STORY_STUDIO.html").exists())
            self.assertTrue((root / "outputs/screenplay/STORY_ATLAS.md").exists())
            self.assertTrue((root / "outputs/story_studio.json").exists())
            self.assertTrue((root / "outputs/api/story_studio.json").exists())
            self.assertTrue((root / "outputs/simulation_state.json").exists())
            parser = HTMLParser()
            parser.feed((root / "outputs/visualizations/index.html").read_text(encoding="utf-8"))
            parser.feed((root / "outputs/screenplay/READER.html").read_text(encoding="utf-8"))

    def test_storyspace_is_human_projection_with_strict_references(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            config = json.loads((root / "case.json").read_text())
            config["script_acceptance"] = {"storyspace_required": True}
            write(root / "case.json", config)
            write(root / "data/storyspace.json", {"storyspace": {
                "orientation": {"essential_question": "What changes?"},
                "story_paths": [{
                    "path_id": "P1", "title": "A human path", "record_refs": ["E1"],
                    "source_ids": ["S1"], "scene_refs": [],
                }, {
                    "path_id": "P2", "title": "A systems path", "record_refs": [],
                    "source_ids": [], "scene_refs": [],
                }],
                "world_forces": [{"force_id": "F1", "name": "Time", "record_refs": ["E1"]}],
                "timeline_lanes": [{"lane_id": "L1", "title": "History", "entries": [{"event_ref": "E1"}]}],
                "scene_ideas": [{"scene_idea_id": "SI1", "title": "Hands at work", "record_refs": ["E1"]}],
                "visual_atlas": [{"visual_id": "V1", "title": "Material trace", "source_ids": ["S1"]}],
                "source_constellations": [{"constellation_id": "C1", "title": "Direct record", "source_ids": ["S1"]}],
            }})
            result = build_case(root)
            report = result["report"]
            studio = result["world_model"]["story_studio"]
            self.assertTrue(report["gates"]["storyspace_trace_pass"], report["issues"])
            self.assertEqual(len(studio["story_paths"]), 2)
            self.assertEqual(len(studio["source_library"]), 1)
            self.assertEqual(studio["story_paths"][0]["records"][0]["label"], "Transfer")

            broken = json.loads((root / "data/storyspace.json").read_text())
            broken["storyspace"]["story_paths"][0]["source_ids"] = ["MISSING"]
            write(root / "data/storyspace.json", broken)
            failed = validate_case(load_case(root))
            self.assertFalse(failed["gates"]["storyspace_trace_pass"])
            self.assertIn("STORYSPACE_SOURCE_UNKNOWN", {item["code"] for item in failed["issues"]})

    def test_hypothesis_graph_and_source_inspector_keep_provenance_visible(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            config = json.loads((root / "case.json").read_text())
            config["script_acceptance"] = {"hypotheses_required": True}
            write(root / "case.json", config)
            write(root / "data/hypotheses.json", {
                "evidence_nodes": [{
                    "node_id": "N1", "kind": "process", "label": "Transfer process",
                    "record_refs": ["E1"], "entity_refs": ["asset"], "source_ids": ["S1"],
                }],
                "hypotheses": [{
                    "hypothesis_id": "H1", "title": "Transfer changed custody", "status": "open",
                    "about_refs": ["asset"], "record_refs": ["E1"], "source_ids": ["S1"],
                    "falsifiers": ["No custody change"], "next_evidence": ["Inventory"],
                }],
                "relations": [{
                    "relation_id": "R1", "node_id": "N1", "hypothesis_id": "H1",
                    "relation": "supports", "source_ids": ["S1"],
                }],
            })
            result = build_case(root)
            report = result["report"]
            studio = result["world_model"]["story_studio"]
            self.assertTrue(report["gates"]["hypothesis_trace_pass"], report["issues"])
            self.assertEqual(studio["hypothesis_graph"]["hypotheses"][0]["relations"][0]["relation"], "supports")
            source = studio["source_library"][0]
            self.assertEqual(source["evidence_spans"][0]["quote"], "Alice transferred the asset.")
            self.assertTrue(source["evidence_spans"][0]["exact_span"])
            reader = (root / "outputs/screenplay/STORY_STUDIO.html").read_text(encoding="utf-8")
            self.assertIn('data-evidence="', reader)
            self.assertIn("wanted.has(span.evidence_id)", reader)

            broken = json.loads((root / "data/hypotheses.json").read_text())
            broken["relations"][0]["node_id"] = "MISSING"
            write(root / "data/hypotheses.json", broken)
            failed = validate_case(load_case(root))
            self.assertFalse(failed["gates"]["hypothesis_trace_pass"])
            self.assertIn("HYPOTHESIS_EDGE_NODE_UNKNOWN", {item["code"] for item in failed["issues"]})

    def test_world_api_separates_candidate_from_agent_supported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            doc = json.loads((root / "data/events.json").read_text())
            doc["events"][0]["evidence_refs"][0]["quote"] = ""
            write(root / "data/events.json", doc)
            bundle = load_case(root)
            report = validate_case(bundle)
            model = build_world_model_api(bundle, report)
            self.assertEqual(model["completeness"]["candidate_events"], 1)
            self.assertEqual(model["completeness"]["agent_supported_events"], 0)
            self.assertEqual(model["world_views"]["agent_supported"]["current_state"]["event_history"], [])
            self.assertEqual(model["events"][0]["support"]["status"], "candidate_unsupported")

    def test_screenplay_blocks_are_traced_into_world_api(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            sources = json.loads((root / "data/sources.json").read_text())
            sources["sources"].append({
                "source_id": "S2", "citation": "Explicit screenplay source", "kind": "primary_document",
                "evidence_tier": "E5", "verification_status": "content_verified",
                "identifiers": {"archive": "A/2"}, "source_available_from": "1900",
                "independence_group": "B", "rights": {"status": "cleared"},
            })
            write(root / "data/sources.json", sources)
            write(root / "data/screenplay.json", {"screenplay": {
                "draft_id": "D1", "title": "Draft", "status": "research_draft",
                "sequences": [{"sequence_id": "SQ1", "title": "One", "act": "I", "scenes": [{
                    "scene_id": "SC1", "screen_order": 1, "title": "Transfer", "mode": "documentary",
                    "story_time": "1900", "blocks": [{
                        "block_id": "B1", "type": "voiceover", "certainty": "fact",
                        "text": "Alice transferred the asset.", "record_refs": ["E1"],
                        "source_ids": ["S2"],
                    }]
                }]}]
            }})
            result = build_case(root)
            report = result["report"]
            model = result["world_model"]
            self.assertTrue(report["gates"]["screenplay_trace_pass"], report["issues"])
            self.assertEqual(model["indices"]["record_to_blocks"]["E1"], ["B1"])
            trace = trace_world_model(model, "E1")
            self.assertEqual(trace["blocks"], ["B1"])
            block_trace = model["screenplay"]["sequences"][0]["scenes"][0]["blocks"][0]["trace"]
            self.assertTrue(block_trace["factual_voiceover_ready"])
            self.assertEqual(block_trace["source_ids"], ["S1", "S2"])
            documentary = (root / "outputs/screenplay/DOCUMENTARY_SCREENPLAY_45MIN.md").read_text(encoding="utf-8")
            self.assertIn("джерела: S1, S2", documentary)
            reader = (root / "outputs/screenplay/STORY_STUDIO.html").read_text(encoding="utf-8")
            self.assertIn('"source_ids": ["S1", "S2"]', reader)
            self.assertIn("sourceChips(sourcesForIds(block.trace?.source_ids),4)", reader)

    def test_screenplay_unknown_explicit_block_source_fails_trace_gate(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            write(root / "data/screenplay.json", {"screenplay": {
                "draft_id": "D1", "title": "Draft", "status": "research_draft",
                "sequences": [{"sequence_id": "SQ1", "title": "One", "act": "I", "scenes": [{
                    "scene_id": "SC1", "screen_order": 1, "title": "Transfer", "mode": "documentary",
                    "blocks": [{
                        "block_id": "B1", "type": "voiceover", "certainty": "fact",
                        "text": "Alice transferred the asset.", "record_refs": ["E1"],
                        "source_ids": ["MISSING"],
                    }],
                }]}],
            }})
            report = validate_case(load_case(root))
            self.assertIn("SCREENPLAY_SOURCE_UNKNOWN", {item["code"] for item in report["issues"]})
            self.assertFalse(report["gates"]["screenplay_trace_pass"])
            self.assertFalse(report["gates"]["script_ready"])

    def test_world_model_query_respects_cutoff(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            result = build_case(root)
            before = world_model_query(result["world_model"], trust_view="agent_supported", at="1899")
            after = world_model_query(result["world_model"], trust_view="agent_supported", at="1900")
            self.assertEqual(before["checkpoint"]["world_state"]["event_history"], [])
            self.assertEqual(after["checkpoint"]["world_state"]["event_history"], ["E1"])

    def test_year_replay_includes_events_through_end_of_year(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            doc = json.loads((root / "data/events.json").read_text())
            doc["events"][0]["valid_time"]["start"] = "1900-12-31"
            write(root / "data/events.json", doc)
            replay = fold_events(load_case(root), at="1900")
            self.assertEqual(replay["final_state"]["event_history"], ["E1"])

    def test_simulation_requires_noncanonical_status_and_known_sources(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            write(root / "data/simulations.json", {"simulations": [{
                "simulation_id": "SIM1", "branch_id": "branch", "diverges_from_event_id": "E1",
                "status": "canonical", "outputs": [{"phase_id": "P1", "time": "T+1",
                "world_state": "state", "decision": "gate", "evidence_basis": ["MISSING"]}]
            }]})
            report = validate_case(load_case(root))
            codes = {x["code"] for x in report["issues"]}
            self.assertIn("SIMULATION_CANON_STATUS_INVALID", codes)
            self.assertIn("SIMULATION_SOURCE_UNKNOWN", codes)

    def test_v2_fixture_requires_full_trace_and_is_script_ready(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture_v2(root)
            report = validate_case(load_case(root))
            self.assertTrue(report["gates"]["script_ready"], report["issues"])
            self.assertTrue(report["gates"]["narrative_trace_pass"])
            self.assertTrue(report["gates"]["rights_ethics_pass"])
            self.assertTrue(report["gates"]["qa_pass"])

    def test_v2_quote_not_in_snapshot_and_hash_change_are_detected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture_v2(root)
            evidence = json.loads((root / "data/evidence.json").read_text())
            evidence["evidence_items"][0]["quote"] = "Plausible but absent sentence."
            write(root / "data/evidence.json", evidence)
            (root / "artifacts/S1.txt").write_text("tampered", encoding="utf-8")
            codes = {item["code"] for item in validate_case(load_case(root))["issues"]}
            self.assertIn("EVIDENCE_QUOTE_NOT_FOUND", codes)
            self.assertIn("EVIDENCE_ARTIFACT_HASH_MISMATCH", codes)

    def test_v2_review_hash_goes_stale_after_input_change(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture_v2(root)
            events = json.loads((root / "data/events.json").read_text())
            events["events"][0]["summary"] += " corrected"
            write(root / "data/events.json", events)
            codes = {item["code"] for item in validate_case(load_case(root))["issues"]}
            self.assertIn("REVIEW_HASH_STALE", codes)

    def test_replay_has_real_cutoff_and_nonfacts_never_enter_world(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture_v2(root)
            events = json.loads((root / "data/events.json").read_text())
            future = dict(events["events"][0])
            future.update({"event_id": "E2", "valid_time": {"start": "1901"}, "recorded_at": "2027-01-01", "record_type": "fact"})
            interpretation = dict(events["events"][0])
            interpretation.update({"event_id": "I-EVENT", "record_type": "interpretation", "effects": [{"op": "set", "entity_id": "alice", "path": "/attributes/leak", "value": True}]})
            events["events"] += [future, interpretation]
            write(root / "data/events.json", events)
            replay = replay_bundle(load_case(root), "world", "1900")
            self.assertEqual(replay["included_event_ids"], ["E1"])
            self.assertNotIn("leak", replay["final_state"]["entities"]["alice"]["attributes"])

    def test_query_packet_abstains_and_returns_evidence_when_supported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture_v2(root)
            bundle = load_case(root)
            supported = query_evidence_packet(bundle, "Alice transferred asset", mode="world")
            missing = query_evidence_packet(bundle, "quantum penguin volcano", mode="world")
            self.assertEqual(supported["decision"], "evidence_packet")
            self.assertEqual(supported["evidence"][0]["evidence_id"], "EV1")
            self.assertEqual(missing["decision"], "abstain")

    def test_query_packet_excludes_unverified_legacy_citations(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            config = json.loads((root / "case.json").read_text())
            config["schema_version"] = "1.1"
            write(root / "case.json", config)
            events = json.loads((root / "data/events.json").read_text())
            events["events"][0].pop("evidence_ids", None)
            events["events"][0]["evidence_refs"] = [{
                "source_id": "S1", "locator": "", "quote": "", "verification": "unverified"
            }]
            write(root / "data/events.json", events)
            packet = query_evidence_packet(load_case(root), "Alice transferred asset", mode="world")
            self.assertEqual(packet["decision"], "abstain")
            self.assertEqual(packet["evidence"], [])
            self.assertTrue(packet["excluded_evidence"])
            self.assertIn("QUOTE_MISSING", packet["excluded_evidence"][0]["packet_eligibility"]["blockers"])

    def test_query_packet_does_not_leak_future_records(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture_v2(root)
            events = json.loads((root / "data/events.json").read_text())
            future = dict(events["events"][0])
            future.update({"event_id": "E2", "summary": "secret future finding", "valid_time": {"start": "1901"}, "evidence_ids": ["EV2"]})
            events["events"].append(future)
            write(root / "data/events.json", events)
            evidence = json.loads((root / "data/evidence.json").read_text())
            item = dict(evidence["evidence_items"][0])
            item.update({"evidence_id": "EV2", "quote": "secret future finding", "links": [{"record_id": "E2", "alignment": "direct", "review_status": "agent_verified"}]})
            evidence["evidence_items"].append(item)
            write(root / "data/evidence.json", evidence)
            packet = query_evidence_packet(load_case(root), "secret future finding", mode="world", at="1900")
            self.assertEqual(packet["decision"], "abstain")
            self.assertNotIn("E2", {item["id"] for item in packet["records"]})

    def test_world_atlas_compiles_places_routes_artworks_and_relations(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            config = json.loads((root / "case.json").read_text())
            config["focus_entity_id"] = "alice"
            config["script_acceptance"] = {"world_atlas_required": True, "artworks_required": True}
            write(root / "case.json", config)
            entities = json.loads((root / "data/entities.json").read_text())
            entities["entities"] += [
                {"entity_id": "place-a", "name": "Place A", "entity_type": "place", "attributes": {}},
                {"entity_id": "place-b", "name": "Place B", "entity_type": "place", "attributes": {}},
                {"entity_id": "work-a", "name": "Work A", "entity_type": "artwork", "attributes": {}},
            ]
            write(root / "data/entities.json", entities)
            write(root / "data/places.json", {"places": [
                {"place_id": "place-a", "name": "Place A", "coordinates": {"lat": 48.8, "lon": 2.3, "basis": "gazetteer"}, "source_ids": ["S1"]},
                {"place_id": "place-b", "name": "Place B", "coordinates": {"lat": 48.9, "lon": 2.4, "basis": "gazetteer"}, "source_ids": ["S1"]},
            ], "routes": [{"route_id": "R1", "title": "Move", "place_ids": ["place-a", "place-b"], "source_ids": ["S1"]}]})
            write(root / "data/artworks.json", {"artworks": [{
                "artwork_id": "work-a", "title": "Work A", "creator_ids": ["alice"],
                "depicted_place_ids": ["place-a"], "creation_place_ids": ["place-b"],
                "repository_ids": [], "source_ids": ["S1"], "image": {"rights_status": "review_required"},
            }]})
            write(root / "data/relations.json", {"relations": [{
                "relation_id": "REL1", "from_id": "alice", "to_id": "work-a",
                "relation_type": "created", "status": "verified", "source_ids": ["S1"],
            }]})
            result = build_case(root)
            self.assertTrue(result["report"]["gates"]["world_atlas_trace_pass"], result["report"]["issues"])
            self.assertTrue(result["report"]["gates"]["artworks_trace_pass"], result["report"]["issues"])
            atlas = result["world_model"]["story_studio"]["world_atlas"]
            self.assertEqual(len(atlas["places"]), 2)
            self.assertEqual(atlas["routes"][0]["stops"][1]["place_id"], "place-b")
            self.assertEqual(atlas["artworks"][0]["depicted_places"][0]["place_id"], "place-a")
            self.assertEqual(atlas["relations"][0]["to_node"]["label"], "Work A")

    def test_build_creates_role_aware_operator_entrypoint(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            result = build_case(root)
            cockpit = result["world_model"]["story_studio"]["operator_cockpit"]
            self.assertEqual([role["id"] for role in cockpit["roles"]], ["writer", "producer", "director"])
            self.assertIn("next_decisions", cockpit)
            self.assertTrue((root / "OPEN_CASE.html").is_file())
            self.assertTrue((root / "CASE_HOME.md").is_file())
            self.assertIn("outputs/screenplay/STORY_STUDIO.html", (root / "OPEN_CASE.html").read_text())
            studio_html = (root / "outputs/screenplay/STORY_STUDIO.html").read_text()
            for label in ("Кабінет кейсу", "Сценарист", "Продюсер", "Режисер", "Люди в русі"):
                self.assertIn(label, studio_html)

    def test_world_atlas_evidence_gate_distinguishes_verified_from_candidate(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture(root)
            config = json.loads((root / "case.json").read_text())
            config["script_acceptance"] = {
                "world_atlas_required": True,
                "world_atlas_evidence_required": True,
            }
            write(root / "case.json", config)
            entities = json.loads((root / "data/entities.json").read_text())
            entities["entities"].append({"entity_id": "place-a", "name": "Place A", "entity_type": "place", "attributes": {}})
            write(root / "data/entities.json", entities)
            write(root / "data/places.json", {"places": [{
                "place_id": "place-a", "name": "Place A", "status": "candidate",
                "coordinates": {"lat": 48.8, "lon": 2.3, "basis": "gazetteer"},
                "source_ids": ["S1"],
            }], "routes": []})
            write(root / "data/relations.json", {"relations": [{
                "relation_id": "REL1", "from_id": "alice", "to_id": "place-a",
                "relation_type": "acquaintance", "status": "candidate", "source_ids": ["S1"],
            }]})
            candidate = validate_case(load_case(root))
            self.assertTrue(candidate["gates"]["world_atlas_trace_pass"], candidate["issues"])
            self.assertIn("WORLD_CANDIDATE_EVIDENCE_MISSING", {item["code"] for item in candidate["issues"]})

            places = json.loads((root / "data/places.json").read_text())
            places["places"][0]["status"] = "verified"
            write(root / "data/places.json", places)
            verified = validate_case(load_case(root))
            self.assertFalse(verified["gates"]["world_atlas_trace_pass"])
            self.assertIn("WORLD_EVIDENCE_MISSING", {item["code"] for item in verified["issues"]})

    def test_immutable_run_and_derived_staleness(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture_v2(root)
            result = run_case(root, reason="test", operator="tester", question="Alice transferred asset")
            self.assertTrue((result["path"] / "manifest.json").is_file())
            entries = [json.loads(line) for line in (result["path"] / "audit.jsonl").read_text().splitlines()]
            self.assertEqual(verify_audit_entries(entries), (True, "ok"))
            self.assertFalse(derived_status(root)["stale"])
            events = json.loads((root / "data/events.json").read_text())
            events["events"][0]["summary"] += " changed"
            write(root / "data/events.json", events)
            self.assertTrue(derived_status(root)["stale"])

    def test_method_benchmark_reports_false_links_and_agreement(self):
        gold = {"items": [{"item_id": "A", "label": "fact", "evidence_ids": ["EV1"], "record_ids": ["E1"]}]}
        candidate = {"items": [{"item_id": "A", "label": "claim", "evidence_ids": ["EV2"], "record_ids": ["E1"]}]}
        report = evaluate(gold, candidate, gold)
        self.assertEqual(report["metrics"]["record_links"]["f1"], 1.0)
        self.assertEqual(report["metrics"]["evidence_links"]["f1"], 0.0)
        self.assertEqual(report["inter_annotator_agreement"]["cohen_kappa"], 0.0)

    def packet_case(self, root: Path) -> Path:
        case = root / "case"
        case.mkdir()
        write(case / "case.json", {"schema_version": "2.0", "case_id": "packet-case", "title": "Packet case"})
        template_data = Path(__file__).resolve().parents[2] / "templates" / "case" / "data"
        shutil.copytree(template_data, case / "data")
        return case

    def reviewed_packet(self, case: Path, packet_id: str = "packet-a", role: str = "extraction") -> Path:
        template = Path(__file__).resolve().parents[2] / "templates" / "agent_packet"
        packet = init_packet(case, template, packet_id=packet_id, role=role, operator="author-a")
        manifest = json.loads((packet / "manifest.json").read_text())
        manifest["status"] = "submitted"
        write(packet / "manifest.json", manifest)
        digest = packet_hash(packet)
        write(packet / "review.json", {
            "schema": "storypoledoc.packet-review/1.0", "packet_id": packet_id,
            "packet_hash": digest, "reviewer": "reviewer-b", "reviewed_at": "2026-07-20",
            "independent": True, "verdict": "pass", "findings": [],
        })
        return packet

    def test_case_artifact_path_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "case"
            root.mkdir()
            self.fixture_v2(root)
            outside = Path(td) / "outside.txt"
            outside.write_text("Alice transferred the asset in 1900.", encoding="utf-8")
            evidence = json.loads((root / "data/evidence.json").read_text())
            evidence["evidence_items"][0]["artifact_ref"]["text_snapshot_path"] = "../outside.txt"
            evidence["evidence_items"][0]["artifact_ref"]["sha256"] = file_sha256(outside)
            write(root / "data/evidence.json", evidence)
            codes = {item["code"] for item in validate_case(load_case(root))["issues"]}
            self.assertIn("EVIDENCE_ARTIFACT_PATH_ESCAPE", codes)

    def test_packet_template_is_domain_empty_and_role_scoped(self):
        with tempfile.TemporaryDirectory() as td:
            case = self.packet_case(Path(td))
            packet = self.reviewed_packet(case)
            status = validate_packet(packet, case)
            self.assertTrue(status["ok"], status["errors"])
            for path in (packet / "data").glob("*.json"):
                if path.name in {"screenplay.json", "storyspace.json"}:
                    continue
                payload = json.loads(path.read_text())
                for value in payload.values():
                    if isinstance(value, list):
                        self.assertEqual(value, [])

    def test_packet_rejects_self_review_stale_hash_and_holdout_leak(self):
        with tempfile.TemporaryDirectory() as td:
            case = self.packet_case(Path(td))
            packet = self.reviewed_packet(case)
            review = json.loads((packet / "review.json").read_text())
            review["reviewer"] = "author-a"
            write(packet / "review.json", review)
            self.assertIn("reviewer must differ", ";".join(validate_packet(packet, case)["errors"]))
            review["reviewer"] = "reviewer-b"
            write(packet / "review.json", review)
            sources = json.loads((packet / "data/sources.json").read_text())
            sources["sources"].append({"source_id": "S1"})
            write(packet / "data/sources.json", sources)
            self.assertIn("stale", ";".join(validate_packet(packet, case)["errors"]))
            manifest = json.loads((packet / "manifest.json").read_text())
            manifest["independence"]["holdout_access"] = "full"
            write(packet / "manifest.json", manifest)
            self.assertIn("holdout_access=none", ";".join(validate_packet(packet, case)["errors"]))

    def test_valid_packet_promotes_append_only_and_writes_receipt(self):
        with tempfile.TemporaryDirectory() as td:
            case = self.packet_case(Path(td))
            template = Path(__file__).resolve().parents[2] / "templates" / "agent_packet"
            packet = init_packet(case, template, packet_id="source-a", role="scope_corpus", operator="author-a")
            sources = json.loads((packet / "data/sources.json").read_text())
            sources["sources"].append({"source_id": "S1", "citation": "One"})
            write(packet / "data/sources.json", sources)
            manifest = json.loads((packet / "manifest.json").read_text())
            manifest["status"] = "submitted"
            write(packet / "manifest.json", manifest)
            write(packet / "review.json", {
                "schema": "storypoledoc.packet-review/1.0", "packet_id": "source-a",
                "packet_hash": packet_hash(packet), "reviewer": "reviewer-b",
                "independent": True, "verdict": "pass",
            })
            receipt = promote_packet(case, packet, operator="lead")
            self.assertEqual(receipt["promoted_counts"]["sources.json:sources"], 1)
            self.assertEqual(json.loads((case / "data/sources.json").read_text())["sources"][0]["source_id"], "S1")
            self.assertTrue((case / "research/promotion_receipts/source-a.json").is_file())
            with self.assertRaises(PacketError):
                promote_packet(case, packet, operator="lead")

    def test_promotion_collision_does_not_mutate_canonical_data(self):
        with tempfile.TemporaryDirectory() as td:
            case = self.packet_case(Path(td))
            canonical = json.loads((case / "data/sources.json").read_text())
            canonical["sources"] = [{"source_id": "S1", "citation": "Canonical"}]
            write(case / "data/sources.json", canonical)
            packet = self.reviewed_packet(case)
            incoming = json.loads((packet / "data/sources.json").read_text())
            incoming["sources"] = [{"source_id": "S1", "citation": "Collision"}]
            write(packet / "data/sources.json", incoming)
            review = json.loads((packet / "review.json").read_text())
            review["packet_hash"] = packet_hash(packet)
            write(packet / "review.json", review)
            before = (case / "data/sources.json").read_bytes()
            with self.assertRaises(PacketError):
                promote_packet(case, packet, operator="lead")
            self.assertEqual((case / "data/sources.json").read_bytes(), before)

    def test_release_manifest_detects_drift(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "code").mkdir()
            (root / "code/runtime.py").write_text("VERSION = 1\n", encoding="utf-8")
            (root / "code/__pycache__").mkdir()
            (root / "code/__pycache__/runtime.pyc").write_bytes(b"nondeterministic-cache")
            manifest = write_release_manifest(root, "test")
            self.assertNotIn("code/__pycache__/runtime.pyc", manifest["files"])
            self.assertTrue(check_release_manifest(root)["ok"])
            (root / "code/runtime.py").write_text("VERSION = 2\n", encoding="utf-8")
            status = check_release_manifest(root)
            self.assertFalse(status["ok"])
            self.assertIn("changed files", ";".join(status["errors"]))

    def test_run_records_agent_execution_process_and_full_code_set(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture_v2(root)
            result = run_case(root, reason="agent test", operator="tester", execution_kind="agent")
            manifest = result["manifest"]
            self.assertTrue(manifest["agent_execution"])
            self.assertEqual(manifest["execution_kind"], "agent")
            self.assertIn("method_benchmark.py", manifest["code"])
            self.assertIn("storypoledoc_packets.py", manifest["code"])
            self.assertIn("storypoledoc_release.py", manifest["code"])
            self.assertIn("promotion_receipts", manifest["process"])
            self.assertEqual(manifest["evidence_artifacts"][0]["seal_mode"], "hash_only")

    def test_run_copy_mode_seals_evidence_artifact(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.fixture_v2(root)
            evidence = json.loads((root / "data/evidence.json").read_text())
            evidence["evidence_items"][0]["artifact_ref"]["seal_mode"] = "copy"
            write(root / "data/evidence.json", evidence)
            result = run_case(root, reason="copy test", operator="tester")
            record = result["manifest"]["evidence_artifacts"][0]
            self.assertEqual(record["seal_mode"], "copy")
            self.assertTrue((result["path"] / record["sealed_path"]).is_file())

    def test_singleton_promotion_cannot_overwrite_storyspace(self):
        with tempfile.TemporaryDirectory() as td:
            case = self.packet_case(Path(td))
            canonical_path = case / "data/storyspace.json"
            canonical = json.loads(canonical_path.read_text())
            canonical["storyspace"]["story_paths"] = [{"path_id": "P-CANON"}]
            write(canonical_path, canonical)
            template = Path(__file__).resolve().parents[2] / "templates" / "agent_packet"
            packet = init_packet(case, template, packet_id="narrative-a", role="narrative", operator="author-a")
            incoming_path = packet / "data/storyspace.json"
            incoming = json.loads(incoming_path.read_text())
            incoming["storyspace"]["story_paths"] = [{"path_id": "P-NEW"}]
            write(incoming_path, incoming)
            manifest = json.loads((packet / "manifest.json").read_text())
            manifest["status"] = "submitted"
            write(packet / "manifest.json", manifest)
            write(packet / "review.json", {
                "schema": "storypoledoc.packet-review/1.0", "packet_id": "narrative-a",
                "packet_hash": packet_hash(packet), "reviewer": "reviewer-b",
                "independent": True, "verdict": "pass",
            })
            before = canonical_path.read_bytes()
            with self.assertRaises(PacketError):
                promote_packet(case, packet, operator="lead")
            self.assertEqual(canonical_path.read_bytes(), before)

    def test_packet_cannot_expand_role_or_promote_comparison(self):
        with tempfile.TemporaryDirectory() as td:
            case = self.packet_case(Path(td))
            template = Path(__file__).resolve().parents[2] / "templates" / "agent_packet"
            packet = init_packet(case, template, packet_id="scope-a", role="scope_corpus", operator="author-a")
            manifest = json.loads((packet / "manifest.json").read_text())
            manifest["status"] = "submitted"
            manifest["allowed_data_files"].append("events.json")
            write(packet / "manifest.json", manifest)
            status = validate_packet(packet, case, require_review=False)
            self.assertIn("expands", ";".join(status["errors"]))

            comparison = init_packet(
                case, template, packet_id="comparison-a", role="comparison",
                operator="author-a", holdout_access="full",
            )
            comparison_manifest = json.loads((comparison / "manifest.json").read_text())
            comparison_manifest["status"] = "submitted"
            write(comparison / "manifest.json", comparison_manifest)
            write(comparison / "review.json", {
                "schema": "storypoledoc.packet-review/1.0", "packet_id": "comparison-a",
                "packet_hash": packet_hash(comparison), "reviewer": "reviewer-b",
                "independent": True, "verdict": "pass",
            })
            with self.assertRaises(PacketError):
                promote_packet(case, comparison, operator="lead")

    def test_case_release_pin_mismatch_is_fail_closed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "system"
            case = Path(td) / "case"
            (root / "code").mkdir(parents=True)
            (root / "code/runtime.py").write_text("VERSION = 1\n", encoding="utf-8")
            write_release_manifest(root, "test")
            case.mkdir()
            write(case / "case.json", {
                "case_id": "case", "experiment": {"enforce_frozen_release": True},
                "system_release": {"release_id": "wrong", "release_hash": "wrong"},
            })
            status = verify_case_release(case, root, "test")
            self.assertFalse(status["ok"])
            self.assertIn("differs", ";".join(status["errors"]))


if __name__ == "__main__":
    unittest.main()
