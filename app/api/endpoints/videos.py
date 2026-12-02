"""Endpoints de vídeo com dependências externas carregadas sob demanda.

A fonte do YouTube fornece ``transcript_fragments`` com ``text``, ``start``
e ``duration`` originais. O campo ``transcription`` permanece apenas para
compatibilidade legada e não alimenta o filtro educacional.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import math
from typing import Any, Dict, List, Optional
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query

from ...core.config import get_settings
from ...filters import FilterManager, filter_manager
from ...services.evidence_exporter import EvidenceExporter
from ...services.local_demo_corpus import (
    LocalDemoCorpus, CorpusNotFoundError, CorpusValidationError,
)


router = APIRouter()
logger = logging.getLogger(__name__)


def get_video_source(
    mode: Literal["youtube", "local"] = "youtube",
    settings: Any = Depends(get_settings),
):
    """Cria o cliente real somente quando o endpoint de busca for chamado."""

    if not hasattr(settings, "YOUTUBE_API_KEY"):
        settings = get_settings()
    if mode == "local":
        return LocalDemoCorpus(settings.DEMO_CORPUS_DIR)
    if not settings.YOUTUBE_API_KEY:
        raise HTTPException(
            status_code=503,
            detail="YouTube API key não configurada",
        )
    from ...core.youtube import YouTubeAPI

    return YouTubeAPI(settings.YOUTUBE_API_KEY)


def get_filter_manager() -> FilterManager:
    return filter_manager


def get_evidence_exporter(settings: Any = Depends(get_settings)) -> EvidenceExporter:
    """Cria o exportador opcional sem iniciar buscas ou inferências."""

    if not hasattr(settings, "EVIDENCE_EXPORT_DIR"):
        settings = get_settings()
    return EvidenceExporter(settings.EVIDENCE_EXPORT_DIR)


@router.get("/corpora/")
async def get_corpora(settings: Any = Depends(get_settings)):
    try:
        return await asyncio.to_thread(LocalDemoCorpus(settings.DEMO_CORPUS_DIR).list_corpora)
    except CorpusValidationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


def _loaded_model_provenance(manager: FilterManager) -> Any:
    educational_filter = manager.get_all_filters().get("Educacional")
    getter = getattr(educational_filter, "get_loaded_model_provenance", None)
    return getter() if callable(getter) else None


def _video_sort_key(video: Dict[str, Any]) -> tuple[bool, float]:
    """Mantém scores válidos em ordem decrescente e ``None`` ao final."""

    score = video.get("final_score")
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        return False, 0.0
    numeric_score = float(score)
    if not math.isfinite(numeric_score):
        return False, 0.0
    return True, numeric_score


@router.get("/search/")
async def search_videos(
    query: str,
    filter_weights: str = Query(...),
    export_evidence: bool = Query(False),
    evidence_access_token: Optional[str] = Header(
        default=None,
        alias="X-Evidence-Export-Token",
    ),
    video_source: Any = Depends(get_video_source),
    manager: FilterManager = Depends(get_filter_manager),
    evidence_settings: Any = Depends(get_settings),
    evidence_exporter: Any = Depends(get_evidence_exporter),
) -> Dict[str, Any]:
    """Busca na fonte injetada e aplica somente os filtros habilitados."""

    try:
        try:
            parsed_weights = json.loads(filter_weights)
        except (TypeError, json.JSONDecodeError):
            parsed_weights = {}
        if not isinstance(parsed_weights, dict):
            parsed_weights = {}

        video_duration = None
        duration_info = parsed_weights.get("Duração")
        if isinstance(duration_info, dict):
            video_duration = duration_info.get("type")

        videos = await video_source.search_videos(
            query,
            video_duration=video_duration,
        )
        candidate_videos = list(videos)
        processed_videos = []
        for video in candidate_videos:
            processed_videos.append(
                await asyncio.to_thread(
                    manager.process_video,
                    video,
                    parsed_weights,
                )
            )
        processed_videos.sort(key=_video_sort_key, reverse=True)
        response: Dict[str, Any] = {
            "videos": processed_videos,
            "total": len(processed_videos),
        }
        source_context = getattr(video_source, "source_context", None)
        if isinstance(source_context, dict) and source_context.get("candidate_source") == "local":
            # Seleção antes dos scores: primeiros três candidatos na ordem coletada.
            selected_ids = {video["id"] for video in candidate_videos[:3]}
            display_order = [video["id"] for video in processed_videos if video["id"] in selected_ids]
            source_context = {**source_context, "display_selection": "first_3_original_positions",
                              "display_order": display_order}
            response["source"] = source_context
            response["display_order"] = display_order
        if not export_evidence:
            return response

        if not bool(getattr(evidence_settings, "EVIDENCE_EXPORT_ENABLED", False)):
            response["evidence_export"] = {
                "status": "disabled",
                "execution_id": None,
                "filename": None,
            }
            return response

        configured_token = getattr(
            evidence_settings,
            "EVIDENCE_EXPORT_ACCESS_TOKEN",
            None,
        )
        if (
            not isinstance(configured_token, str)
            or not configured_token
            or not isinstance(evidence_access_token, str)
            or not hmac.compare_digest(evidence_access_token, configured_token)
        ):
            response["evidence_export"] = {
                "status": "unauthorized",
                "execution_id": None,
                "filename": None,
            }
            return response

        try:
            extra_context = {"source_context": source_context} if isinstance(source_context, dict) else {}
            exported = evidence_exporter.export(
                query=query,
                candidates=candidate_videos,
                processed_videos=processed_videos,
                sampling_strategy="stratified",
                model=_loaded_model_provenance(manager),
                **extra_context,
            )
        except Exception:
            logger.exception("Falha ao exportar evidência diagnóstica")
            response["evidence_export"] = {
                "status": "failed",
                "execution_id": None,
                "filename": None,
            }
            return response

        response["evidence_export"] = {
            "status": "created",
            "execution_id": exported.execution_id,
            "filename": exported.filename,
        }
        response["evidence_export_id"] = exported.execution_id
        return response
    except CorpusNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except CorpusValidationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except HTTPException:
        raise
    except Exception as error:
        logger.exception("Falha ao buscar ou processar vídeos")
        raise HTTPException(
            status_code=500,
            detail="Falha interna ao processar vídeos",
        ) from error


@router.get("/filters/")
async def get_filters(
    manager: FilterManager = Depends(get_filter_manager),
) -> List[Dict[str, Any]]:
    return manager.get_filter_info()
