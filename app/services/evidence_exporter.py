"""Exportação atômica de evidências já produzidas por uma busca de vídeos."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import tempfile
from typing import Any, Mapping, Optional, Sequence
from uuid import uuid4


_REGIONS = ("start", "middle", "end")
_SENSITIVE_KEY_PARTS = (
    "key",
    "token",
    "secret",
    "password",
    "credential",
    "authorization",
)
_REL_TOLERANCE = 1e-9
_ABS_TOLERANCE = 1e-12


class EvidenceExportError(RuntimeError):
    """Indica que a evidência não pôde ser validada ou persistida."""


@dataclass(frozen=True)
class EvidenceExportResult:
    execution_id: str
    filename: str


def _is_sensitive_key(key: Any) -> bool:
    return isinstance(key, str) and any(
        part in key.lower() for part in _SENSITIVE_KEY_PARTS
    )


def _sanitize(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _sanitize(item)
            for key, item in value.items()
            if not _is_sensitive_key(key)
        }
    if isinstance(value, (list, tuple)):
        return [_sanitize(item) for item in value]
    if isinstance(value, Path):
        return value.name
    if value is None or isinstance(value, (str, bool, int, float)):
        if isinstance(value, float) and not math.isfinite(value):
            raise EvidenceExportError("Valor numérico não finito")
        return value
    raise EvidenceExportError("Valor não serializável na evidência")


def _number(value: Any, field: str, *, allow_none: bool = False) -> Optional[float]:
    if value is None and allow_none:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise EvidenceExportError(f"Campo numérico inválido: {field}")
    numeric = float(value)
    if not math.isfinite(numeric):
        raise EvidenceExportError(f"Campo numérico não finito: {field}")
    return numeric


def _same(left: float, right: float) -> bool:
    return math.isclose(
        left,
        right,
        rel_tol=_REL_TOLERANCE,
        abs_tol=_ABS_TOLERANCE,
    )


class EvidenceExporter:
    """Monta e persiste uma evidência sem alterar o resultado da busca."""

    def __init__(self, export_dir: Path | str) -> None:
        self._export_dir = Path(export_dir)

    def export(
        self,
        *,
        query: str,
        candidates: Sequence[Mapping[str, Any]],
        processed_videos: Sequence[Mapping[str, Any]],
        sampling_strategy: str,
        model: Optional[Mapping[str, Any]],
        source_context: Optional[Mapping[str, Any]] = None,
    ) -> EvidenceExportResult:
        execution_id = str(uuid4())
        document = self._build_document(
            execution_id=execution_id,
            query=query,
            candidates=candidates,
            processed_videos=processed_videos,
            sampling_strategy=sampling_strategy,
            model=model,
            source_context=source_context,
        )
        self._write_document(execution_id, document)
        return EvidenceExportResult(
            execution_id=execution_id,
            filename=f"{execution_id}.json",
        )

    def _build_document(
        self,
        *,
        execution_id: str,
        query: str,
        candidates: Sequence[Mapping[str, Any]],
        processed_videos: Sequence[Mapping[str, Any]],
        sampling_strategy: str,
        model: Optional[Mapping[str, Any]],
        source_context: Optional[Mapping[str, Any]] = None,
    ) -> dict[str, Any]:
        if not isinstance(query, str) or not query.strip():
            raise EvidenceExportError("Consulta inválida")
        if not isinstance(sampling_strategy, str) or not sampling_strategy:
            raise EvidenceExportError("Estratégia de amostragem inválida")

        candidate_ids = [self._video_id(video) for video in candidates]
        filtered_ids = [self._video_id(video) for video in processed_videos]
        candidate_positions = {
            video_id: position
            for position, video_id in enumerate(candidate_ids, start=1)
            if video_id is not None
        }
        document = {
            "schema_version": 1,
            "execution_id": execution_id,
            "evidence_export_id": execution_id,
            "candidate_source": "youtube",
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "query": query,
            "sampling_strategy": sampling_strategy,
            "model": _sanitize(model) if model is not None else None,
            "candidate_order": candidate_ids,
            "filtered_order": filtered_ids,
            "videos": [
                self._export_video(
                    video,
                    candidate_position=candidate_positions.get(self._video_id(video)),
                    filtered_position=position,
                )
                for position, video in enumerate(processed_videos, start=1)
            ],
        }
        if source_context is not None:
            document.update(_sanitize(source_context))
        return document

    @staticmethod
    def _video_id(video: Mapping[str, Any]) -> Optional[str]:
        value = video.get("id") if isinstance(video, Mapping) else None
        return value if isinstance(value, str) and value else None

    def _export_video(
        self,
        video: Mapping[str, Any],
        *,
        candidate_position: Optional[int],
        filtered_position: int,
    ) -> dict[str, Any]:
        if not isinstance(video, Mapping):
            raise EvidenceExportError("Vídeo processado inválido")
        video_id = self._video_id(video)
        result = video.get("filter_results", {}).get("Educacional")
        if not isinstance(result, Mapping):
            raise EvidenceExportError("Resultado educacional ausente")
        analysis = self._export_analysis(result)
        if video.get("candidate_source") == "local" and analysis["status"] == "ok":
            # Reconstrução determinística para conferir a origem; não repete inferência.
            from app.services.transcript_processing import process_transcript

            transcript = process_transcript(
                video.get("transcript_fragments"), strategy=analysis["sampling_strategy"]
            )
            items = analysis["individual_results"]
            if transcript.status != "ok" or len(items) != len(transcript.selected_sentences):
                raise EvidenceExportError("Frases locais não correspondem à transcrição")
            for item, sentence in zip(items, transcript.selected_sentences):
                if any(item.get(field) != getattr(sentence, field)
                       for field in ("index", "text", "start", "end", "region")):
                    raise EvidenceExportError("Frase local diverge dos fragmentos cadastrados")
                item["source_fragment_indices"] = list(sentence.source_fragment_indices)
        return {
            "id": video_id,
            "url": (
                f"https://www.youtube.com/watch?v={video_id}"
                if video_id is not None
                else None
            ),
            "title": video.get("title") if isinstance(video.get("title"), str) else None,
            "channel_title": (
                video.get("channel_title")
                if isinstance(video.get("channel_title"), str)
                else None
            ),
            "duration": video.get("duration") if isinstance(video.get("duration"), str) else None,
            "duration_seconds": _number(
                video.get("duration_seconds"), "duration_seconds", allow_none=True
            ),
            "view_count": _number(video.get("view_count"), "view_count", allow_none=True),
            "candidate_position": candidate_position,
            "filtered_position": filtered_position,
            "transcript_status": (
                video.get("transcript_status")
                if isinstance(video.get("transcript_status"), str)
                else None
            ),
            "transcript_language": (
                video.get("transcript_language")
                if isinstance(video.get("transcript_language"), str)
                else None
            ),
            "transcript_error": (
                video.get("transcript_error")
                if isinstance(video.get("transcript_error"), str)
                else None
            ),
            "original_position": video.get("original_position", candidate_position),
            "metadata_provenance": _sanitize(video.get("metadata_provenance")),
            "transcript_provenance": _sanitize(video.get("transcript_provenance")),
            "analysis": analysis,
        }

    def _export_analysis(self, result: Mapping[str, Any]) -> dict[str, Any]:
        status = result.get("status")
        if not isinstance(status, str):
            raise EvidenceExportError("Status de análise inválido")
        analysis = {
            "status": status,
            "sampling_strategy": (
                result.get("sampling_strategy")
                if isinstance(result.get("sampling_strategy"), str)
                else None
            ),
            "available_sentences": result.get("available_sentences"),
            "analyzed_sentences": result.get("analyzed_sentences"),
            "educational_sentences": result.get("educational_sentences"),
            "non_educational_sentences": result.get("non_educational_sentences"),
            "educational_label_ratio": result.get("educational_label_ratio"),
            "educational_score": result.get("educational_score"),
            "educational_score_percentage": result.get("educational_score_percentage"),
            "selected_region_counts": _sanitize(result.get("selected_region_counts", {})),
            "regional_scores": _sanitize(result.get("regional_scores", {})),
            "individual_results": _sanitize(result.get("individual_results", [])),
        }
        if status == "ok":
            self._validate_available_analysis(analysis)
        else:
            if analysis["educational_score"] is not None:
                raise EvidenceExportError("Análise indisponível com score")
            if analysis["educational_score_percentage"] is not None:
                raise EvidenceExportError("Análise indisponível com percentual")
            if analysis["individual_results"]:
                raise EvidenceExportError("Análise indisponível com frases")
        return analysis

    def _validate_available_analysis(self, analysis: Mapping[str, Any]) -> None:
        analyzed = analysis.get("analyzed_sentences")
        if isinstance(analyzed, bool) or not isinstance(analyzed, int) or analyzed <= 0:
            raise EvidenceExportError("Quantidade de frases analisadas inválida")
        individual_results = analysis.get("individual_results")
        if not isinstance(individual_results, list) or len(individual_results) != analyzed:
            raise EvidenceExportError("Frases individuais inconsistentes")
        regional_scores = analysis.get("regional_scores")
        counts = analysis.get("selected_region_counts")
        if not isinstance(regional_scores, Mapping) or not isinstance(counts, Mapping):
            raise EvidenceExportError("Scores regionais ausentes")

        available_scores = []
        for region in _REGIONS:
            region_items = [
                item
                for item in individual_results
                if isinstance(item, Mapping) and item.get("region") == region
            ]
            regional = regional_scores.get(region)
            if not isinstance(regional, Mapping):
                raise EvidenceExportError("Região ausente")
            count = counts.get(region)
            if isinstance(count, bool) or not isinstance(count, int) or count != len(region_items):
                raise EvidenceExportError("Contagem regional inconsistente")
            regional_count = regional.get("analyzed_sentences")
            if (
                isinstance(regional_count, bool)
                or not isinstance(regional_count, int)
                or regional_count != len(region_items)
            ):
                raise EvidenceExportError("Quantidade regional analisada inconsistente")
            if not region_items:
                if regional.get("score") is not None:
                    raise EvidenceExportError("Região vazia com score")
                continue
            scores = [
                _number(item.get("educational_class_score"), "educational_class_score")
                for item in region_items
            ]
            actual_score = _number(regional.get("score"), "regional_score")
            expected_score = sum(scores) / len(scores)
            if not _same(actual_score, expected_score):
                raise EvidenceExportError("Score regional inconsistente")
            percentage = _number(regional.get("score_percentage"), "regional_percentage")
            if not _same(percentage, actual_score * 100):
                raise EvidenceExportError("Percentual regional inconsistente")
            available_scores.append(actual_score)

        global_score = _number(analysis.get("educational_score"), "educational_score")
        expected_global = sum(available_scores) / len(available_scores)
        if not _same(global_score, expected_global):
            raise EvidenceExportError("Score global inconsistente")
        global_percentage = _number(
            analysis.get("educational_score_percentage"), "educational_score_percentage"
        )
        if not _same(global_percentage, global_score * 100):
            raise EvidenceExportError("Percentual global inconsistente")

    def _write_document(self, execution_id: str, document: Mapping[str, Any]) -> None:
        temporary_path: Optional[Path] = None
        try:
            self._export_dir.mkdir(parents=True, exist_ok=True)
            target = self._export_dir / f"{execution_id}.json"
            descriptor, raw_temporary_path = tempfile.mkstemp(
                prefix=f".{execution_id}-",
                suffix=".tmp",
                dir=self._export_dir,
            )
            temporary_path = Path(raw_temporary_path)
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(document, handle, ensure_ascii=False, indent=2, allow_nan=False)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, target)
            temporary_path = None
        except (OSError, TypeError, ValueError) as error:
            raise EvidenceExportError("Não foi possível salvar a evidência") from error
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
