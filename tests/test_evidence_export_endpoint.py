import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from app.filters import FilterManager
from app.filters.educational import EducationalFilter
from tests.test_educational_filter_integration import FakeClassifier, artificial_fragments


class SimulatedVideoSource:
    async def search_videos(self, _query, video_duration=None):
        return [
            {
                "id": "low",
                "title": "Resultado baixo",
                "transcript_language": "pt-BR",
                "transcript_fragments": artificial_fragments(3, "Baixo"),
            },
            {
                "id": "unavailable",
                "title": "Sem transcrição",
                "transcript_status": "unsupported_language",
                "transcript_language": "en",
                "transcript_fragments": [],
            },
        ]


class SimulatedThreeVideoSource:
    """Fonte sintética para validar a evidência de uma pesquisa completa."""

    async def search_videos(self, _query, video_duration=None):
        return [
            {
                "id": "low",
                "title": "Resultado baixo sintético",
                "transcript_language": "pt-BR",
                "transcript_fragments": artificial_fragments(9, "Baixo"),
            },
            {
                "id": "high",
                "title": "Resultado alto sintético",
                "transcript_language": "pt-BR",
                "transcript_fragments": artificial_fragments(9, "Alto"),
            },
            {
                "id": "unavailable",
                "title": "Sem transcrição sintético",
                "transcript_status": "unsupported_language",
                "transcript_language": "en",
                "transcript_fragments": [],
            },
        ]


class FailingExporter:
    def export(self, **_kwargs):
        from app.services.evidence_exporter import EvidenceExportError

        raise EvidenceExportError("falha interna que não deve ir para a resposta")


class EvidenceExportEndpointTests(unittest.TestCase):
    def manager(self):
        manager = FilterManager()
        manager.register_filter(
            "Educacional",
            EducationalFilter(
                classifier=FakeClassifier(
                    labeler=lambda _text, _index: False,
                    score_provider=lambda _text, _index, _label: 0.1,
                )
            ),
        )
        return manager

    def search(self, **kwargs):
        from app.api.endpoints.videos import search_videos

        defaults = {
            "query": "consulta simulada",
            "filter_weights": json.dumps({"Educacional": {"weight": 1.0}}),
            "video_source": SimulatedVideoSource(),
            "manager": self.manager(),
        }
        defaults.update(kwargs)
        return asyncio.run(search_videos(**defaults))

    def test_normal_search_keeps_current_response_shape_when_export_is_false(self):
        result = self.search(export_evidence=False)

        self.assertEqual(set(result), {"videos", "total"})
        self.assertEqual(result["total"], 2)
        self.assertEqual([video["id"] for video in result["videos"]], ["low", "unavailable"])

    def test_enabled_export_uses_same_candidate_and_filtered_orders(self):
        from app.services.evidence_exporter import EvidenceExporter

        with tempfile.TemporaryDirectory() as directory:
            result = self.search(
                export_evidence=True,
                evidence_settings=SimpleNamespace(
                    EVIDENCE_EXPORT_ENABLED=True,
                    EVIDENCE_EXPORT_ACCESS_TOKEN="local-token",
                ),
                evidence_exporter=EvidenceExporter(Path(directory)),
                evidence_access_token="local-token",
            )
            export = result["evidence_export"]
            document = json.loads((Path(directory) / export["filename"]).read_text("utf-8"))

        self.assertEqual(export["status"], "created")
        self.assertTrue(export["execution_id"])
        self.assertEqual(document["candidate_order"], ["low", "unavailable"])
        self.assertEqual(document["filtered_order"], ["low", "unavailable"])
        self.assertEqual([video["id"] for video in result["videos"]], document["filtered_order"])

    def test_disabled_export_keeps_results_and_does_not_create_a_file(self):
        with tempfile.TemporaryDirectory() as directory:
            from app.services.evidence_exporter import EvidenceExporter

            result = self.search(
                export_evidence=True,
                evidence_settings=SimpleNamespace(
                    EVIDENCE_EXPORT_ENABLED=False,
                    EVIDENCE_EXPORT_ACCESS_TOKEN="local-token",
                ),
                evidence_exporter=EvidenceExporter(Path(directory)),
                evidence_access_token="local-token",
            )
            self.assertEqual(list(Path(directory).iterdir()), [])

        self.assertEqual(result["total"], 2)
        self.assertEqual(result["evidence_export"], {
            "status": "disabled",
            "execution_id": None,
            "filename": None,
        })

    def test_export_failure_keeps_results_and_hides_internal_error(self):
        result = self.search(
            export_evidence=True,
            evidence_settings=SimpleNamespace(
                EVIDENCE_EXPORT_ENABLED=True,
                EVIDENCE_EXPORT_ACCESS_TOKEN="local-token",
            ),
            evidence_exporter=FailingExporter(),
            evidence_access_token="local-token",
        )

        self.assertEqual(result["total"], 2)
        self.assertEqual(result["evidence_export"], {
            "status": "failed",
            "execution_id": None,
            "filename": None,
        })
        self.assertNotIn("falha interna", json.dumps(result, ensure_ascii=False))

    def test_export_requires_the_configured_access_token(self):
        with tempfile.TemporaryDirectory() as directory:
            from app.services.evidence_exporter import EvidenceExporter

            result = self.search(
                export_evidence=True,
                evidence_settings=SimpleNamespace(
                    EVIDENCE_EXPORT_ENABLED=True,
                    EVIDENCE_EXPORT_ACCESS_TOKEN="local-token",
                ),
                evidence_exporter=EvidenceExporter(Path(directory)),
                evidence_access_token="wrong-token",
            )
            self.assertEqual(list(Path(directory).iterdir()), [])

        self.assertEqual(result["evidence_export"], {
            "status": "unauthorized",
            "execution_id": None,
            "filename": None,
        })

    def test_three_synthetic_videos_export_same_execution_data(self):
        """A evidência mantém candidatos, ordenação, frases e indisponibilidade."""
        from app.services.evidence_exporter import EvidenceExporter

        manager = FilterManager()
        manager.register_filter(
            "Educacional",
            EducationalFilter(
                classifier=FakeClassifier(
                    labeler=lambda text, _index: text.startswith("Alto"),
                    score_provider=lambda text, _index, _label: (
                        0.9 if text.startswith("Alto") else 0.2
                    ),
                )
            ),
        )
        with tempfile.TemporaryDirectory() as directory:
            result = self.search(
                video_source=SimulatedThreeVideoSource(),
                manager=manager,
                export_evidence=True,
                evidence_settings=SimpleNamespace(
                    EVIDENCE_EXPORT_ENABLED=True,
                    EVIDENCE_EXPORT_ACCESS_TOKEN="local-token",
                ),
                evidence_exporter=EvidenceExporter(Path(directory)),
                evidence_access_token="local-token",
            )
            export = result["evidence_export"]
            document = json.loads((Path(directory) / export["filename"]).read_text("utf-8"))

        self.assertEqual(result["total"], 3)
        self.assertEqual(document["candidate_order"], ["low", "high", "unavailable"])
        self.assertEqual([video["id"] for video in result["videos"]], ["high", "low", "unavailable"])
        self.assertEqual(document["filtered_order"], ["high", "low", "unavailable"])
        self.assertEqual(export["execution_id"], document["execution_id"])

        analyzed = {video["id"]: video["analysis"] for video in document["videos"]}
        self.assertEqual(analyzed["high"]["individual_results"][0]["start"], 0.0)
        self.assertGreater(analyzed["high"]["educational_score"], analyzed["low"]["educational_score"])
        self.assertIsNone(analyzed["unavailable"]["educational_score"])
        self.assertEqual(analyzed["unavailable"]["individual_results"], [])


if __name__ == "__main__":
    unittest.main()
