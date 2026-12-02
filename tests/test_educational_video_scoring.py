import unittest

from app.services.educational_classifier import (
    EDUCATIONAL_LABEL,
    NON_EDUCATIONAL_LABEL,
    SentenceClassification,
)
from app.services.educational_video_scoring import (
    calculate_educational_video_score,
)
from app.services.transcript_processing import TranscriptSentence


class EducationalVideoScoringTests(unittest.TestCase):
    def sentence(self, index, region):
        return TranscriptSentence(
            index=index,
            text=f"Frase {index}.",
            start=float(index),
            end=float(index + 1),
            source_fragment_indices=(index,),
            region=region,
        )

    def classification(self, index, score, predicted_id):
        predicted_label = (
            EDUCATIONAL_LABEL if predicted_id == 1 else NON_EDUCATIONAL_LABEL
        )
        return SentenceClassification(
            text=f"Frase {index}.",
            cleaned_text=f"Frase {index}.",
            predicted_id=predicted_id,
            predicted_label=predicted_label,
            class_scores={
                NON_EDUCATIONAL_LABEL: 1.0 - score,
                EDUCATIONAL_LABEL: score,
            },
        )

    def test_global_score_is_mean_of_available_region_means(self):
        sentences = [
            self.sentence(0, "start"),
            self.sentence(1, "start"),
            self.sentence(2, "middle"),
        ]
        classifications = [
            self.classification(0, 0.9, 1),
            self.classification(1, 0.7, 0),
            self.classification(2, 0.2, 0),
        ]

        result = calculate_educational_video_score(
            classifications,
            sentences,
            educational_label_id=1,
        )

        self.assertEqual(result.status, "ok")
        self.assertAlmostEqual(result.regional_scores["start"].score, 0.8)
        self.assertAlmostEqual(result.regional_scores["middle"].score, 0.2)
        self.assertEqual(result.regional_scores["end"].status, "no_sentences")
        self.assertIsNone(result.regional_scores["end"].score)
        self.assertAlmostEqual(result.educational_score, 0.5)
        self.assertAlmostEqual(result.educational_score_percentage, 50.0)
        self.assertEqual(result.contributing_regions, 2)
        self.assertEqual(result.educational_sentences, 1)
        self.assertEqual(result.non_educational_sentences, 2)

    def test_label_counts_do_not_define_the_softmax_score(self):
        sentences = [
            self.sentence(0, "start"),
            self.sentence(1, "middle"),
            self.sentence(2, "end"),
        ]
        classifications = [
            self.classification(0, 0.51, 1),
            self.classification(1, 0.51, 1),
            self.classification(2, 0.01, 0),
        ]

        result = calculate_educational_video_score(
            classifications,
            sentences,
            educational_label_id=1,
        )

        self.assertEqual(result.educational_sentences, 2)
        self.assertAlmostEqual(result.educational_label_ratio, 2 / 3)
        self.assertAlmostEqual(result.educational_score, (0.51 + 0.51 + 0.01) / 3)

    def test_zero_score_is_valid_when_sentences_were_analyzed(self):
        result = calculate_educational_video_score(
            [self.classification(0, 0.0, 0)],
            [self.sentence(0, "middle")],
            educational_label_id=1,
        )

        self.assertEqual(result.status, "ok")
        self.assertEqual(result.educational_score, 0.0)
        self.assertEqual(result.educational_score_percentage, 0.0)

    def test_no_classifications_is_unavailable_instead_of_zero(self):
        result = calculate_educational_video_score(
            [], [], educational_label_id=1
        )

        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.reason, "no_valid_sentences")
        self.assertIsNone(result.educational_score)
        self.assertIsNone(result.educational_score_percentage)

    def test_missing_non_finite_or_out_of_range_scores_are_rejected(self):
        sentence = [self.sentence(0, "start")]
        invalid_scores = [None, {}, {EDUCATIONAL_LABEL: float("nan")}, {EDUCATIONAL_LABEL: 1.1}]

        for class_scores in invalid_scores:
            with self.subTest(class_scores=class_scores):
                classification = SentenceClassification(
                    text="Frase 0.",
                    cleaned_text="Frase 0.",
                    predicted_id=1,
                    predicted_label=EDUCATIONAL_LABEL,
                    class_scores=class_scores,
                )
                with self.assertRaises(ValueError):
                    calculate_educational_video_score(
                        [classification], sentence, educational_label_id=1
                    )

    def test_mismatched_inputs_and_unknown_regions_are_rejected(self):
        classification = [self.classification(0, 0.8, 1)]

        with self.assertRaises(ValueError):
            calculate_educational_video_score(classification, [], educational_label_id=1)
        with self.assertRaises(ValueError):
            calculate_educational_video_score(
                classification,
                [self.sentence(0, "unknown")],
                educational_label_id=1,
            )


if __name__ == "__main__":
    unittest.main()
