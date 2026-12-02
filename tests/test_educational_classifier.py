import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import torch

from app.services.educational_classifier import (
    CheckpointConfigurationError,
    EducationalClassifier,
    SentenceClassification,
    calculate_educational_proportion,
    clean_educational_text,
    get_educational_classifier,
)


LABELS = {
    "id2label": {"0": "Não educacional", "1": "Educacional"},
    "label2id": {"Educacional": 1, "Não educacional": 0},
}


class FakeTokenizer:
    def __init__(self):
        self.calls = []

    def __call__(self, texts, **kwargs):
        self.calls.append((list(texts), kwargs))
        values = [1 if text.startswith("Ensina") else 0 for text in texts]
        return {
            "input_ids": torch.tensor([[value] for value in values]),
            "attention_mask": torch.ones((len(values), 1), dtype=torch.long),
        }


class FakeModel:
    def __init__(self):
        self.config = SimpleNamespace(
            num_labels=2,
            id2label={0: "Não educacional", 1: "Educacional"},
            label2id={"Educacional": 1, "Não educacional": 0},
        )
        self.eval_calls = 0
        self.inference_grad_states = []
        self.device = None

    def to(self, device):
        self.device = device
        return self

    def eval(self):
        self.eval_calls += 1
        return self

    def train(self, *args, **kwargs):
        raise AssertionError("O serviço de inferência não pode iniciar treinamento")

    def __call__(self, input_ids, attention_mask):
        self.inference_grad_states.append(torch.is_grad_enabled())
        rows = []
        for value in input_ids[:, 0].tolist():
            rows.append([0.1, 0.9] if value == 1 else [0.9, 0.1])
        return SimpleNamespace(logits=torch.tensor(rows))


class EducationalClassifierTests(unittest.TestCase):
    def make_checkpoint(self, root: str, labels=None, metadata=None) -> Path:
        path = Path(root) / "checkpoint"
        path.mkdir()
        config = {
            "architectures": ["BertForSequenceClassification"],
            "num_labels": 2,
            **(labels or LABELS),
        }
        training_metadata = {
            "input_mode": "sentence",
            "max_length": 128,
            "num_labels": 2,
            **(metadata or {}),
        }
        (path / "config.json").write_text(
            json.dumps(config, ensure_ascii=False), encoding="utf-8"
        )
        (path / "training_metadata.json").write_text(
            json.dumps(training_metadata, ensure_ascii=False), encoding="utf-8"
        )
        return path

    def patched_components(self, tokenizer, model):
        def load_tokenizer(path, *, local_files_only):
            self.assertTrue(local_files_only)
            return tokenizer

        def load_model(path, *, local_files_only):
            self.assertTrue(local_files_only)
            return model

        return (
            patch(
                "app.services.educational_classifier.AutoTokenizer.from_pretrained",
                side_effect=load_tokenizer,
            ),
            patch(
                "app.services.educational_classifier.AutoModelForSequenceClassification.from_pretrained",
                side_effect=load_model,
            ),
        )

    def test_light_cleaning_matches_the_official_educational_pipeline(self):
        raw = '  "Não é só Matemática! https://example.com\n"  '
        self.assertEqual(clean_educational_text(raw), "Não é só Matemática!")
        self.assertEqual(clean_educational_text(None), "")

    def test_reads_the_real_class_ids_from_consistent_checkpoint_metadata(self):
        with tempfile.TemporaryDirectory() as root:
            path = self.make_checkpoint(root)
            tokenizer, model = FakeTokenizer(), FakeModel()
            tokenizer_patch, model_patch = self.patched_components(tokenizer, model)

            with tokenizer_patch, model_patch:
                classifier = EducationalClassifier(path, device="cpu")
                self.assertEqual(classifier.educational_label_id, 1)
                self.assertEqual(classifier.non_educational_label_id, 0)

    def test_rejects_inconsistent_class_mappings_before_inference(self):
        inconsistent = {
            "id2label": {"0": "Educacional", "1": "Não educacional"},
            "label2id": {"Educacional": 1, "Não educacional": 0},
        }
        with tempfile.TemporaryDirectory() as root:
            path = self.make_checkpoint(root, labels=inconsistent)
            classifier = EducationalClassifier(path, device="cpu")

            with self.assertRaises(CheckpointConfigurationError):
                _ = classifier.educational_label_id

    def test_loads_components_once_and_reuses_them_for_multiple_inferences(self):
        with tempfile.TemporaryDirectory() as root:
            path = self.make_checkpoint(root)
            tokenizer, model = FakeTokenizer(), FakeModel()
            tokenizer_patch, model_patch = self.patched_components(tokenizer, model)

            with tokenizer_patch as tokenizer_loader, model_patch as model_loader:
                classifier = get_educational_classifier(str(path), device="cpu")
                first = classifier.classify_sentence("Ensina frações.")
                second = classifier.classify_sentence("Somente uma saudação.")

                self.assertEqual(first.predicted_label, "Educacional")
                self.assertEqual(second.predicted_label, "Não educacional")
                self.assertIs(
                    classifier,
                    get_educational_classifier(str(path), device="cpu"),
                )
                self.assertEqual(tokenizer_loader.call_count, 1)
                self.assertEqual(model_loader.call_count, 1)
                self.assertEqual(model.eval_calls, 1)

    def test_classifies_one_sentence_with_optional_softmax_class_scores(self):
        with tempfile.TemporaryDirectory() as root:
            path = self.make_checkpoint(root)
            tokenizer, model = FakeTokenizer(), FakeModel()
            tokenizer_patch, model_patch = self.patched_components(tokenizer, model)

            with tokenizer_patch, model_patch:
                result = EducationalClassifier(path, device="cpu").classify_sentence(
                    "  Ensina a somar!  ", include_class_scores=True
                )

            self.assertEqual(result.text, "  Ensina a somar!  ")
            self.assertEqual(result.cleaned_text, "Ensina a somar!")
            self.assertEqual(result.predicted_id, 1)
            self.assertEqual(result.predicted_label, "Educacional")
            self.assertAlmostEqual(result.class_scores["Educacional"], 0.689974, places=5)

    def test_batch_uses_official_tokenization_and_inference_mode_without_training(self):
        with tempfile.TemporaryDirectory() as root:
            path = self.make_checkpoint(root)
            tokenizer, model = FakeTokenizer(), FakeModel()
            tokenizer_patch, model_patch = self.patched_components(tokenizer, model)

            with tokenizer_patch, model_patch:
                results = EducationalClassifier(
                    path, device="cpu", batch_size=2
                ).classify_sentences(
                    ["Ensina ciência.", "Olá!", "Ensina história."],
                    include_class_scores=False,
                )

            self.assertEqual([item.predicted_id for item in results], [1, 0, 1])
            self.assertEqual(len(tokenizer.calls), 2)
            for _, options in tokenizer.calls:
                self.assertEqual(options["max_length"], 128)
                self.assertTrue(options["truncation"])
                self.assertEqual(options["padding"], True)
                self.assertEqual(options["return_tensors"], "pt")
            self.assertEqual(model.inference_grad_states, [False, False])

    def test_invalid_texts_produce_unavailable_analysis_without_loading_model(self):
        with tempfile.TemporaryDirectory() as root:
            path = self.make_checkpoint(root)
            with patch(
                "app.services.educational_classifier.AutoTokenizer.from_pretrained"
            ) as tokenizer_loader, patch(
                "app.services.educational_classifier.AutoModelForSequenceClassification.from_pretrained"
            ) as model_loader:
                result = EducationalClassifier(path, device="cpu").analyze_sentences(
                    [None, "", "   ", 42, "https://example.com"]
                )

            self.assertEqual(result.status, "unavailable")
            self.assertEqual(result.reason, "no_valid_sentences")
            self.assertEqual(result.analyzed_sentences, 0)
            self.assertIsNone(result.educational_ratio)
            self.assertIsNone(result.educational_percentage)
            tokenizer_loader.assert_not_called()
            model_loader.assert_not_called()

    def test_empty_list_produces_unavailable_analysis(self):
        with tempfile.TemporaryDirectory() as root:
            path = self.make_checkpoint(root)
            result = EducationalClassifier(path, device="cpu").analyze_sentences([])

            self.assertEqual(result.status, "unavailable")
            self.assertEqual(result.analyzed_sentences, 0)
            self.assertEqual(result.classifications, [])


class EducationalProportionTests(unittest.TestCase):
    def classification(self, predicted_id: int) -> SentenceClassification:
        label = "Educacional" if predicted_id == 1 else "Não educacional"
        return SentenceClassification(
            text=f"frase-{predicted_id}",
            cleaned_text=f"frase-{predicted_id}",
            predicted_id=predicted_id,
            predicted_label=label,
            class_scores=None,
        )

    def test_eight_of_ten_predicted_labels_equal_eighty_percent(self):
        predictions = [self.classification(1) for _ in range(8)]
        predictions.extend(self.classification(0) for _ in range(2))

        result = calculate_educational_proportion(
            predictions, educational_label_id=1
        )

        self.assertEqual(result.status, "ok")
        self.assertEqual(result.analyzed_sentences, 10)
        self.assertEqual(result.educational_sentences, 8)
        self.assertEqual(result.non_educational_sentences, 2)
        self.assertEqual(result.educational_ratio, 0.8)
        self.assertEqual(result.educational_percentage, 80.0)
        self.assertIs(result.classifications, predictions)

    def test_no_classifications_is_unavailable_instead_of_zero_percent(self):
        result = calculate_educational_proportion([], educational_label_id=1)

        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.reason, "no_valid_sentences")
        self.assertIsNone(result.educational_ratio)
        self.assertIsNone(result.educational_percentage)


if __name__ == "__main__":
    unittest.main()
