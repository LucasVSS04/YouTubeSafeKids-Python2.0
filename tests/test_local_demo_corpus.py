"""Dados artificiais apenas para testar o contrato; nunca evidência científica."""
import asyncio
import copy
import json
from pathlib import Path
import tempfile
import unittest


def write_fixture(root, count=3):
    folder = Path(root) / "fixture"
    folder.mkdir(exist_ok=True)
    videos = []
    for index in range(count):
        video_id = f"fixture{index:04d}"
        segments = [
            {"text": f"Frase artificial {j}.", "start": j * 10.25, "duration": 2.5}
            for j in range(12)
        ]
        (folder / f"{video_id}.json").write_text(json.dumps({
            "video_id": video_id, "segments": segments,
        }), encoding="utf-8")
        videos.append({
            "id": video_id, "url": f"https://www.youtube.com/watch?v={video_id}",
            "title": f"Fixture {index}", "channel_title": "Canal artificial",
            "original_position": index + 1,
            "metadata_collected_at": "2026-10-14T10:00:00-03:00",
            "metadata": {"duration": "PT2M", "duration_seconds": 120,
                         "thumbnail": "https://i.ytimg.com/remote.jpg"},
            "transcript": {
                "status": "ok", "file": f"{video_id}.json",
                "provenance": {
                    "source": "synthetic_test_fixture", "language": "pt-BR",
                    "obtained_at": "2026-10-14T11:00:00-03:00",
                    "method": "unit_test", "authorized": True,
                    "timestamps_reliable": True, "is_complete": True,
                },
            },
        })
    manifest = {
        "schema_version": 1, "corpus_id": "fixture", "version": "1",
        "query": "Consulta artificial", "collected_at": "2026-10-14T10:00:00-03:00",
        "collection_method": "unit_test", "videos": videos,
    }
    save_manifest(folder, manifest)
    return folder, manifest


def save_manifest(folder, manifest):
    (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


class LocalDemoCorpusTests(unittest.TestCase):
    def source(self, root):
        from app.services.local_demo_corpus import LocalDemoCorpus
        return LocalDemoCorpus(root)

    def test_full_corpus_association_timestamps_and_original_order(self):
        with tempfile.TemporaryDirectory() as root:
            folder, manifest = write_fixture(root, 12)
            manifest["videos"].reverse()
            save_manifest(folder, manifest)
            source = self.source(root)
            videos = asyncio.run(source.search_videos("  CONSULTA   artificial "))
            self.assertEqual(len(videos), 12)
            self.assertEqual(videos[0]["id"], "fixture0000")
            self.assertEqual(videos[-1]["original_position"], 12)
            self.assertEqual(videos[0]["transcript_fragments"][1], {
                "text": "Frase artificial 1.", "start": 10.25, "duration": 2.5,
            })
            self.assertEqual(videos[0]["thumbnail"], "")
            self.assertEqual(len(videos[0]["transcript_provenance"]["sha256"]), 64)
            self.assertEqual(source.source_context["corpus"]["version"], "1")
            self.assertNotIn("final_score", videos[0])

    def test_unknown_query_never_falls_back_and_ambiguous_query_fails(self):
        from app.services.local_demo_corpus import CorpusNotFoundError, CorpusValidationError
        with tempfile.TemporaryDirectory() as root:
            folder, manifest = write_fixture(root)
            with self.assertRaises(CorpusNotFoundError):
                asyncio.run(self.source(root).search_videos("Outra consulta"))
            other = Path(root) / "other"
            other.mkdir()
            save_manifest(other, manifest)
            with self.assertRaises(CorpusValidationError):
                asyncio.run(self.source(root).search_videos("Consulta artificial"))

    def test_rejects_malformed_manifest_and_transcript(self):
        from app.services.local_demo_corpus import CorpusValidationError
        mutations = [
            lambda m: m.update(schema_version=2),
            lambda m: m.update(collected_at="2026-10-14"),
            lambda m: m["videos"][0].update(id="bad"),
            lambda m: m["videos"].append(copy.deepcopy(m["videos"][0])),
            lambda m: m["videos"][0].update(url="https://www.youtube.com/watch?v=other000000"),
            lambda m: m["videos"][1].update(original_position=1),
            lambda m: m["videos"][0].update(final_score=0.9),
            lambda m: m["videos"][0]["metadata"].update(educational_score=0.8),
            lambda m: m["videos"][0]["transcript"].update(file="../outside.json"),
            lambda m: m["videos"][0]["transcript"]["provenance"].update(authorized=False),
            lambda m: m["videos"][0]["transcript"]["provenance"].pop("method"),
            lambda m: m["videos"][0]["transcript"].update(file="absent.json"),
            lambda m: m["videos"][0]["transcript"].update(status=[]),
            lambda m: m["videos"][0]["transcript"].update(status="unavailable", file=None),
        ]
        for mutate in mutations:
            with self.subTest(mutate=mutate), tempfile.TemporaryDirectory() as root:
                folder, manifest = write_fixture(root)
                mutate(manifest)
                save_manifest(folder, manifest)
                with self.assertRaises(CorpusValidationError):
                    asyncio.run(self.source(root).search_videos("Consulta artificial"))
        for bad in [
            {"video_id": "fixture0001", "segments": []},
            {"video_id": "fixture0000", "segments": [{"text": "Texto", "start": -1, "duration": 2}]},
            {"video_id": "fixture0000", "segments": [{"text": "Texto", "start": 1, "duration": True}]},
            {"video_id": "fixture0000", "segments": [{"text": "Texto", "start": 1, "duration": float("nan")}]},
        ]:
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as root:
                folder, _ = write_fixture(root)
                (folder / "fixture0000.json").write_text(json.dumps(bad), encoding="utf-8")
                with self.assertRaises(CorpusValidationError):
                    asyncio.run(self.source(root).search_videos("Consulta artificial"))

    def test_untimed_and_unavailable_transcripts_do_not_invent_regions(self):
        from app.filters.educational import EducationalFilter
        with tempfile.TemporaryDirectory() as root:
            folder, manifest = write_fixture(root)
            transcript = manifest["videos"][0]["transcript"]
            transcript["provenance"].update(timestamps_reliable=False,
                limitation="Ferramenta não oferece timestamps")
            (folder / "fixture0000.json").write_text(json.dumps({
                "video_id": "fixture0000", "text": "Texto artificial sem tempos.",
            }), encoding="utf-8")
            manifest["videos"][1]["transcript"].update(status="unavailable", file=None)
            manifest["videos"][1]["transcript"]["provenance"]["limitation"] = "Não disponível na fonte"
            save_manifest(folder, manifest)
            videos = asyncio.run(self.source(root).search_videos("Consulta artificial"))
            self.assertEqual(videos[0]["transcript_status"], "timestamps_unavailable")
            for video in videos[:2]:
                self.assertEqual(video["transcript_fragments"], [])
                analysis = EducationalFilter(classifier_factory=lambda: self.fail("inference without times")).process(video)
                self.assertIsNone(analysis["educational_score"])
                self.assertEqual(analysis["individual_results"], [])

    def test_list_queries_and_empty_corpus_directory(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(self.source(root).list_corpora(), [])
            write_fixture(root, 11)
            available = self.source(root).list_corpora()
            self.assertEqual(available[0]["query"], "Consulta artificial")
            self.assertEqual(available[0]["video_count"], 11)
