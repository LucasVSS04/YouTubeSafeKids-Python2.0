"""Inferência local do classificador educacional BERTimbau definitivo."""

from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import torch
from transformers import AutoModelForSequenceClassification, AutoTokenizer


EDUCATIONAL_LABEL = "Educacional"
NON_EDUCATIONAL_LABEL = "Não educacional"
EXPECTED_INPUT_MODE = "sentence"
EXPECTED_MAX_LENGTH = 128
MODEL_PATH_ENVIRONMENT_VARIABLE = "EDUCATIONAL_MODEL_PATH"


class CheckpointConfigurationError(ValueError):
    """Indica que o checkpoint não corresponde ao experimento definitivo."""


@dataclass(frozen=True)
class SentenceClassification:
    """Resultado da classificação de uma frase válida."""

    text: str
    cleaned_text: str
    predicted_id: int
    predicted_label: str
    class_scores: Optional[Dict[str, float]]


@dataclass(frozen=True)
class EducationalAnalysis:
    """Resumo das classificações educacionais de um conjunto de frases."""

    status: str
    analyzed_sentences: int
    educational_sentences: int
    non_educational_sentences: int
    educational_ratio: Optional[float]
    educational_percentage: Optional[float]
    classifications: List[SentenceClassification]
    reason: Optional[str] = None


def clean_educational_text(value: Any) -> str:
    """Replica a limpeza leve usada para preparar as frases do modelo final."""

    if not isinstance(value, str):
        return ""

    text = re.sub(r"https?://\S+", " ", value)
    text = "".join(
        character
        if (character.isprintable() or character in "\n\t")
        else " "
        for character in text
    )
    text = re.sub(r"\s+", " ", text).strip()
    while len(text) >= 2 and text[0] == text[-1] == '"':
        text = text[1:-1].strip()
    return text


def calculate_educational_proportion(
    classifications: List[SentenceClassification],
    educational_label_id: int,
) -> EducationalAnalysis:
    """Calcula a proporção a partir dos rótulos previstos, nunca das probabilidades."""

    analyzed = len(classifications)
    if analyzed == 0:
        return EducationalAnalysis(
            status="unavailable",
            reason="no_valid_sentences",
            analyzed_sentences=0,
            educational_sentences=0,
            non_educational_sentences=0,
            educational_ratio=None,
            educational_percentage=None,
            classifications=classifications,
        )

    educational = sum(
        item.predicted_id == educational_label_id for item in classifications
    )
    ratio = educational / analyzed
    return EducationalAnalysis(
        status="ok",
        reason=None,
        analyzed_sentences=analyzed,
        educational_sentences=educational,
        non_educational_sentences=analyzed - educational,
        educational_ratio=ratio,
        educational_percentage=ratio * 100,
        classifications=classifications,
    )


def _read_json_object(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        raise CheckpointConfigurationError(f"Arquivo obrigatório ausente: {path.name}")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise CheckpointConfigurationError(
            f"Não foi possível ler {path.name}: {error}"
        ) from error
    if not isinstance(value, dict):
        raise CheckpointConfigurationError(f"{path.name} deve conter um objeto JSON")
    return value


def _normalize_id2label(value: Any) -> Dict[int, str]:
    if not isinstance(value, dict):
        raise CheckpointConfigurationError("id2label ausente ou inválido")
    try:
        return {int(label_id): str(label) for label_id, label in value.items()}
    except (TypeError, ValueError) as error:
        raise CheckpointConfigurationError("id2label contém um ID inválido") from error


def _normalize_label2id(value: Any) -> Dict[str, int]:
    if not isinstance(value, dict):
        raise CheckpointConfigurationError("label2id ausente ou inválido")
    try:
        return {str(label): int(label_id) for label, label_id in value.items()}
    except (TypeError, ValueError) as error:
        raise CheckpointConfigurationError("label2id contém um ID inválido") from error


def _validate_label_mappings(
    id2label_value: Any,
    label2id_value: Any,
) -> tuple[Dict[int, str], Dict[str, int]]:
    id2label = _normalize_id2label(id2label_value)
    label2id = _normalize_label2id(label2id_value)
    expected_labels = {NON_EDUCATIONAL_LABEL, EDUCATIONAL_LABEL}

    if set(id2label) != {0, 1} or set(id2label.values()) != expected_labels:
        raise CheckpointConfigurationError(
            "O checkpoint deve conter exatamente as classes Educacional e Não educacional"
        )
    if set(label2id) != expected_labels or set(label2id.values()) != {0, 1}:
        raise CheckpointConfigurationError(
            "label2id deve mapear exatamente as duas classes para os IDs 0 e 1"
        )
    if any(label2id[label] != label_id for label_id, label in id2label.items()):
        raise CheckpointConfigurationError("id2label e label2id são inconsistentes")

    return id2label, label2id


class EducationalClassifier:
    """Carrega o checkpoint local sob demanda e classifica frases em lotes."""

    def __init__(
        self,
        model_path: Optional[os.PathLike[str] | str] = None,
        *,
        batch_size: int = 16,
        device: Optional[str] = None,
    ) -> None:
        configured_path = model_path or os.getenv(MODEL_PATH_ENVIRONMENT_VARIABLE)
        if not configured_path:
            raise CheckpointConfigurationError(
                f"Informe model_path ou defina {MODEL_PATH_ENVIRONMENT_VARIABLE}"
            )
        if batch_size <= 0:
            raise ValueError("batch_size deve ser positivo")

        self.model_path = Path(configured_path).expanduser().resolve()
        self.batch_size = batch_size
        self.device = torch.device(
            device or ("cuda" if torch.cuda.is_available() else "cpu")
        )
        self._load_lock = threading.Lock()
        self._tokenizer = None
        self._model = None
        self._id2label: Optional[Dict[int, str]] = None
        self._label2id: Optional[Dict[str, int]] = None

    @property
    def educational_label_id(self) -> int:
        self._ensure_loaded()
        return self._label2id[EDUCATIONAL_LABEL]

    @property
    def non_educational_label_id(self) -> int:
        self._ensure_loaded()
        return self._label2id[NON_EDUCATIONAL_LABEL]

    def _validate_checkpoint_files(self) -> tuple[Dict[int, str], Dict[str, int]]:
        if not self.model_path.is_dir():
            raise CheckpointConfigurationError(
                f"Diretório do checkpoint não encontrado: {self.model_path}"
            )

        config = _read_json_object(self.model_path / "config.json")
        metadata = _read_json_object(self.model_path / "training_metadata.json")
        id2label, label2id = _validate_label_mappings(
            config.get("id2label"), config.get("label2id")
        )

        config_num_labels = config.get("num_labels", len(id2label))
        if int(config_num_labels) != 2 or int(metadata.get("num_labels", -1)) != 2:
            raise CheckpointConfigurationError("O checkpoint deve possuir num_labels=2")
        if metadata.get("input_mode") != EXPECTED_INPUT_MODE:
            raise CheckpointConfigurationError(
                "training_metadata.json deve declarar input_mode='sentence'"
            )
        if int(metadata.get("max_length", -1)) != EXPECTED_MAX_LENGTH:
            raise CheckpointConfigurationError(
                f"training_metadata.json deve declarar max_length={EXPECTED_MAX_LENGTH}"
            )

        return id2label, label2id

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return

        with self._load_lock:
            if self._model is not None:
                return

            id2label, label2id = self._validate_checkpoint_files()
            tokenizer = AutoTokenizer.from_pretrained(
                self.model_path, local_files_only=True
            )
            model = AutoModelForSequenceClassification.from_pretrained(
                self.model_path, local_files_only=True
            )

            model_id2label, model_label2id = _validate_label_mappings(
                model.config.id2label, model.config.label2id
            )
            if model_id2label != id2label or model_label2id != label2id:
                raise CheckpointConfigurationError(
                    "A configuração carregada pelo modelo diverge de config.json"
                )
            if int(model.config.num_labels) != 2:
                raise CheckpointConfigurationError("O modelo carregado não possui 2 classes")

            model.to(self.device)
            model.eval()
            self._tokenizer = tokenizer
            self._model = model
            self._id2label = id2label
            self._label2id = label2id

    def classify_sentence(
        self,
        text: Any,
        *,
        include_class_scores: bool = False,
    ) -> Optional[SentenceClassification]:
        """Classifica uma frase ou retorna ``None`` quando ela é inválida."""

        results = self.classify_sentences(
            [text], include_class_scores=include_class_scores
        )
        return results[0] if results else None

    def classify_sentences(
        self,
        texts: Sequence[Any],
        *,
        include_class_scores: bool = False,
    ) -> List[SentenceClassification]:
        """Classifica frases válidas preservando sua ordem e seu texto original."""

        valid_texts = []
        for original_text in texts:
            cleaned_text = clean_educational_text(original_text)
            if cleaned_text:
                valid_texts.append((original_text, cleaned_text))

        if not valid_texts:
            return []

        self._ensure_loaded()
        results: List[SentenceClassification] = []
        for start in range(0, len(valid_texts), self.batch_size):
            batch = valid_texts[start : start + self.batch_size]
            cleaned_batch = [cleaned_text for _, cleaned_text in batch]
            encoded = self._tokenizer(
                cleaned_batch,
                padding=True,
                truncation=True,
                max_length=EXPECTED_MAX_LENGTH,
                return_tensors="pt",
            )
            encoded = {name: tensor.to(self.device) for name, tensor in encoded.items()}

            with torch.inference_mode():
                logits = self._model(**encoded).logits
                predicted_ids = logits.argmax(dim=-1).cpu().tolist()
                score_rows = (
                    torch.softmax(logits, dim=-1).cpu().tolist()
                    if include_class_scores
                    else [None] * len(batch)
                )

            for (original_text, cleaned_text), predicted_id, values in zip(
                batch, predicted_ids, score_rows
            ):
                class_scores = None
                if values is not None:
                    class_scores = {
                        self._id2label[label_id]: float(values[label_id])
                        for label_id in sorted(self._id2label)
                    }
                results.append(
                    SentenceClassification(
                        text=original_text,
                        cleaned_text=cleaned_text,
                        predicted_id=int(predicted_id),
                        predicted_label=self._id2label[int(predicted_id)],
                        class_scores=class_scores,
                    )
                )

        return results

    def analyze_sentences(
        self,
        texts: Sequence[Any],
        *,
        include_class_scores: bool = False,
    ) -> EducationalAnalysis:
        """Classifica as frases e resume a proporção de rótulos educacionais."""

        classifications = self.classify_sentences(
            texts, include_class_scores=include_class_scores
        )
        if not classifications:
            return calculate_educational_proportion(
                classifications, educational_label_id=-1
            )
        return calculate_educational_proportion(
            classifications,
            educational_label_id=self.educational_label_id,
        )


@lru_cache(maxsize=None)
def get_educational_classifier(
    model_path: Optional[str] = None,
    *,
    batch_size: int = 16,
    device: Optional[str] = None,
) -> EducationalClassifier:
    """Retorna a instância compartilhada do classificador para a configuração."""

    return EducationalClassifier(
        model_path=model_path,
        batch_size=batch_size,
        device=device,
    )
