import asyncio
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class BackendInitializationTests(unittest.TestCase):
    def test_settings_do_not_require_external_credentials(self):
        from app.core.config import Settings

        settings = Settings(_env_file=None)

        self.assertIsNone(settings.YOUTUBE_API_KEY)
        self.assertIsNone(settings.HUGGINGFACE_HUB_TOKEN)

    def test_default_settings_ignore_credentials_from_repository_dotenv(self):
        from app.core.config import Settings

        sanitized_environment = {
            name: value
            for name, value in os.environ.items()
            if name not in {"YOUTUBE_API_KEY", "HUGGINGFACE_HUB_TOKEN"}
        }
        original_directory = Path.cwd()
        with tempfile.TemporaryDirectory() as temporary_directory:
            Path(temporary_directory, ".env").write_text(
                "YOUTUBE_API_KEY=legacy-repository-key\n"
                "HUGGINGFACE_HUB_TOKEN=legacy-repository-token\n",
                encoding="utf-8",
            )
            try:
                os.chdir(temporary_directory)
                with patch.dict(os.environ, sanitized_environment, clear=True):
                    settings = Settings()
            finally:
                os.chdir(original_directory)

        self.assertIsNone(settings.YOUTUBE_API_KEY)
        self.assertIsNone(settings.HUGGINGFACE_HUB_TOKEN)

    def test_settings_accept_a_youtube_key_from_the_process_environment(self):
        from app.core.config import Settings

        with patch.dict(
            os.environ,
            {"YOUTUBE_API_KEY": "own-external-test-key"},
            clear=True,
        ):
            settings = Settings()

        self.assertEqual(settings.YOUTUBE_API_KEY, "own-external-test-key")

    def test_backend_import_registers_only_educational_without_external_models(self):
        script = """
import sys
from unittest.mock import patch

with patch(
    'transformers.AutoModelForSequenceClassification.from_pretrained',
    side_effect=AssertionError('modelo externo carregado'),
), patch(
    'transformers.AutoTokenizer.from_pretrained',
    side_effect=AssertionError('tokenizador externo carregado'),
), patch(
    'huggingface_hub.login',
    side_effect=AssertionError('autenticação externa executada'),
):
    import app.main as backend
    assert list(backend.filter_manager.get_all_filters()) == ['Educacional']
    forbidden = {
        'app.filters.toxicity',
        'app.filters.sentiment',
        'app.filters.inappropriate',
        'app.filters.sensitive',
    }
    assert forbidden.isdisjoint(sys.modules)
print('backend-import-ok')
"""
        environment = os.environ.copy()
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["YOUTUBE_API_KEY"] = ""
        environment["HUGGINGFACE_HUB_TOKEN"] = ""

        completed = subprocess.run(
            [sys.executable, "-c", script],
            cwd=PROJECT_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("backend-import-ok", completed.stdout)

    def test_wildcard_filter_import_does_not_resolve_legacy_models(self):
        script = """
import sys
from unittest.mock import patch

with patch(
    'transformers.AutoModelForSequenceClassification.from_pretrained',
    side_effect=AssertionError('modelo externo carregado'),
), patch(
    'transformers.AutoTokenizer.from_pretrained',
    side_effect=AssertionError('tokenizador externo carregado'),
), patch(
    'huggingface_hub.login',
    side_effect=AssertionError('autenticação externa executada'),
):
    from app.filters import *
    assert FilterManager is not None
    forbidden = {
        'app.filters.toxicity',
        'app.filters.sentiment',
        'app.filters.inappropriate',
        'app.filters.sensitive',
    }
    assert forbidden.isdisjoint(sys.modules)
print('safe-wildcard-ok')
"""
        environment = os.environ.copy()
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        completed = subprocess.run(
            [sys.executable, "-c", script],
            cwd=PROJECT_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("safe-wildcard-ok", completed.stdout)

    def test_direct_legacy_module_imports_do_not_authenticate_or_load_models(self):
        script = """
import importlib
from unittest.mock import patch

with patch(
    'transformers.AutoModelForSequenceClassification.from_pretrained',
    side_effect=AssertionError('modelo externo carregado'),
), patch(
    'transformers.AutoTokenizer.from_pretrained',
    side_effect=AssertionError('tokenizador externo carregado'),
), patch(
    'huggingface_hub.login',
    side_effect=AssertionError('autenticação externa executada'),
):
    for name in (
        'app.filters.toxicity',
        'app.filters.sentiment',
        'app.filters.inappropriate',
    ):
        importlib.import_module(name)
print('safe-legacy-imports-ok')
"""
        environment = os.environ.copy()
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        completed = subprocess.run(
            [sys.executable, "-c", script],
            cwd=PROJECT_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("safe-legacy-imports-ok", completed.stdout)


class SimulatedVideoSourceTests(unittest.TestCase):
    def test_simulated_source_is_processed_without_external_calls_and_none_sorts_last(self):
        from app.api.endpoints.videos import search_videos
        from app.filters import FilterManager
        from app.filters.educational import EducationalFilter
        from tests.test_educational_filter_integration import (
            FakeClassifier,
            artificial_fragments,
        )

        class SimulatedVideoSource:
            async def search_videos(self, _query, video_duration=None):
                return [
                    {
                        "id": "unavailable",
                        "title": "Sem transcrição",
                    },
                    {
                        "id": "available",
                        "title": "Com transcrição",
                        "transcript_fragments": artificial_fragments(2),
                    },
                ]

        manager = FilterManager()
        manager.register_filter(
            "Educacional",
            EducationalFilter(
                classifier=FakeClassifier(labeler=lambda _text, _index: True)
            ),
        )

        result = asyncio.run(
            search_videos(
                query="consulta simulada",
                filter_weights='{"Educacional": {"weight": 1.0}}',
                video_source=SimulatedVideoSource(),
                manager=manager,
            )
        )

        self.assertEqual(
            [video["id"] for video in result["videos"]],
            ["available", "unavailable"],
        )
        self.assertEqual(result["videos"][0]["final_score"], 1.0)
        self.assertIsNone(result["videos"][1]["final_score"])

    def test_synchronous_filter_work_does_not_block_the_event_loop(self):
        from app.api.endpoints.videos import search_videos

        class SimulatedVideoSource:
            async def search_videos(self, _query, video_duration=None):
                return [{"id": "video", "title": "Vídeo"}]

        class SlowManager:
            def process_video(self, video, _weights):
                time.sleep(0.2)
                return {**video, "final_score": 0.5}

        async def scenario():
            heartbeat = asyncio.create_task(asyncio.sleep(0.02))
            search = asyncio.create_task(
                search_videos(
                    query="simulada",
                    filter_weights="{}",
                    video_source=SimulatedVideoSource(),
                    manager=SlowManager(),
                )
            )
            started = time.perf_counter()
            await heartbeat
            heartbeat_elapsed = time.perf_counter() - started
            await search
            return heartbeat_elapsed

        elapsed = asyncio.run(scenario())

        self.assertLess(elapsed, 0.1)

    def test_internal_source_error_is_not_exposed_to_the_client(self):
        from fastapi import HTTPException

        from app.api.endpoints.videos import search_videos
        from app.filters import FilterManager

        class FailingVideoSource:
            async def search_videos(self, _query, video_duration=None):
                raise RuntimeError("C:\\segredo\\credencial-interna")

        with self.assertLogs("app.api.endpoints.videos", level="ERROR"):
            with self.assertRaises(HTTPException) as captured:
                asyncio.run(
                    search_videos(
                        query="simulada",
                        filter_weights="{}",
                        video_source=FailingVideoSource(),
                        manager=FilterManager(),
                    )
                )

        self.assertEqual(captured.exception.status_code, 500)
        self.assertEqual(captured.exception.detail, "Falha interna ao processar vídeos")


if __name__ == "__main__":
    unittest.main()
