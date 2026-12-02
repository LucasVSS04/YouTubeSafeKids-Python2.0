from concurrent.futures import ThreadPoolExecutor
import time
import unittest

from app.filters import FilterManager
from app.filters.educational import EducationalFilter
from app.services.educational_classifier import (
    EDUCATIONAL_LABEL,
    NON_EDUCATIONAL_LABEL,
    SentenceClassification,
)


def artificial_fragments(count, prefix="Conteúdo"):
    return [
        {
            "text": f"{prefix} frase {index}.",
            "start": float(index * 5),
            "duration": 1.0,
        }
        for index in range(count)
    ]


class FakeClassifier:
    educational_label_id = 1

    def __init__(self, labeler=None, score_provider=None, error=None):
        self.labeler = labeler or (lambda _text, index: index < 8)
        self.score_provider = score_provider
        self.error = error
        self.calls = 0
        self.received_batches = []

    def classify_sentences(self, texts, *, include_class_scores=False):
        self.calls += 1
        self.received_batches.append(list(texts))
        if self.error:
            raise self.error

        classifications = []
        for index, text in enumerate(texts):
            educational = bool(self.labeler(text, index))
            predicted_id = 1 if educational else 0
            predicted_label = (
                EDUCATIONAL_LABEL if educational else NON_EDUCATIONAL_LABEL
            )
            class_scores = None
            if include_class_scores:
                educational_score = (
                    self.score_provider(text, index, educational)
                    if self.score_provider
                    else (1.0 if educational else 0.0)
                )
                class_scores = {
                    NON_EDUCATIONAL_LABEL: 1.0 - educational_score,
                    EDUCATIONAL_LABEL: educational_score,
                }
            classifications.append(
                SentenceClassification(
                    text=text,
                    cleaned_text=text,
                    predicted_id=predicted_id,
                    predicted_label=predicted_label,
                    class_scores=class_scores,
                )
            )
        return classifications


class EducationalFilterIntegrationTests(unittest.TestCase):
    def test_all_mode_keeps_label_counts_separate_from_temporal_score(self):
        classifier = FakeClassifier()
        educational_filter = EducationalFilter(classifier=classifier)
        video = {
            "id": "video-80",
            "title": "Título que não pode ser classificado",
            "description": "Descrição que não pode ser classificada",
            "transcript_language": "pt-BR",
            "transcript_fragments": artificial_fragments(10),
        }

        result = educational_filter.process(
            video,
            sampling_strategy="all",
            include_individual_results=True,
        )

        self.assertEqual(result["status"], "ok")
        self.assertAlmostEqual(result["educational_label_ratio"], 0.8)
        self.assertAlmostEqual(result["educational_score"], 7 / 9)
        self.assertAlmostEqual(result["educational_score_percentage"], 700 / 9)
        self.assertEqual(result["available_sentences"], 10)
        self.assertEqual(result["analyzed_sentences"], 10)
        self.assertEqual(result["educational_sentences"], 8)
        self.assertEqual(result["non_educational_sentences"], 2)
        self.assertEqual(result["sampling_strategy"], "all")
        self.assertEqual(len(result["individual_results"]), 10)
        self.assertEqual(result["selected_region_counts"], {"start": 3, "middle": 4, "end": 3})
        self.assertEqual(result["regional_scores"]["end"]["analyzed_sentences"], 3)
        self.assertEqual(
            classifier.received_batches[0],
            [f"Conteúdo frase {index}." for index in range(10)],
        )

    def test_zero_ratio_is_valid_but_missing_transcript_is_unavailable(self):
        classifier = FakeClassifier(
            labeler=lambda _text, _index: False,
            score_provider=lambda _text, _index, _educational: 0.0,
        )
        educational_filter = EducationalFilter(classifier=classifier)

        valid = educational_filter.process(
            {"transcript_fragments": artificial_fragments(2)},
            sampling_strategy="all",
        )
        unavailable = educational_filter.process(
            {"transcription": "Texto legado sem timestamps."}
        )

        self.assertEqual(valid["status"], "ok")
        self.assertEqual(valid["educational_label_ratio"], 0.0)
        self.assertEqual(valid["educational_score"], 0.0)
        self.assertEqual(valid["educational_score_percentage"], 0.0)
        self.assertEqual(unavailable["status"], "no_transcript")
        self.assertIsNone(unavailable["educational_score"])
        self.assertIsNone(unavailable["educational_score_percentage"])
        self.assertEqual(classifier.calls, 1)

    def test_any_empty_fragment_collection_is_no_transcript(self):
        classifier = FakeClassifier()
        educational_filter = EducationalFilter(classifier=classifier)

        result = educational_filter.process({"transcript_fragments": ()})

        self.assertEqual(result["status"], "no_transcript")
        self.assertIsNone(result["educational_score"])
        self.assertEqual(classifier.calls, 0)

    def test_invalid_sentences_and_unsupported_language_have_distinct_statuses(self):
        classifier = FakeClassifier()
        educational_filter = EducationalFilter(classifier=classifier)

        invalid = educational_filter.process(
            {
                "transcript_fragments": [
                    {"text": "[Música]", "start": 0.0, "duration": 1.0}
                ]
            }
        )
        unsupported = educational_filter.process(
            {
                "transcript_language": "en",
                "transcript_fragments": artificial_fragments(1),
            }
        )

        self.assertEqual(invalid["status"], "no_valid_sentences")
        self.assertEqual(unsupported["status"], "unsupported_language")
        self.assertIsNone(invalid["educational_score"])
        self.assertIsNone(unsupported["educational_score"])
        self.assertEqual(classifier.calls, 0)

    def test_model_failure_is_controlled_without_inventing_a_score(self):
        educational_filter = EducationalFilter(
            classifier=FakeClassifier(error=RuntimeError("falha simulada"))
        )

        with self.assertLogs("app.filters.educational", level="ERROR"):
            result = educational_filter.process(
                {"transcript_fragments": artificial_fragments(4)},
                sampling_strategy="all",
            )

        self.assertEqual(result["status"], "model_error")
        self.assertEqual(result["available_sentences"], 4)
        self.assertEqual(result["analyzed_sentences"], 0)
        self.assertIsNone(result["educational_score"])
        self.assertIsNone(result["educational_score_percentage"])

    def test_all_and_stratified_modes_report_available_and_analyzed_counts(self):
        classifier = FakeClassifier(labeler=lambda _text, _index: True)
        educational_filter = EducationalFilter(classifier=classifier)
        video = {"transcript_fragments": artificial_fragments(35)}

        all_result = educational_filter.process(video, sampling_strategy="all")
        stratified_result = educational_filter.process(
            video, sampling_strategy="stratified"
        )

        self.assertEqual(all_result["available_sentences"], 35)
        self.assertEqual(all_result["analyzed_sentences"], 35)
        self.assertEqual(stratified_result["available_sentences"], 35)
        self.assertEqual(stratified_result["analyzed_sentences"], 9)
        self.assertEqual(
            stratified_result["selected_region_counts"],
            {"start": 3, "middle": 3, "end": 3},
        )

    def test_classifier_factory_is_called_only_once_for_multiple_videos(self):
        classifier = FakeClassifier()
        factory_calls = []

        def factory():
            factory_calls.append(True)
            return classifier

        educational_filter = EducationalFilter(classifier_factory=factory)

        educational_filter.process(
            {"transcript_fragments": artificial_fragments(1, "Primeiro")}
        )
        educational_filter.process(
            {"transcript_fragments": artificial_fragments(1, "Segundo")}
        )

        self.assertEqual(len(factory_calls), 1)
        self.assertEqual(classifier.calls, 2)

    def test_classifier_factory_is_called_once_under_concurrent_access(self):
        classifier = FakeClassifier()
        factory_calls = []

        def factory():
            factory_calls.append(True)
            time.sleep(0.02)
            return classifier

        educational_filter = EducationalFilter(classifier_factory=factory)
        video = {"transcript_fragments": artificial_fragments(1)}

        with ThreadPoolExecutor(max_workers=6) as executor:
            results = list(executor.map(educational_filter.process, [video] * 6))

        self.assertEqual(len(factory_calls), 1)
        self.assertTrue(all(result["status"] == "ok" for result in results))

    def test_multiple_videos_can_produce_different_model_scores(self):
        classifier = FakeClassifier(
            labeler=lambda text, _index: text.startswith("Educacional"),
            score_provider=lambda text, _index, _educational: (
                0.8 if text.startswith("Educacional") else 0.2
            ),
        )
        educational_filter = EducationalFilter(classifier=classifier)

        first = educational_filter.process(
            {
                "transcript_fragments": artificial_fragments(
                    3, "Educacional"
                )
                + artificial_fragments(1, "Outro")
            },
            sampling_strategy="all",
        )
        second = educational_filter.process(
            {
                "transcript_fragments": artificial_fragments(
                    1, "Educacional"
                )
                + artificial_fragments(3, "Outro")
            },
            sampling_strategy="all",
        )

        self.assertGreater(first["educational_score"], second["educational_score"])
        self.assertNotEqual(
            first["educational_score_percentage"],
            first["educational_label_ratio"] * 100,
        )

    def test_missing_softmax_score_is_a_controlled_model_error(self):
        classifier = FakeClassifier(
            score_provider=lambda _text, _index, _educational: None
        )
        educational_filter = EducationalFilter(classifier=classifier)

        with self.assertLogs("app.filters.educational", level="ERROR"):
            result = educational_filter.process(
                {"transcript_fragments": artificial_fragments(2)}
            )

        self.assertEqual(result["status"], "model_error")
        self.assertIsNone(result["educational_score"])


class FilterManagerEducationalTests(unittest.TestCase):
    def manager_with(self, classifier):
        manager = FilterManager()
        manager.register_filter(
            "Educacional", EducationalFilter(classifier=classifier)
        )
        return manager

    def test_only_educational_filter_keeps_score_and_structured_result(self):
        manager = self.manager_with(FakeClassifier())
        video = {
            "id": "video",
            "title": "Vídeo",
            "transcript_fragments": artificial_fragments(10),
        }

        result = manager.process_video(
            video, {"Educacional": {"weight": 2.0}}
        )

        score = result["filter_results"]["Educacional"]["educational_score"]
        self.assertEqual(result["filter_scores"]["Educacional"], score)
        self.assertEqual(result["filter_results"]["Educacional"]["status"], "ok")
        self.assertEqual(result["final_score"], score)

    def test_zero_score_participates_but_unavailable_result_does_not(self):
        manager = self.manager_with(
            FakeClassifier(
                labeler=lambda _text, _index: False,
                score_provider=lambda _text, _index, _educational: 0.0,
            )
        )

        zero = manager.process_video(
            {
                "id": "zero",
                "title": "Zero",
                "transcript_fragments": artificial_fragments(2),
            },
            {"Educacional": 1.0},
        )
        unavailable = manager.process_video(
            {"id": "none", "title": "Indisponível"},
            {"Educacional": 1.0},
        )

        self.assertEqual(zero["filter_scores"]["Educacional"], 0.0)
        self.assertEqual(zero["final_score"], 0.0)
        self.assertIsNone(unavailable["filter_scores"]["Educacional"])
        self.assertIsNone(unavailable["final_score"])

    def test_zero_negative_and_invalid_weights_skip_inference_explicitly(self):
        classifier = FakeClassifier()
        manager = self.manager_with(classifier)

        for weight in (
            0,
            -1,
            "inválido",
            True,
            float("nan"),
            float("inf"),
            {},
            {"weight": 0},
            {"weight": -1},
        ):
            with self.subTest(weight=weight):
                result = manager.process_video(
                    {
                        "id": f"video-{weight}",
                        "title": "Vídeo",
                        "transcript_fragments": artificial_fragments(2),
                    },
                    {"Educacional": weight},
                )
                self.assertIsNone(result["final_score"])
                self.assertEqual(
                    result["filter_errors"]["Educacional"],
                    "weight_must_be_positive",
                )

        self.assertEqual(classifier.calls, 0)


if __name__ == "__main__":
    unittest.main()
