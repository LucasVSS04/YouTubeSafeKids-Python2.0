"""Integração do filtro educacional com o BERTimbau local definitivo."""

from __future__ import annotations

from collections.abc import Sized
import logging
import threading
from typing import Any, Callable, Dict, Optional

from app.services.educational_classifier import (
    EDUCATIONAL_LABEL,
    EducationalClassifier,
    get_educational_classifier,
)
from app.services.educational_video_scoring import (
    calculate_educational_video_score,
)
from app.services.transcript_processing import process_transcript

from .base import BaseFilter


SUPPORTED_SAMPLING_STRATEGIES = {"all", "stratified"}
logger = logging.getLogger(__name__)


class EducationalFilter(BaseFilter):
    """Classifica somente frases reconstruídas de ``transcript_fragments``."""

    def __init__(
        self,
        classifier: Optional[EducationalClassifier] = None,
        *,
        classifier_factory: Optional[Callable[[], EducationalClassifier]] = None,
        default_sampling_strategy: str = "stratified",
    ) -> None:
        if classifier is not None and classifier_factory is not None:
            raise ValueError("Informe classifier ou classifier_factory, não ambos")
        if default_sampling_strategy not in SUPPORTED_SAMPLING_STRATEGIES:
            raise ValueError("Estratégia de amostragem inválida")

        super().__init__(
            name="Educacional",
            description="Classifica frases da transcrição com o BERTimbau local",
            default_enabled=True,
        )
        self.default_sampling_strategy = default_sampling_strategy
        self._classifier = classifier
        self._classifier_factory = classifier_factory or get_educational_classifier
        self._classifier_lock = threading.Lock()

    def _get_classifier(self) -> EducationalClassifier:
        if self._classifier is not None:
            return self._classifier
        with self._classifier_lock:
            if self._classifier is None:
                self._classifier = self._classifier_factory()
        return self._classifier

    @staticmethod
    def _is_supported_language(video_data: Dict[str, Any]) -> bool:
        language = video_data.get("transcript_language", video_data.get("language"))
        if language is None:
            return True
        if not isinstance(language, str):
            return False
        normalized = language.strip().lower().replace("_", "-")
        return not normalized or normalized == "pt" or normalized.startswith("pt-")

    @staticmethod
    def _unavailable_result(
        status: str,
        strategy: str,
        *,
        available_sentences: int = 0,
        available_region_counts: Optional[Dict[str, int]] = None,
        selected_region_counts: Optional[Dict[str, int]] = None,
    ) -> Dict[str, Any]:
        empty_regions = {"start": 0, "middle": 0, "end": 0}
        return {
            "status": status,
            "educational_score": None,
            "educational_score_percentage": None,
            "educational_label_ratio": None,
            "available_sentences": available_sentences,
            "analyzed_sentences": 0,
            "educational_sentences": 0,
            "non_educational_sentences": 0,
            "sampling_strategy": strategy,
            "available_region_counts": available_region_counts or empty_regions,
            "selected_region_counts": selected_region_counts or empty_regions,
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

    def process(
        self,
        video_data: Dict[str, Any],
        *,
        sampling_strategy: Optional[str] = None,
        include_individual_results: bool = True,
    ) -> Dict[str, Any]:
        """Processa fragmentos reais; nunca usa título, descrição ou texto legado."""

        strategy = sampling_strategy or self.default_sampling_strategy
        if strategy not in SUPPORTED_SAMPLING_STRATEGIES:
            raise ValueError("Estratégia de amostragem inválida")

        transcript_status = video_data.get("transcript_status")
        if transcript_status == "unsupported_language":
            return self._unavailable_result("unsupported_language", strategy)
        if transcript_status == "request_error":
            return self._unavailable_result("request_error", strategy)

        fragments = video_data.get("transcript_fragments")
        if fragments is None or (
            isinstance(fragments, Sized) and len(fragments) == 0
        ):
            return self._unavailable_result("no_transcript", strategy)
        if not self._is_supported_language(video_data):
            return self._unavailable_result("unsupported_language", strategy)

        transcript = process_transcript(fragments, strategy=strategy)
        if transcript.status != "ok":
            return self._unavailable_result("no_valid_sentences", strategy)

        texts = [sentence.text for sentence in transcript.selected_sentences]
        try:
            classifier = self._get_classifier()
            classifications = classifier.classify_sentences(
                texts,
                include_class_scores=True,
            )
            if len(classifications) != len(texts):
                raise RuntimeError("O classificador não retornou uma classe por frase")
            analysis = calculate_educational_video_score(
                classifications,
                transcript.selected_sentences,
                educational_label_id=classifier.educational_label_id,
            )
        except Exception:
            logger.exception("Falha na classificação educacional local")
            return self._unavailable_result(
                "model_error",
                strategy,
                available_sentences=transcript.available_count,
                available_region_counts=transcript.available_region_counts,
                selected_region_counts=transcript.selected_region_counts,
            )

        result: Dict[str, Any] = {
            "status": "ok",
            "educational_score": analysis.educational_score,
            "educational_score_percentage": analysis.educational_score_percentage,
            "educational_label_ratio": analysis.educational_label_ratio,
            "available_sentences": transcript.available_count,
            "analyzed_sentences": analysis.analyzed_sentences,
            "educational_sentences": analysis.educational_sentences,
            "non_educational_sentences": analysis.non_educational_sentences,
            "sampling_strategy": strategy,
            "available_region_counts": transcript.available_region_counts,
            "selected_region_counts": transcript.selected_region_counts,
            "contributing_regions": analysis.contributing_regions,
            "score_method": "mean_of_available_region_means",
            "score_note": (
                "Pontuações softmax do modelo; não representam "
                "probabilidades calibradas."
            ),
            "regional_scores": {
                region: {
                    "status": regional.status,
                    "analyzed_sentences": regional.analyzed_sentences,
                    "score": regional.score,
                    "score_percentage": regional.score_percentage,
                }
                for region, regional in analysis.regional_scores.items()
            },
        }
        result["individual_results"] = [
            {
                "index": sentence.index,
                "text": classification.text,
                "start": sentence.start,
                "end": sentence.end,
                "region": sentence.region,
                "predicted_id": classification.predicted_id,
                "predicted_label": classification.predicted_label,
                "educational_class_score": classification.class_scores[
                    EDUCATIONAL_LABEL
                ],
            }
            for sentence, classification in zip(
                transcript.selected_sentences, classifications
            )
        ]
        return result

    def get_filter_info(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "enabled": self.enabled,
            "type": "educational",
            "default_value": 100,
            "input_field": "transcript_fragments",
            "sampling_strategies": sorted(SUPPORTED_SAMPLING_STRATEGIES),
        }

    def get_loaded_model_provenance(self) -> Optional[Dict[str, Any]]:
        """Retorna identificação segura do checkpoint já instanciado, sem carregá-lo."""

        classifier = self._classifier
        if classifier is None:
            return None

        model_path = getattr(classifier, "model_path", None)
        checkpoint = getattr(model_path, "name", None)
        return {
            "checkpoint": checkpoint if isinstance(checkpoint, str) else None,
            "input_mode": "sentence",
            "max_length": 128,
            "labels": ["Não educacional", "Educacional"],
        }
