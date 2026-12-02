import json
from pathlib import Path
import socket
import tempfile
from unittest.mock import patch
import unittest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.endpoints.videos import router, get_filter_manager
from app.core.config import Settings, get_settings
from app.filters import FilterManager
from app.filters.educational import EducationalFilter
from tests.test_educational_filter_integration import FakeClassifier
from tests.test_local_demo_corpus import write_fixture, save_manifest


class LocalEndpointTests(unittest.TestCase):
    def test_export_rejects_local_phrase_not_matching_registered_segments(self):
        from app.services.evidence_exporter import EvidenceExporter, EvidenceExportError
        from app.services.local_demo_corpus import LocalDemoCorpus
        with tempfile.TemporaryDirectory() as root:
            write_fixture(root, 1)
            source = LocalDemoCorpus(root)
            candidates = source.load_corpus("Consulta artificial")
            manager = FilterManager()
            manager.register_filter("Educacional", EducationalFilter(classifier=FakeClassifier()))
            processed = manager.process_video(candidates[0], {"Educacional": {"weight": 1}})
            processed["filter_results"]["Educacional"]["individual_results"][0]["text"] = "Texto que não pertence à entrada"
            export_dir = Path(root) / "exports"
            with self.assertRaises(EvidenceExportError):
                EvidenceExporter(export_dir).export(query="Consulta artificial", candidates=candidates,
                    processed_videos=[processed], sampling_strategy="stratified", model=None,
                    source_context=source.source_context)
            self.assertFalse(export_dir.exists())

    def test_http_local_inference_sorting_export_and_display_selection_without_network(self):
        with tempfile.TemporaryDirectory() as root:
            write_fixture(root, 12)
            settings = Settings(_env_file=None, DEMO_CORPUS_DIR=root,
                EVIDENCE_EXPORT_ENABLED=True, EVIDENCE_EXPORT_DIR=str(Path(root) / "exports"),
                EVIDENCE_EXPORT_ACCESS_TOKEN="fixture-access")
            manager = FilterManager()
            # A different value per video proves computed ranking, including unseen cards.
            calls = []
            def score(text, index, label):
                calls.append(text)
                return 0.1 + (len(calls) // 10) * 0.05
            manager.register_filter("Educacional", EducationalFilter(
                classifier=FakeClassifier(score_provider=score)))
            app = FastAPI()
            app.include_router(router, prefix="/videos")
            app.dependency_overrides[get_settings] = lambda: settings
            app.dependency_overrides[get_filter_manager] = lambda: manager
            with TestClient(app) as client, patch("socket.socket.connect", side_effect=AssertionError("network")), patch(
                "app.core.youtube.YouTubeAPI", side_effect=AssertionError("YouTube constructor")):
                listed = client.get("/videos/corpora/")
                self.assertEqual(listed.status_code, 200)
                self.assertEqual(listed.json()[0]["corpus_id"], "fixture")
                response = client.get("/videos/search/", params={"query": "Consulta artificial",
                    "mode": "local", "filter_weights": '{"Educacional":{"weight":1}}',
                    "export_evidence": "true"}, headers={"X-Evidence-Export-Token": "fixture-access"})
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                self.assertEqual(result["total"], 12)
                self.assertEqual(len(calls), 108)
                self.assertEqual(result["source"]["candidate_source"], "local")
                self.assertEqual(set(result["display_order"]), {"fixture0000", "fixture0001", "fixture0002"})
                self.assertEqual(result["videos"][0]["id"], "fixture0011")
                export = result["evidence_export"]
                self.assertEqual(export["status"], "created")
                doc = json.loads((Path(root) / "exports" / export["filename"]).read_text("utf-8"))
                self.assertEqual(doc["candidate_source"], "local")
                self.assertEqual(doc["corpus"]["corpus_id"], "fixture")
                self.assertEqual(len(doc["candidate_order"]), 12)
                self.assertEqual(doc["filtered_order"][0], "fixture0011")
                self.assertEqual(doc["display_order"], result["display_order"])
                self.assertEqual(doc["evidence_export_id"], export["execution_id"])
                self.assertEqual(doc["videos"][0]["transcript_provenance"]["source"], "synthetic_test_fixture")
                self.assertEqual(doc["videos"][0]["analysis"]["individual_results"][0]["start"], 0.0)
                self.assertEqual(doc["videos"][0]["analysis"]["individual_results"][0]["source_fragment_indices"], [0])
                missing = client.get("/videos/search/", params={"query": "Not registered", "mode": "local", "filter_weights": "{}"})
                self.assertEqual(missing.status_code, 404)
                invalid = client.get("/videos/search/", params={"query": "Consulta artificial", "mode": "oops", "filter_weights": "{}"})
                self.assertEqual(invalid.status_code, 422)

    def test_unavailable_local_inputs_export_without_classification_or_zero_scores(self):
        with tempfile.TemporaryDirectory() as root:
            folder, manifest = write_fixture(root)
            for entry in manifest["videos"]:
                entry["transcript"].update(status="unavailable", file=None)
                entry["transcript"]["provenance"]["limitation"] = "Não disponível na fonte"
            save_manifest(folder, manifest)
            manager = FilterManager()
            def forbidden_classifier():
                raise AssertionError("Não deve haver inferência sem transcrição")
            manager.register_filter("Educacional", EducationalFilter(classifier_factory=forbidden_classifier))
            settings = Settings(_env_file=None, DEMO_CORPUS_DIR=root,
                EVIDENCE_EXPORT_ENABLED=True, EVIDENCE_EXPORT_DIR=str(Path(root) / "exports"),
                EVIDENCE_EXPORT_ACCESS_TOKEN="fixture-access")
            app = FastAPI()
            app.include_router(router)
            app.dependency_overrides[get_settings] = lambda: settings
            app.dependency_overrides[get_filter_manager] = lambda: manager
            with TestClient(app) as client, patch("socket.socket.connect", side_effect=AssertionError("network")):
                result = client.get("/search/", params={"query": "Consulta artificial", "mode": "local",
                    "filter_weights": '{"Educacional":{"weight":1}}', "export_evidence": "true"},
                    headers={"X-Evidence-Export-Token": "fixture-access"}).json()
                self.assertEqual(result["evidence_export"]["status"], "created")
                self.assertEqual(result["display_order"], ["fixture0000", "fixture0001", "fixture0002"])
                for video in result["videos"]:
                    self.assertIsNone(video["final_score"])
                    self.assertEqual(video["filter_results"]["Educacional"]["status"], "no_transcript")
                document = json.loads((Path(root) / "exports" / result["evidence_export"]["filename"]).read_text("utf-8"))
                self.assertTrue(all(v["analysis"]["educational_score"] is None for v in document["videos"]))
