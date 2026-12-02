import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class EvidenceExporterTests(unittest.TestCase):
    def test_export_configuration_is_disabled_by_default(self):
        from app.core.config import Settings

        settings = Settings(_env_file=None)

        self.assertFalse(settings.EVIDENCE_EXPORT_ENABLED)
        self.assertEqual(settings.EVIDENCE_EXPORT_DIR, "artifacts/evidence_exports")

    def candidate_videos(self):
        return [
            {
                "id": "first-video",
                "title": "Primeiro vídeo",
                "channel_title": "Canal A",
                "transcript_status": "ok",
                "internal_token": "must-not-export",
            },
            {
                "id": "unavailable-video",
                "title": "Vídeo sem transcrição",
                "channel_title": "Canal B",
                "transcript_status": "unsupported_language",
            },
        ]

    def processed_videos(self):
        return [
            {
                "id": "first-video",
                "title": "Primeiro vídeo",
                "channel_title": "Canal A",
                "final_score": 0.6666666666666666,
                "filter_results": {
                    "Educacional": {
                        "status": "ok",
                        "educational_score": 0.6666666666666666,
                        "educational_score_percentage": 66.66666666666666,
                        "sampling_strategy": "stratified",
                        "analyzed_sentences": 3,
                        "selected_region_counts": {
                            "start": 1,
                            "middle": 1,
                            "end": 1,
                        },
                        "regional_scores": {
                            "start": {
                                "status": "ok",
                                "analyzed_sentences": 1,
                                "score": 0.2,
                                "score_percentage": 20.0,
                            },
                            "middle": {
                                "status": "ok",
                                "analyzed_sentences": 1,
                                "score": 0.8,
                                "score_percentage": 80.0,
                            },
                            "end": {
                                "status": "ok",
                                "analyzed_sentences": 1,
                                "score": 1.0,
                                "score_percentage": 100.0,
                            },
                        },
                        "individual_results": [
                            {
                                "index": 0,
                                "text": "Frase inicial.",
                                "start": 0.0,
                                "end": 5.0,
                                "region": "start",
                                "predicted_id": 0,
                                "predicted_label": "Não educacional",
                                "educational_class_score": 0.2,
                            },
                            {
                                "index": 1,
                                "text": "Frase intermediária.",
                                "start": 50.0,
                                "end": 55.0,
                                "region": "middle",
                                "predicted_id": 1,
                                "predicted_label": "Educacional",
                                "educational_class_score": 0.8,
                            },
                            {
                                "index": 2,
                                "text": "Frase final.",
                                "start": 95.0,
                                "end": 100.0,
                                "region": "end",
                                "predicted_id": 1,
                                "predicted_label": "Educacional",
                                "educational_class_score": 1.0,
                            },
                        ],
                    }
                },
            },
            {
                "id": "unavailable-video",
                "title": "Vídeo sem transcrição",
                "transcript_status": "unsupported_language",
                "transcript_language": "en",
                "filter_results": {
                    "Educacional": {
                        "status": "unsupported_language",
                        "educational_score": None,
                        "educational_score_percentage": None,
                        "analyzed_sentences": 0,
                        "selected_region_counts": {
                            "start": 0,
                            "middle": 0,
                            "end": 0,
                        },
                        "regional_scores": {
                            region: {
                                "status": "no_sentences",
                                "analyzed_sentences": 0,
                                "score": None,
                                "score_percentage": None,
                            }
                            for region in ("start", "middle", "end")
                        },
                        "individual_results": [],
                    }
                },
            },
        ]

    def test_export_preserves_orders_scores_and_unavailable_state(self):
        from app.services.evidence_exporter import EvidenceExporter

        with tempfile.TemporaryDirectory() as directory:
            result = EvidenceExporter(Path(directory)).export(
                query="consulta de teste",
                candidates=self.candidate_videos(),
                processed_videos=self.processed_videos(),
                sampling_strategy="stratified",
                model={"checkpoint": "bertimbau-test"},
            )
            document = json.loads((Path(directory) / result.filename).read_text("utf-8"))

        self.assertEqual(document["query"], "consulta de teste")
        self.assertEqual(document["candidate_order"], ["first-video", "unavailable-video"])
        self.assertEqual(document["filtered_order"], ["first-video", "unavailable-video"])
        first = document["videos"][0]
        unavailable = document["videos"][1]
        self.assertEqual(first["url"], "https://www.youtube.com/watch?v=first-video")
        self.assertEqual(first["analysis"]["educational_score"], 0.6666666666666666)
        self.assertTrue(
            math.isclose(
                first["analysis"]["educational_score"],
                0.6666666666666666,
                rel_tol=0,
                abs_tol=0,
            )
        )
        self.assertEqual(len(first["analysis"]["individual_results"]), 3)
        self.assertIsNone(unavailable["analysis"]["educational_score"])
        self.assertEqual(unavailable["analysis"]["status"], "unsupported_language")
        self.assertNotIn("internal_token", json.dumps(document, ensure_ascii=False))

    def test_export_rejects_inconsistent_global_score_without_publishing_json(self):
        from app.services.evidence_exporter import EvidenceExportError, EvidenceExporter

        invalid = self.processed_videos()
        invalid[0]["filter_results"]["Educacional"]["educational_score"] = 0.5
        with tempfile.TemporaryDirectory() as directory:
            export_dir = Path(directory)
            with self.assertRaises(EvidenceExportError):
                EvidenceExporter(export_dir).export(
                    query="teste",
                    candidates=self.candidate_videos(),
                    processed_videos=invalid,
                    sampling_strategy="stratified",
                    model=None,
                )
            self.assertEqual(list(export_dir.glob("*.json")), [])

    def test_export_rejects_inconsistent_regional_sentence_count(self):
        from app.services.evidence_exporter import EvidenceExportError, EvidenceExporter

        invalid = self.processed_videos()
        invalid[0]["filter_results"]["Educacional"]["regional_scores"]["start"][
            "analyzed_sentences"
        ] = 2
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(EvidenceExportError):
                EvidenceExporter(Path(directory)).export(
                    query="teste",
                    candidates=self.candidate_videos(),
                    processed_videos=invalid,
                    sampling_strategy="stratified",
                    model=None,
                )

    def test_atomic_write_failure_does_not_publish_partial_json(self):
        from app.services.evidence_exporter import EvidenceExportError, EvidenceExporter

        with tempfile.TemporaryDirectory() as directory:
            export_dir = Path(directory)
            with patch("app.services.evidence_exporter.os.replace", side_effect=OSError("falha")):
                with self.assertRaises(EvidenceExportError):
                    EvidenceExporter(export_dir).export(
                        query="teste",
                        candidates=self.candidate_videos(),
                        processed_videos=self.processed_videos(),
                        sampling_strategy="stratified",
                        model=None,
                    )
            self.assertEqual(list(export_dir.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
