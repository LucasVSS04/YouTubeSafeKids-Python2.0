"""Agregação temporal dos scores educacionais produzidos pelo BERTimbau.

Os valores softmax são tratados como pontuações do modelo. Este módulo não
pressupõe nem declara que sejam probabilidades calibradas.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Dict, List, Optional, Sequence

from app.services.educational_classifier import (
    EDUCATIONAL_LABEL,
    SentenceClassification,
)
from app.services.transcript_processing import TEMPORAL_REGIONS, TranscriptSentence


@dataclass(frozen=True)
class RegionalEducationalScore:
    status: str
    analyzed_sentences: int
    score: Optional[float]
    score_percentage: Optional[float]


@dataclass(frozen=True)
class VideoEducationalScore:
    status: str
    analyzed_sentences: int
    educational_sentences: int
    non_educational_sentences: int
    educational_label_ratio: Optional[float]
    educational_score: Optional[float]
    educational_score_percentage: Optional[float]
    contributing_regions: int
    regional_scores: Dict[str, RegionalEducationalScore]
    classifications: List[SentenceClassification]
    reason: Optional[str] = None


def _empty_regions() -> Dict[str, RegionalEducationalScore]:
    return {
        region: RegionalEducationalScore(
            status="no_sentences",
            analyzed_sentences=0,
            score=None,
            score_percentage=None,
        )
        for region in TEMPORAL_REGIONS
    }


def calculate_educational_video_score(
    classifications: Sequence[SentenceClassification],
    sentences: Sequence[TranscriptSentence],
    *,
    educational_label_id: int,
) -> VideoEducationalScore:
    """Calcula médias regionais e a média das regiões temporais disponíveis."""

    classification_list = list(classifications)
    sentence_list = list(sentences)
    if len(classification_list) != len(sentence_list):
        raise ValueError("Deve existir uma classificação por frase selecionada")
    if not classification_list:
        return VideoEducationalScore(
            status="unavailable",
            reason="no_valid_sentences",
            analyzed_sentences=0,
            educational_sentences=0,
            non_educational_sentences=0,
            educational_label_ratio=None,
            educational_score=None,
            educational_score_percentage=None,
            contributing_regions=0,
            regional_scores=_empty_regions(),
            classifications=[],
        )

    scores_by_region: Dict[str, List[float]] = {
        region: [] for region in TEMPORAL_REGIONS
    }
    for sentence, classification in zip(sentence_list, classification_list):
        if sentence.region not in scores_by_region:
            raise ValueError("Frase selecionada sem região temporal válida")
        class_scores = classification.class_scores
        if not isinstance(class_scores, dict) or EDUCATIONAL_LABEL not in class_scores:
            raise ValueError("Score da classe Educacional ausente")
        score = class_scores[EDUCATIONAL_LABEL]
        if (
            isinstance(score, bool)
            or not isinstance(score, (int, float))
            or not math.isfinite(float(score))
            or not 0.0 <= float(score) <= 1.0
        ):
            raise ValueError("Score da classe Educacional inválido")
        scores_by_region[sentence.region].append(float(score))

    regional_scores: Dict[str, RegionalEducationalScore] = {}
    available_region_scores: List[float] = []
    for region in TEMPORAL_REGIONS:
        values = scores_by_region[region]
        if not values:
            regional_scores[region] = _empty_regions()[region]
            continue
        score = sum(values) / len(values)
        available_region_scores.append(score)
        regional_scores[region] = RegionalEducationalScore(
            status="ok",
            analyzed_sentences=len(values),
            score=score,
            score_percentage=score * 100,
        )

    educational_sentences = sum(
        classification.predicted_id == educational_label_id
        for classification in classification_list
    )
    analyzed_sentences = len(classification_list)
    educational_score = sum(available_region_scores) / len(available_region_scores)
    return VideoEducationalScore(
        status="ok",
        reason=None,
        analyzed_sentences=analyzed_sentences,
        educational_sentences=educational_sentences,
        non_educational_sentences=analyzed_sentences - educational_sentences,
        educational_label_ratio=educational_sentences / analyzed_sentences,
        educational_score=educational_score,
        educational_score_percentage=educational_score * 100,
        contributing_regions=len(available_region_scores),
        regional_scores=regional_scores,
        classifications=classification_list,
    )
