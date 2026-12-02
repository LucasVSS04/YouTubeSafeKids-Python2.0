import math
import unittest

from app.services.transcript_processing import (
    TranscriptSentence,
    process_transcript,
    reconstruct_sentences,
    select_sentences,
)


class TranscriptReconstructionTests(unittest.TestCase):
    def test_reconstructs_consecutive_fragments_and_preserves_timestamps(self):
        fragments = [
            {"text": "A água ferve", "start": 2.0, "duration": 1.5},
            {"text": "a cem graus.", "start": 3.5, "duration": 2.0},
        ]

        sentences = reconstruct_sentences(fragments)

        self.assertEqual(len(sentences), 1)
        self.assertEqual(sentences[0].index, 0)
        self.assertEqual(sentences[0].text, "A água ferve a cem graus.")
        self.assertEqual(sentences[0].start, 2.0)
        self.assertEqual(sentences[0].end, 5.5)
        self.assertEqual(sentences[0].source_fragment_indices, (0, 1))

    def test_terminal_punctuation_creates_separate_sentences(self):
        fragments = [
            {"text": "A Terra gira.", "start": 0.0, "duration": 2.0},
            {"text": "A Lua orbita!", "start": 2.0, "duration": 2.0},
            {"text": "Entendeu?", "start": 4.0, "duration": 1.0},
        ]

        sentences = reconstruct_sentences(fragments)

        self.assertEqual(
            [sentence.text for sentence in sentences],
            ["A Terra gira.", "A Lua orbita!", "Entendeu?"],
        )
        self.assertEqual([sentence.index for sentence in sentences], [0, 1, 2])

    def test_splits_multiple_complete_sentences_inside_one_fragment(self):
        fragments = [
            {
                "text": "A Terra gira. A Lua orbita.",
                "start": 10.0,
                "duration": 4.0,
            }
        ]

        sentences = reconstruct_sentences(fragments)

        self.assertEqual(
            [sentence.text for sentence in sentences],
            ["A Terra gira.", "A Lua orbita."],
        )
        self.assertEqual([(item.start, item.end) for item in sentences], [(10.0, 14.0)] * 2)

    def test_unpunctuated_transcript_uses_word_limit_without_losing_text(self):
        fragments = [
            {"text": "um dois", "start": 0.0, "duration": 1.0},
            {"text": "três quatro", "start": 1.0, "duration": 1.0},
            {"text": "cinco seis", "start": 2.0, "duration": 1.0},
        ]

        sentences = reconstruct_sentences(fragments, max_words=4)

        self.assertEqual(
            [sentence.text for sentence in sentences],
            ["um dois três quatro", "cinco seis"],
        )
        self.assertEqual(
            " ".join(sentence.text for sentence in sentences),
            "um dois três quatro cinco seis",
        )

    def test_unpunctuated_transcript_uses_duration_limit_at_fragment_boundary(self):
        fragments = [
            {"text": "primeira parte", "start": 0.0, "duration": 1.0},
            {"text": "segunda parte", "start": 10.0, "duration": 1.0},
        ]

        sentences = reconstruct_sentences(fragments, max_duration_seconds=5.0)

        self.assertEqual(
            [sentence.text for sentence in sentences],
            ["primeira parte", "segunda parte"],
        )
        self.assertEqual([(item.start, item.end) for item in sentences], [(0.0, 1.0), (10.0, 11.0)])

    def test_overlapping_rolling_captions_do_not_repeat_words(self):
        fragments = [
            {
                "text": "Hoje vamos aprender matemática",
                "start": 0.0,
                "duration": 3.0,
            },
            {
                "text": "vamos aprender matemática básica.",
                "start": 2.0,
                "duration": 3.0,
            },
            {
                "text": "matemática básica.",
                "start": 4.5,
                "duration": 0.5,
            },
        ]

        sentences = reconstruct_sentences(fragments)

        self.assertEqual(len(sentences), 1)
        self.assertEqual(
            sentences[0].text, "Hoje vamos aprender matemática básica."
        )
        self.assertEqual(sentences[0].start, 0.0)
        self.assertEqual(sentences[0].end, 5.0)

    def test_one_repeated_word_is_not_removed_from_distinct_sentences(self):
        fragments = [
            {"text": "Não.", "start": 0.0, "duration": 2.0},
            {"text": "Não concordo.", "start": 1.0, "duration": 2.0},
        ]

        sentences = reconstruct_sentences(fragments)

        self.assertEqual(
            [sentence.text for sentence in sentences],
            ["Não.", "Não concordo."],
        )

    def test_different_terminal_punctuation_is_not_an_exact_repetition(self):
        fragments = [
            {"text": "Não.", "start": 0.0, "duration": 2.0},
            {"text": "Não?", "start": 1.0, "duration": 2.0},
        ]

        sentences = reconstruct_sentences(fragments)

        self.assertEqual(
            [sentence.text for sentence in sentences],
            ["Não.", "Não?"],
        )

    def test_partial_overlap_preserves_semantically_distinct_punctuation(self):
        fragments = [
            {"text": "Eu vou.", "start": 0.0, "duration": 2.0},
            {"text": "Eu vou? Talvez.", "start": 1.0, "duration": 2.0},
        ]

        sentences = reconstruct_sentences(fragments)

        self.assertEqual(
            [sentence.text for sentence in sentences],
            ["Eu vou.", "Eu vou?", "Talvez."],
        )

    def test_incremental_caption_can_add_terminal_punctuation(self):
        fragments = [
            {"text": "Hoje vamos aprender", "start": 0.0, "duration": 2.0},
            {"text": "aprender.", "start": 1.0, "duration": 2.0},
        ]

        sentences = reconstruct_sentences(fragments)

        self.assertEqual(len(sentences), 1)
        self.assertEqual(sentences[0].text, "Hoje vamos aprender.")
        self.assertEqual(sentences[0].end, 3.0)
        self.assertEqual(sentences[0].source_fragment_indices, (0, 1))

    def test_unfinished_caption_can_overlap_by_one_word(self):
        fragments = [
            {"text": "Hoje vamos aprender", "start": 1.0, "duration": 2.0},
            {
                "text": "aprender sobre a água.",
                "start": 2.5,
                "duration": 2.0,
            },
        ]

        sentences = reconstruct_sentences(fragments)

        self.assertEqual(len(sentences), 1)
        self.assertEqual(sentences[0].text, "Hoje vamos aprender sobre a água.")

    def test_touching_intervals_are_not_treated_as_overlapping_captions(self):
        fragments = [
            {"text": "Vamos aprender", "start": 0.0, "duration": 1.0},
            {"text": "aprender juntos.", "start": 1.0, "duration": 1.0},
        ]

        sentences = reconstruct_sentences(fragments)

        self.assertEqual(sentences[0].text, "Vamos aprender aprender juntos.")

    def test_repeated_caption_extends_time_and_preserves_source_indices(self):
        fragments = [
            {"text": "Olá mundo.", "start": 0.0, "duration": 1.0},
            {"text": "Olá mundo.", "start": 0.5, "duration": 3.0},
        ]

        sentences = reconstruct_sentences(fragments)

        self.assertEqual(len(sentences), 1)
        self.assertEqual(sentences[0].text, "Olá mundo.")
        self.assertEqual(sentences[0].start, 0.0)
        self.assertEqual(sentences[0].end, 3.5)
        self.assertEqual(sentences[0].source_fragment_indices, (0, 1))

    def test_single_long_fragment_keeps_its_real_unsynthesized_time_range(self):
        fragments = [
            {"text": "Uma explicação sem pontuação", "start": 5.0, "duration": 30.0}
        ]

        sentences = reconstruct_sentences(fragments, max_duration_seconds=20.0)

        self.assertEqual(len(sentences), 1)
        self.assertEqual((sentences[0].start, sentences[0].end), (5.0, 35.0))

    def test_isolated_music_noise_is_discarded_but_short_content_is_preserved(self):
        fragments = [
            {"text": "[Música]", "start": 0.0, "duration": 1.0},
            {"text": "Sim.", "start": 1.0, "duration": 1.0},
            {"text": "♪ ♪", "start": 2.0, "duration": 1.0},
            {"text": "2 + 2 = 4.", "start": 3.0, "duration": 1.0},
        ]

        sentences = reconstruct_sentences(fragments)

        self.assertEqual(
            [sentence.text for sentence in sentences], ["Sim.", "2 + 2 = 4."]
        )

    def test_empty_and_invalid_fragments_produce_an_unavailable_result(self):
        fragments = [
            {},
            {"text": None, "start": 0, "duration": 1},
            {"text": "texto", "start": "inválido", "duration": 1},
            {"text": "texto", "start": 0, "duration": -1},
            {"text": "texto", "start": math.nan, "duration": 1},
        ]

        result = process_transcript(fragments, strategy="stratified")

        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.reason, "no_valid_sentences")
        self.assertEqual(result.available_count, 0)
        self.assertEqual(result.selected_count, 0)
        self.assertEqual(result.available_sentences, [])
        self.assertEqual(result.selected_sentences, [])

    def test_non_finite_calculated_end_is_rejected(self):
        result = process_transcript(
            [{"text": "Texto.", "start": 1e308, "duration": 1e308}],
            strategy="all",
        )

        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.reason, "no_valid_sentences")


class TranscriptSelectionTests(unittest.TestCase):
    def sentence(self, index: int, start: float) -> TranscriptSentence:
        return TranscriptSentence(
            index=index,
            text=f"Frase {index}.",
            start=start,
            end=start + 1.0,
            source_fragment_indices=(index,),
        )

    def test_all_mode_keeps_every_available_sentence(self):
        sentences = [self.sentence(index, index * 10.0) for index in range(36)]

        selected = select_sentences(sentences, strategy="all")

        self.assertEqual([item.index for item in selected], list(range(36)))

    def test_stratified_mode_uses_all_when_fewer_than_nine_are_available(self):
        sentences = [
            self.sentence(0, 0.0),
            self.sentence(1, 1.0),
            self.sentence(2, 2.0),
            self.sentence(3, 3.0),
            self.sentence(4, 98.0),
            self.sentence(5, 99.0),
            self.sentence(6, 100.0),
        ]

        selected = select_sentences(sentences, strategy="stratified")

        self.assertEqual([item.index for item in selected], list(range(7)))
        self.assertEqual(
            [item.region for item in selected],
            ["start", "start", "start", "start", "end", "end", "end"],
        )

    def test_stratified_mode_keeps_exactly_nine_available_sentences(self):
        sentences = [self.sentence(index, index * 10.0) for index in range(9)]

        selected = select_sentences(sentences, strategy="stratified")

        self.assertEqual([item.index for item in selected], list(range(9)))
        self.assertEqual(len({item.index for item in selected}), 9)

    def test_stratified_mode_selects_three_uniformly_from_each_temporal_third(self):
        sentences = [self.sentence(index, index * 10.0) for index in range(36)]

        selected = select_sentences(sentences, strategy="stratified")

        selected_indices = [item.index for item in selected]
        self.assertEqual(len(selected_indices), 9)
        self.assertEqual(len(set(selected_indices)), 9)
        self.assertEqual(sum(item.region == "start" for item in selected), 3)
        self.assertEqual(sum(item.region == "middle" for item in selected), 3)
        self.assertEqual(sum(item.region == "end" for item in selected), 3)
        self.assertIn(0, selected_indices)
        self.assertIn(35, selected_indices)

    def test_empty_temporal_third_is_not_filled_with_duplicates_or_extra_sentences(self):
        sentences = [self.sentence(index, float(index)) for index in range(20)]
        sentences.extend(
            self.sentence(index + 20, float(index + 90)) for index in range(20)
        )

        selected = select_sentences(sentences, strategy="stratified")

        selected_starts = [item.start for item in selected]
        self.assertEqual(len(selected), 6)
        self.assertEqual(len({item.index for item in selected}), 6)
        self.assertEqual(sum(item.region == "start" for item in selected), 3)
        self.assertEqual(sum(item.region == "middle" for item in selected), 0)
        self.assertEqual(sum(item.region == "end" for item in selected), 3)
        self.assertEqual(sum(40 <= start <= 70 for start in selected_starts), 0)

    def test_stratified_selection_is_deterministic_and_keeps_original_order(self):
        sentences = [self.sentence(index, index * 3.7) for index in range(60)]

        first = select_sentences(sentences, strategy="stratified")
        second = select_sentences(sentences, strategy="stratified")

        first_indices = [item.index for item in first]
        self.assertEqual(first_indices, [item.index for item in second])
        self.assertEqual(first_indices, sorted(first_indices))
        self.assertEqual(len(first_indices), len(set(first_indices)))

    def test_processing_result_reports_available_and_selected_sentences(self):
        fragments = [
            {
                "text": f"Esta é a frase {index}.",
                "start": index * 5.0,
                "duration": 1.0,
            }
            for index in range(34)
        ]

        result = process_transcript(fragments, strategy="stratified")

        self.assertEqual(result.status, "ok")
        self.assertEqual(result.strategy, "stratified")
        self.assertEqual(result.available_count, 34)
        self.assertEqual(result.selected_count, 9)
        self.assertEqual(len(result.available_sentences), 34)
        self.assertEqual(len(result.selected_sentences), 9)
        self.assertEqual(
            result.selected_region_counts,
            {"start": 3, "middle": 3, "end": 3},
        )
        self.assertEqual(sum(result.available_region_counts.values()), 34)
        self.assertIsNone(result.reason)


if __name__ == "__main__":
    unittest.main()
