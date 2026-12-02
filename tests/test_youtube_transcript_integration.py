import asyncio
import os
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from xml.etree.ElementTree import ParseError

from app.core.youtube import YouTubeAPI
from app.api.endpoints.videos import search_videos
from app.filters import FilterManager
from app.filters.educational import EducationalFilter
from tests.test_educational_filter_integration import FakeClassifier


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class FakeNoTranscriptFound(Exception):
    pass


class FakeNoTranscriptAvailable(Exception):
    pass


class FakeRequestError(Exception):
    pass


class FakePoTokenRequired(Exception):
    pass


class FakeRequestBlocked(Exception):
    pass


class FakeIpBlocked(Exception):
    pass


class FakeYouTubeDataUnparsable(Exception):
    pass


FAKE_ERROR_TYPES = {
    "not_found": (FakeNoTranscriptFound,),
    "no_transcript": (FakeNoTranscriptAvailable,),
    "po_token_required": (FakePoTokenRequired,),
    "request_blocked": (FakeRequestBlocked,),
    "ip_blocked": (FakeIpBlocked,),
    "unparsable": (FakeYouTubeDataUnparsable, ParseError),
    "request_error": (FakeRequestError,),
}


class FakeDuration:
    def __init__(self, seconds):
        self.seconds = seconds

    def total_seconds(self):
        return self.seconds


class FakeRequest:
    def __init__(self, response, *, executed_threads=None, error=None):
        self.response = response
        self.executed_threads = executed_threads
        self.error = error

    def execute(self):
        if self.executed_threads is not None:
            self.executed_threads.append(threading.get_ident())
        if self.error is not None:
            raise self.error
        return self.response


class FakeYouTubeResource:
    def __init__(
        self,
        search_items,
        video_items,
        *,
        executed_threads=None,
        search_error=None,
    ):
        self.search_items = search_items
        self.video_items = video_items
        self.executed_threads = executed_threads
        self.search_error = search_error
        self.search_parameters = []

    def search(self):
        return self

    def videos(self):
        return self

    def list(self, **parameters):
        if parameters.get("type") == "video":
            self.search_parameters.append(parameters)
            return FakeRequest(
                {
                    "items": self.search_items[
                        : parameters.get("maxResults", len(self.search_items))
                    ]
                },
                executed_threads=self.executed_threads,
                error=self.search_error,
            )
        requested = set(parameters.get("id", "").split(","))
        return FakeRequest(
            {
                "items": [
                    item for item in self.video_items if item["id"] in requested
                ]
            },
            executed_threads=self.executed_threads,
        )


class FakeFetchedTranscript:
    def __init__(self, fragments):
        self.fragments = list(fragments)
        self.to_raw_data_calls = 0

    def to_raw_data(self):
        self.to_raw_data_calls += 1
        return list(self.fragments)


class FakeTranscript:
    def __init__(
        self,
        language_code,
        fragments,
        *,
        is_generated=False,
        fetch_error=None,
    ):
        self.language_code = language_code
        self.fragments = fragments
        self.is_generated = is_generated
        self.fetch_error = fetch_error
        self.fetch_calls = 0
        self.fetched = FakeFetchedTranscript(fragments)

    def fetch(self, preserve_formatting=False):
        self.fetch_calls += 1
        if self.fetch_error is not None:
            raise self.fetch_error
        return self.fetched


class FakeTranscriptList:
    def __init__(self, transcripts):
        self.transcripts = list(transcripts)
        self.requested_languages = []

    def __iter__(self):
        return iter(self.transcripts)

    def find_transcript(self, language_codes):
        self.requested_languages.append(tuple(language_codes))
        for language_code in language_codes:
            for transcript in self.transcripts:
                if transcript.language_code == language_code:
                    return transcript
        raise FakeNoTranscriptFound()


class FakeTranscriptApi:
    def __init__(self, responses):
        self.responses = responses

    def list(self, video_id):
        response = self.responses[video_id]
        if isinstance(response, Exception):
            raise response
        return response


def video_item(video_id, *, title=None):
    return {
        "id": video_id,
        "snippet": {
            "title": title or f"Vídeo {video_id}",
            "description": "Descrição que não deve ser classificada",
            "thumbnails": {"high": {"url": f"https://img/{video_id}.jpg"}},
            "channelTitle": "Canal",
            "publishedAt": "2026-01-01T00:00:00Z",
            "tags": ["tag"],
            "categoryId": "27",
        },
        "contentDetails": {"duration": "PT2M"},
        "statistics": {
            "viewCount": "100",
            "likeCount": "10",
            "commentCount": "2",
        },
    }


def make_api(video_ids, transcript_responses):
    youtube_client = FakeYouTubeResource(
        search_items=[{"id": {"videoId": video_id}} for video_id in video_ids],
        video_items=[video_item(video_id) for video_id in video_ids],
    )
    return YouTubeAPI(
        "fake-key",
        youtube_client=youtube_client,
        transcript_api=FakeTranscriptApi(transcript_responses),
        transcript_error_types=FAKE_ERROR_TYPES,
        duration_parser=lambda _value: FakeDuration(120),
    )


class OptionalDependencyBoundaryTests(unittest.TestCase):
    def test_youtube_module_import_does_not_require_external_clients(self):
        environment = os.environ.copy()
        environment["PYTHONDONTWRITEBYTECODE"] = "1"

        completed = subprocess.run(
            [sys.executable, "-c", "import app.core.youtube; print('import-ok')"],
            cwd=PROJECT_ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertIn("import-ok", completed.stdout)


class TranscriptAcquisitionTests(unittest.TestCase):
    def test_synchronous_clients_run_outside_the_async_event_loop_thread(self):
        executed_threads = []
        youtube_client = FakeYouTubeResource(
            search_items=[{"id": {"videoId": "threaded"}}],
            video_items=[video_item("threaded")],
            executed_threads=executed_threads,
        )
        api = YouTubeAPI(
            "fake-key",
            youtube_client=youtube_client,
            transcript_api=FakeTranscriptApi(
                {
                    "threaded": FakeTranscriptList(
                        [FakeTranscript("pt", classified_fragments(1, 1))]
                    )
                }
            ),
            transcript_error_types=FAKE_ERROR_TYPES,
            duration_parser=lambda _value: FakeDuration(120),
        )
        event_loop_thread = threading.get_ident()

        videos = asyncio.run(api.search_videos("simulada"))

        self.assertEqual(len(videos), 1)
        self.assertEqual(len(executed_threads), 2)
        self.assertTrue(
            all(thread_id != event_loop_thread for thread_id in executed_threads)
        )

    def test_youtube_search_failure_is_not_reported_as_zero_results(self):
        youtube_client = FakeYouTubeResource(
            search_items=[],
            video_items=[],
            search_error=RuntimeError("falha externa"),
        )
        api = YouTubeAPI(
            "fake-key",
            youtube_client=youtube_client,
            transcript_api=FakeTranscriptApi({}),
            transcript_error_types=FAKE_ERROR_TYPES,
            duration_parser=lambda _value: FakeDuration(120),
        )

        with self.assertRaises(RuntimeError):
            asyncio.run(api.search_videos("simulada"))

    def test_portuguese_transcript_preserves_original_fragments_and_language(self):
        fragments = [
            {"text": "Primeiro trecho", "start": 0.25, "duration": 1.5},
            {"text": "segundo trecho.", "start": 1.4, "duration": 2.25},
        ]
        transcript = FakeTranscript("pt-BR", fragments)
        transcript_list = FakeTranscriptList([transcript])
        api = make_api(["video-pt"], {"video-pt": transcript_list})

        videos = asyncio.run(api.search_videos("consulta simulada"))

        self.assertEqual(len(videos), 1)
        self.assertEqual(videos[0]["transcript_status"], "ok")
        self.assertEqual(videos[0]["transcript_language"], "pt-BR")
        self.assertEqual(videos[0]["transcript_fragments"], fragments)
        self.assertEqual(
            videos[0]["transcription"], "Primeiro trecho segundo trecho."
        )
        self.assertEqual(
            transcript_list.requested_languages,
            [("pt", "pt-BR", "pt-PT")],
        )
        self.assertEqual(transcript.fetch_calls, 1)
        self.assertEqual(transcript.fetched.to_raw_data_calls, 1)

    def test_http_200_empty_transcript_body_is_unparsable_request_error(self):
        from requests import Response
        from youtube_transcript_api._transcripts import Transcript

        class EmptyResponseSession:
            @staticmethod
            def get(_url):
                response = Response()
                response.status_code = 200
                response._content = b""
                return response

        transcript = Transcript(
            http_client=EmptyResponseSession(),
            video_id="empty-http-200",
            url="https://example.invalid/api/timedtext",
            language="Português",
            language_code="pt",
            is_generated=True,
            translation_languages=[],
        )
        api = make_api(
            ["empty-http-200"],
            {"empty-http-200": FakeTranscriptList([transcript])},
        )

        with self.assertLogs("app.core.youtube", level="WARNING"):
            video = asyncio.run(api.search_videos("simulada"))[0]

        self.assertEqual(video["transcript_status"], "request_error")
        self.assertEqual(video["transcript_error"], "unparseable_response")
        self.assertIsNone(video.get("educational_percentage"))

    def test_http_200_non_transcript_xml_is_not_confirmed_as_unavailable(self):
        from requests import Response
        from youtube_transcript_api._transcripts import Transcript

        class NonTranscriptResponseSession:
            @staticmethod
            def get(_url):
                response = Response()
                response.status_code = 200
                response._content = b"<html></html>"
                return response

        transcript = Transcript(
            http_client=NonTranscriptResponseSession(),
            video_id="invalid-http-200",
            url="https://example.invalid/api/timedtext",
            language="Português",
            language_code="pt",
            is_generated=True,
            translation_languages=[],
        )
        api = make_api(
            ["invalid-http-200"],
            {"invalid-http-200": FakeTranscriptList([transcript])},
        )

        with self.assertLogs("app.core.youtube", level="WARNING"):
            video = asyncio.run(api.search_videos("simulada"))[0]

        self.assertEqual(video["transcript_status"], "request_error")
        self.assertEqual(video["transcript_error"], "unparseable_response")

    def test_explicit_transcript_parse_error_is_not_no_transcript(self):
        transcript = FakeTranscript(
            "pt",
            [],
            fetch_error=ParseError("documento inválido"),
        )
        api = make_api(
            ["parse-error"],
            {"parse-error": FakeTranscriptList([transcript])},
        )

        with self.assertLogs("app.core.youtube", level="WARNING"):
            video = asyncio.run(api.search_videos("simulada"))[0]

        self.assertEqual(video["transcript_status"], "request_error")
        self.assertEqual(video["transcript_error"], "unparseable_response")

    def test_po_token_required_is_reported_without_fake_percentage(self):
        api = make_api(
            ["po-token"],
            {"po-token": FakePoTokenRequired("segredo externo")},
        )

        with self.assertLogs("app.core.youtube", level="WARNING") as logs:
            video = asyncio.run(api.search_videos("simulada"))[0]

        self.assertEqual(video["transcript_status"], "request_error")
        self.assertEqual(video["transcript_error"], "po_token_required")
        self.assertNotIn("segredo externo", "\n".join(logs.output))

    def test_request_and_ip_blocks_have_distinct_safe_codes(self):
        cases = (
            (FakeRequestBlocked(), "request_blocked"),
            (FakeIpBlocked(), "ip_blocked"),
        )
        for index, (error, expected_code) in enumerate(cases):
            with self.subTest(expected_code=expected_code):
                video_id = f"blocked-{index}"
                api = make_api([video_id], {video_id: error})
                with self.assertLogs("app.core.youtube", level="WARNING"):
                    video = asyncio.run(api.search_videos("simulada"))[0]
                self.assertEqual(video["transcript_status"], "request_error")
                self.assertEqual(video["transcript_error"], expected_code)

    def test_real_ip_blocked_subclass_is_not_collapsed_into_request_blocked(self):
        from youtube_transcript_api._errors import IpBlocked

        youtube_client = FakeYouTubeResource(
            search_items=[{"id": {"videoId": "real-ip-block"}}],
            video_items=[video_item("real-ip-block")],
        )
        api = YouTubeAPI(
            "fake-key",
            youtube_client=youtube_client,
            transcript_api=FakeTranscriptApi(
                {"real-ip-block": IpBlocked("real-ip-block")}
            ),
            duration_parser=lambda _value: FakeDuration(120),
        )

        with self.assertLogs("app.core.youtube", level="WARNING"):
            video = asyncio.run(api.search_videos("simulada"))[0]

        self.assertEqual(video["transcript_status"], "request_error")
        self.assertEqual(video["transcript_error"], "ip_blocked")

    def test_unparsable_player_data_is_a_request_error(self):
        api = make_api(
            ["unparsable"],
            {"unparsable": FakeYouTubeDataUnparsable()},
        )

        with self.assertLogs("app.core.youtube", level="WARNING"):
            video = asyncio.run(api.search_videos("simulada"))[0]

        self.assertEqual(video["transcript_status"], "request_error")
        self.assertEqual(video["transcript_error"], "unparseable_response")

    def test_default_search_limit_is_three_videos(self):
        video_ids = ["one", "two", "three", "four"]
        transcript_responses = {
            video_id: FakeNoTranscriptAvailable() for video_id in video_ids
        }
        youtube_client = FakeYouTubeResource(
            search_items=[
                {"id": {"videoId": video_id}} for video_id in video_ids
            ],
            video_items=[video_item(video_id) for video_id in video_ids],
        )
        api = YouTubeAPI(
            "fake-key",
            youtube_client=youtube_client,
            transcript_api=FakeTranscriptApi(transcript_responses),
            transcript_error_types=FAKE_ERROR_TYPES,
            duration_parser=lambda _value: FakeDuration(120),
        )

        videos = asyncio.run(api.search_videos("simulada"))

        self.assertEqual(len(videos), 3)
        self.assertEqual(youtube_client.search_parameters[0]["maxResults"], 3)

    def test_overlapping_caption_fragments_keep_original_timestamps_and_order(self):
        fragments = [
            {"text": "A água", "start": 5.0, "duration": 2.0},
            {"text": "água muda de estado", "start": 6.25, "duration": 2.5},
            {"text": "com a temperatura.", "start": 8.5, "duration": 1.0},
        ]
        api = make_api(
            ["overlap"],
            {"overlap": FakeTranscriptList([FakeTranscript("pt", fragments)])},
        )

        video = asyncio.run(api.search_videos("simulada"))[0]

        self.assertEqual(video["transcript_fragments"], fragments)

    def test_fragments_from_start_middle_and_end_are_not_reordered(self):
        fragments = [
            {"text": "Início.", "start": 0.0, "duration": 1.0},
            {"text": "Meio.", "start": 300.0, "duration": 1.0},
            {"text": "Fim.", "start": 599.0, "duration": 1.0},
        ]
        api = make_api(
            ["timeline"],
            {"timeline": FakeTranscriptList([FakeTranscript("pt-PT", fragments)])},
        )

        video = asyncio.run(api.search_videos("simulada"))[0]

        self.assertEqual(
            [item["start"] for item in video["transcript_fragments"]],
            [0.0, 300.0, 599.0],
        )

    def test_video_without_transcript_is_kept_with_confirmed_unavailable_state(self):
        api = make_api(
            ["missing"],
            {"missing": FakeNoTranscriptAvailable("desabilitada")},
        )

        videos = asyncio.run(api.search_videos("simulada"))

        self.assertEqual(len(videos), 1)
        self.assertEqual(videos[0]["transcript_status"], "no_transcript")
        self.assertEqual(videos[0]["transcript_fragments"], [])
        self.assertIsNone(videos[0]["transcript_language"])

    def test_english_only_transcript_is_not_fetched_or_translated(self):
        english = FakeTranscript(
            "en",
            [{"text": "English text.", "start": 0.0, "duration": 1.0}],
        )
        api = make_api(
            ["english"],
            {"english": FakeTranscriptList([english])},
        )

        video = asyncio.run(api.search_videos("simulada"))[0]

        self.assertEqual(video["transcript_status"], "unsupported_language")
        self.assertEqual(video["transcript_language"], "en")
        self.assertEqual(video["transcript_fragments"], [])
        self.assertEqual(video["transcription"], "")
        self.assertEqual(english.fetch_calls, 0)

    def test_transcript_request_failure_is_distinct_and_keeps_the_video(self):
        api = make_api(
            ["failure"],
            {"failure": FakeRequestError("detalhe externo não deve vazar")},
        )

        with self.assertLogs("app.core.youtube", level="WARNING") as logs:
            videos = asyncio.run(api.search_videos("simulada"))

        self.assertEqual(len(videos), 1)
        self.assertEqual(videos[0]["transcript_status"], "request_error")
        self.assertEqual(videos[0]["transcript_error"], "request_failed")
        self.assertEqual(videos[0]["transcript_fragments"], [])
        self.assertNotIn("detalhe externo", repr(videos[0]))
        self.assertNotIn("detalhe externo", "\n".join(logs.output))

    def test_fetch_failure_is_request_error_and_keeps_the_video(self):
        transcript = FakeTranscript(
            "pt",
            [],
            fetch_error=FakeRequestError("falha ao baixar fragmentos"),
        )
        api = make_api(
            ["fetch-failure"],
            {"fetch-failure": FakeTranscriptList([transcript])},
        )

        with self.assertLogs("app.core.youtube", level="WARNING"):
            video = asyncio.run(api.search_videos("simulada"))[0]

        self.assertEqual(video["transcript_status"], "request_error")
        self.assertEqual(video["transcript_error"], "request_failed")
        self.assertEqual(video["transcript_fragments"], [])

    def test_empty_transcript_list_is_confirmed_as_no_transcript(self):
        api = make_api(
            ["empty"],
            {"empty": FakeTranscriptList([])},
        )

        video = asyncio.run(api.search_videos("simulada"))[0]

        self.assertEqual(video["transcript_status"], "no_transcript")
        self.assertEqual(video["transcript_fragments"], [])

    def test_individual_video_reuses_structured_transcript_flow(self):
        fragments = [
            {"text": "Uma frase completa.", "start": 4.5, "duration": 1.25}
        ]
        api = make_api(
            ["individual"],
            {
                "individual": FakeTranscriptList(
                    [FakeTranscript("pt-BR", fragments)]
                )
            },
        )

        video = asyncio.run(api.get_video_data("individual"))

        self.assertEqual(video["id"], "individual")
        self.assertEqual(video["transcript_status"], "ok")
        self.assertEqual(video["transcript_language"], "pt-BR")
        self.assertEqual(video["transcript_fragments"], fragments)


class TranscriptStateIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.classifier = FakeClassifier()
        self.educational_filter = EducationalFilter(classifier=self.classifier)

    def test_empty_english_transcript_is_reported_as_unsupported_language(self):
        result = self.educational_filter.process(
            {
                "transcript_status": "unsupported_language",
                "transcript_language": "en",
                "transcript_fragments": [],
            }
        )

        self.assertEqual(result["status"], "unsupported_language")
        self.assertIsNone(result["educational_score"])
        self.assertEqual(self.classifier.calls, 0)

    def test_request_error_remains_distinct_and_never_becomes_zero_percent(self):
        result = self.educational_filter.process(
            {
                "transcript_status": "request_error",
                "transcript_error": "request_failed",
                "transcript_fragments": [],
            }
        )

        self.assertEqual(result["status"], "request_error")
        self.assertIsNone(result["educational_score"])
        self.assertIsNone(result["educational_score_percentage"])
        self.assertEqual(result["analyzed_sentences"], 0)
        self.assertEqual(self.classifier.calls, 0)

    def test_transcript_with_only_noise_is_no_valid_sentences(self):
        api = make_api(
            ["noise"],
            {
                "noise": FakeTranscriptList(
                    [
                        FakeTranscript(
                            "pt",
                            [
                                {
                                    "text": "[Música]",
                                    "start": 0.0,
                                    "duration": 2.0,
                                }
                            ],
                        )
                    ]
                )
            },
        )
        video = asyncio.run(api.search_videos("simulada"))[0]

        result = self.educational_filter.process(video)

        self.assertEqual(result["status"], "no_valid_sentences")
        self.assertIsNone(result["educational_score_percentage"])
        self.assertEqual(self.classifier.calls, 0)


def classified_fragments(educational_count, total_count, *, spacing=5.0):
    return [
        {
            "text": (
                f"Educacional frase {index}."
                if index < educational_count
                else f"Outro conteúdo {index}."
            ),
            "start": index * spacing,
            "duration": 1.0,
        }
        for index in range(total_count)
    ]


class CompleteBackendTranscriptIntegrationTests(unittest.TestCase):
    @staticmethod
    def manager_with(classifier):
        manager = FilterManager()
        manager.register_filter(
            "Educacional",
            EducationalFilter(classifier=classifier),
        )
        return manager

    def test_complete_backend_produces_different_percentages_and_sorts_none_last(self):
        source = make_api(
            ["request-failure", "low", "high"],
            {
                "low": FakeTranscriptList(
                    [FakeTranscript("pt", classified_fragments(2, 10))]
                ),
                "high": FakeTranscriptList(
                    [FakeTranscript("pt-BR", classified_fragments(8, 10))]
                ),
                "request-failure": FakeRequestError(),
            },
        )
        classifier = FakeClassifier(
            labeler=lambda text, _index: text.startswith("Educacional")
        )

        with self.assertLogs("app.core.youtube", level="WARNING"):
            response = asyncio.run(
                search_videos(
                    query="consulta simulada",
                    filter_weights='{"Educacional": {"weight": 1.0}}',
                    video_source=source,
                    manager=self.manager_with(classifier),
                )
            )

        videos = response["videos"]
        self.assertEqual(
            [video["id"] for video in videos],
            ["high", "low", "request-failure"],
        )
        self.assertAlmostEqual(
            videos[0]["filter_results"]["Educacional"]["educational_score_percentage"],
            700 / 9,
        )
        self.assertAlmostEqual(
            videos[1]["filter_results"]["Educacional"]["educational_score_percentage"],
            200 / 9,
        )
        self.assertIsNone(videos[2]["final_score"])
        self.assertEqual(videos[2]["transcript_status"], "request_error")
        self.assertEqual(
            videos[2]["filter_results"]["Educacional"]["status"],
            "request_error",
        )

    def test_stratified_integration_reaches_start_middle_and_end_fragments(self):
        fragments = [
            {
                "text": f"Marco temporal {index}.",
                "start": float(index * 20),
                "duration": 1.0,
            }
            for index in range(36)
        ]
        source = make_api(
            ["timeline"],
            {
                "timeline": FakeTranscriptList(
                    [FakeTranscript("pt-PT", fragments)]
                )
            },
        )
        video = asyncio.run(source.search_videos("simulada"))[0]
        classifier = FakeClassifier(labeler=lambda _text, _index: True)

        result = EducationalFilter(classifier=classifier).process(video)

        analyzed = classifier.received_batches[0]
        self.assertEqual(result["sampling_strategy"], "stratified")
        self.assertEqual(result["analyzed_sentences"], 9)
        self.assertEqual(len(analyzed), 9)
        self.assertEqual(result["selected_region_counts"], {"start": 3, "middle": 3, "end": 3})
        self.assertIn("Marco temporal 0.", analyzed)
        self.assertTrue(
            any(text in analyzed for text in ("Marco temporal 17.", "Marco temporal 18."))
        )
        self.assertIn("Marco temporal 35.", analyzed)


if __name__ == "__main__":
    unittest.main()
