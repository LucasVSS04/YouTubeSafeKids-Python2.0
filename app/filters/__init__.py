"""Registro e agregação de filtros com imports legados sob demanda."""

from __future__ import annotations

from importlib import import_module
import math
from typing import Any, Dict, List, Mapping, Optional

from .base import BaseFilter
from .educational import EducationalFilter


_LEGACY_FILTER_IMPORTS = {
    "DurationFilter": (".duration", "DurationFilter"),
    "AgeRatingFilter": (".age_rating", "AgeRatingFilter"),
    "ToxicityFilter": (".toxicity", "ToxicityFilter"),
    "inappropriateFilter": (".inappropriate", "inappropriateFilter"),
    "DiversityFilter": (".diversity", "DiversityFilter"),
    "InteractivityFilter": (".interactivity", "InteractivityFilter"),
    "EngagementFilter": (".engagement", "EngagementFilter"),
    "SentimentFilter": (".sentiment", "SentimentFilter"),
    "SensitiveFilter": (".sensitive", "SensitiveFilter"),
}

__all__ = [
    "BaseFilter",
    "EducationalFilter",
    "FilterManager",
    "filter_manager",
    "get_all_filters",
]


def __getattr__(name: str):
    """Mantém filtros antigos disponíveis sem importá-los na inicialização."""

    target = _LEGACY_FILTER_IMPORTS.get(name)
    if target is None:
        raise AttributeError(name)
    module_name, attribute_name = target
    value = getattr(import_module(module_name, __name__), attribute_name)
    globals()[name] = value
    return value


class FilterManager:
    """Registra filtros e calcula a média ponderada dos resultados válidos."""

    def __init__(self) -> None:
        self.filters: Dict[str, BaseFilter] = {}

    def register_filter(self, name: str, filter_instance: BaseFilter) -> None:
        self.filters[name] = filter_instance

    def get_filter(self, name: str) -> Optional[BaseFilter]:
        return self.filters.get(name)

    def get_all_filters(self) -> Dict[str, BaseFilter]:
        return self.filters

    def get_enabled_filters(
        self, filter_weights: Dict[str, Any]
    ) -> Dict[str, BaseFilter]:
        if not filter_weights:
            return {}
        return {
            name: instance
            for name, instance in self.filters.items()
            if name in filter_weights and instance.is_enabled()
        }

    @staticmethod
    def _positive_weight(weight_info: Any) -> Optional[float]:
        if isinstance(weight_info, Mapping):
            if "weight" not in weight_info:
                return None
            raw_weight = weight_info["weight"]
        else:
            raw_weight = weight_info
        if isinstance(raw_weight, bool):
            return None
        try:
            weight = float(raw_weight)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(weight) or weight <= 0:
            return None
        return weight

    @staticmethod
    def _numeric_score(result: Any) -> Optional[float]:
        if isinstance(result, Mapping):
            if result.get("status") != "ok":
                return None
            value = result.get("educational_score")
        else:
            value = result
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        score = float(value)
        return score if math.isfinite(score) else None

    def process_video(
        self,
        video: Dict[str, Any],
        filter_weights: Dict[str, Any],
    ) -> Dict[str, Any]:
        if not isinstance(video, dict):
            video = {}

        filter_scores: Dict[str, Optional[float]] = {}
        filter_results: Dict[str, Dict[str, Any]] = {}
        filter_errors: Dict[str, str] = {}
        weighted_sum = 0.0
        total_weight = 0.0

        if "id" not in video or "title" not in video:
            return {
                **video,
                "filter_scores": filter_scores,
                "filter_results": filter_results,
                "filter_errors": filter_errors,
                "final_score": None,
            }

        for name, filter_instance in self.get_enabled_filters(filter_weights).items():
            weight_info = filter_weights[name]
            weight = self._positive_weight(weight_info)
            if weight is None:
                filter_scores[name] = None
                filter_errors[name] = "weight_must_be_positive"
                continue

            if isinstance(weight_info, Mapping) and "type" in weight_info:
                key = "duração_type" if name == "Duração" else f"{name.lower()}_type"
                video[key] = weight_info["type"]

            try:
                filter_result = filter_instance.process(video)
            except Exception:
                filter_scores[name] = None
                filter_errors[name] = "processing_error"
                continue

            if isinstance(filter_result, Mapping):
                filter_results[name] = dict(filter_result)
            score = self._numeric_score(filter_result)
            filter_scores[name] = score
            if score is None:
                continue

            weighted_sum += score * weight
            total_weight += weight

        final_score = weighted_sum / total_weight if total_weight > 0 else None
        return {
            **video,
            "filter_scores": filter_scores,
            "filter_results": filter_results,
            "filter_errors": filter_errors,
            "final_score": final_score,
        }

    def get_filter_info(self) -> List[Dict[str, Any]]:
        return [instance.get_filter_info() for instance in self.filters.values()]


filter_manager = FilterManager()


def get_all_filters() -> Dict[str, BaseFilter]:
    return filter_manager.filters
