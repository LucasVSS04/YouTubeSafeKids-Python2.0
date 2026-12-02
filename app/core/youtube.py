"""Cliente do YouTube com aquisição estruturada de transcrições.

As dependências externas são importadas somente ao construir o cliente real.
Testes podem injetar clientes compatíveis sem instalar pacotes ou acessar rede.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterable, Mapping
import json
import logging
from typing import Any, Dict, List, Optional


logger = logging.getLogger(__name__)

PORTUGUESE_TRANSCRIPT_LANGUAGES = ("pt", "pt-BR", "pt-PT")


class YouTubeRequestError(RuntimeError):
    """Falha controlada ao consultar dados de vídeos no YouTube."""


class YouTubeAPI:
    def __init__(
        self,
        api_key: str,
        *,
        youtube_client: Any = None,
        transcript_api: Any = None,
        transcript_error_types: Optional[Mapping[str, tuple[type, ...]]] = None,
        duration_parser: Optional[Callable[[str], Any]] = None,
    ) -> None:
        """Cria o cliente real ou usa dependências explicitamente injetadas."""

        self.api_key = api_key

        if youtube_client is None:
            from googleapiclient.discovery import build

            youtube_client = build("youtube", "v3", developerKey=api_key)
        if transcript_api is None:
            from youtube_transcript_api import YouTubeTranscriptApi

            transcript_api = YouTubeTranscriptApi()
        if transcript_error_types is None:
            from xml.etree.ElementTree import ParseError

            from youtube_transcript_api._errors import (
                CouldNotRetrieveTranscript,
                IpBlocked,
                InvalidVideoId,
                NoTranscriptFound,
                PoTokenRequired,
                RequestBlocked,
                TranscriptsDisabled,
                VideoUnavailable,
                VideoUnplayable,
                YouTubeDataUnparsable,
                YouTubeRequestFailed,
            )

            transcript_error_types = {
                "not_found": (NoTranscriptFound,),
                "no_transcript": (TranscriptsDisabled,),
                "po_token_required": (PoTokenRequired,),
                "request_blocked": (RequestBlocked,),
                "ip_blocked": (IpBlocked,),
                "unparsable": (YouTubeDataUnparsable, ParseError),
                "request_error": (
                    CouldNotRetrieveTranscript,
                    InvalidVideoId,
                    VideoUnavailable,
                    VideoUnplayable,
                    YouTubeRequestFailed,
                ),
            }
        if duration_parser is None:
            from isodate import parse_duration

            duration_parser = parse_duration

        self.youtube = youtube_client
        self._transcript_api = transcript_api
        self._transcript_error_types = {
            name: tuple(error_types)
            for name, error_types in transcript_error_types.items()
        }
        self._duration_parser = duration_parser

    @staticmethod
    def _empty_transcript(
        status: str,
        *,
        language: Optional[str] = None,
        error: Optional[str] = None,
    ) -> Dict[str, Any]:
        return {
            "transcript_status": status,
            "transcript_language": language,
            "transcript_is_generated": None,
            "transcript_fragments": [],
            "transcription": "",
            "transcript_error": error,
        }

    def _transcript_error_matches(self, category: str, error: Exception) -> bool:
        return isinstance(error, self._transcript_error_types.get(category, ()))

    def _transcript_error_code(self, error: Exception) -> str:
        for category, code in (
            ("po_token_required", "po_token_required"),
            ("ip_blocked", "ip_blocked"),
            ("request_blocked", "request_blocked"),
            ("unparsable", "unparseable_response"),
        ):
            if self._transcript_error_matches(category, error):
                return code
        return "request_failed"

    def _request_error_transcript(
        self,
        video_id: str,
        error: Exception,
        *,
        operation: str,
        language: Optional[str] = None,
    ) -> Dict[str, Any]:
        error_code = self._transcript_error_code(error)
        logger.warning(
            "Falha ao %s transcrição do vídeo %s (%s; código=%s)",
            operation,
            video_id,
            type(error).__name__,
            error_code,
        )
        return self._empty_transcript(
            "request_error",
            language=language,
            error=error_code,
        )

    def _get_transcript_data(self, video_id: str) -> Dict[str, Any]:
        """Obtém somente uma transcrição originalmente publicada em português."""

        try:
            transcript_list = self._transcript_api.list(video_id)
        except Exception as error:
            if self._transcript_error_matches("no_transcript", error):
                return self._empty_transcript("no_transcript")
            return self._request_error_transcript(
                video_id,
                error,
                operation="listar",
            )

        try:
            transcript = transcript_list.find_transcript(
                PORTUGUESE_TRANSCRIPT_LANGUAGES
            )
        except Exception as error:
            if not self._transcript_error_matches("not_found", error):
                return self._request_error_transcript(
                    video_id,
                    error,
                    operation="selecionar",
                )

            available_languages = [
                language
                for candidate in transcript_list
                if isinstance(
                    language := getattr(candidate, "language_code", None),
                    str,
                )
                and language
            ]
            if available_languages:
                return self._empty_transcript(
                    "unsupported_language",
                    language=available_languages[0],
                )
            return self._empty_transcript("no_transcript")

        language = getattr(transcript, "language_code", None)
        try:
            fetched_transcript = transcript.fetch(preserve_formatting=False)
            fetched_fragments = fetched_transcript.to_raw_data()
        except Exception as error:
            if self._transcript_error_matches("no_transcript", error):
                return self._empty_transcript(
                    "no_transcript",
                    language=language,
                )
            return self._request_error_transcript(
                video_id,
                error,
                operation="obter",
                language=language,
            )

        if not isinstance(fetched_fragments, Iterable) or isinstance(
            fetched_fragments,
            (str, bytes, Mapping),
        ):
            return self._empty_transcript(
                "request_error",
                language=language,
                error="invalid_response",
            )

        fragments: List[Dict[str, Any]] = []
        for fragment in fetched_fragments:
            if not isinstance(fragment, Mapping):
                continue
            if not {"text", "start", "duration"}.issubset(fragment):
                continue
            fragments.append(
                {
                    "text": fragment["text"],
                    "start": fragment["start"],
                    "duration": fragment["duration"],
                }
            )

        if not fragments:
            logger.warning(
                "Resposta de transcrição sem fragmentos válidos para o vídeo %s",
                video_id,
            )
            return self._empty_transcript(
                "request_error",
                language=language,
                error="unparseable_response",
            )

        transcription = " ".join(
            fragment["text"]
            for fragment in fragments
            if isinstance(fragment["text"], str)
        )
        return {
            "transcript_status": "ok",
            "transcript_language": language,
            "transcript_is_generated": bool(
                getattr(transcript, "is_generated", False)
            ),
            "transcript_fragments": fragments,
            "transcription": transcription,
            "transcript_error": None,
        }

    def _build_video_data(self, item: Mapping[str, Any]) -> Dict[str, Any]:
        snippet = item.get("snippet") or {}
        content_details = item.get("contentDetails") or {}
        statistics = item.get("statistics") or {}
        thumbnails = snippet.get("thumbnails") or {}
        thumbnail = thumbnails.get("high") or thumbnails.get("default") or {}
        duration_text = content_details.get("duration", "PT0S")

        return {
            "id": item["id"],
            "title": snippet.get("title", ""),
            "description": snippet.get("description", ""),
            "thumbnail": thumbnail.get("url", ""),
            "channel_title": snippet.get("channelTitle", ""),
            "published_at": snippet.get("publishedAt"),
            "duration": duration_text,
            "duration_seconds": self._duration_parser(
                duration_text
            ).total_seconds(),
            "view_count": int(statistics.get("viewCount", 0)),
            "like_count": int(statistics.get("likeCount", 0)),
            "comment_count": int(statistics.get("commentCount", 0)),
            "tags": snippet.get("tags", []),
            "category_id": snippet.get("categoryId", ""),
        }

    def _enrich_with_transcript(
        self,
        video_data: Dict[str, Any],
    ) -> Dict[str, Any]:
        return {
            **video_data,
            **self._get_transcript_data(video_data["id"]),
        }

    async def search_videos(
        self,
        query: str,
        max_results: int = 3,
        video_duration: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Busca vídeos e mantém também aqueles cuja análise ficará indisponível."""

        return await asyncio.to_thread(
            self._search_videos_sync,
            query,
            max_results,
            video_duration,
        )

    def _search_videos_sync(
        self,
        query: str,
        max_results: int,
        video_duration: Optional[str],
    ) -> List[Dict[str, Any]]:
        """Executa clientes síncronos fora do loop assíncrono da aplicação."""

        try:
            search_parameters: Dict[str, Any] = {
                "q": query,
                "part": "snippet",
                "maxResults": max_results,
                "type": "video",
                "relevanceLanguage": "pt",
                "safeSearch": "strict",
            }
            if video_duration in {"short", "medium", "long"}:
                search_parameters["videoDuration"] = video_duration

            logger.debug(
                "Parâmetros de busca: %s",
                json.dumps(search_parameters, ensure_ascii=False),
            )
            search_response = (
                self.youtube.search().list(**search_parameters).execute()
            )
            video_ids = [
                item["id"]["videoId"]
                for item in search_response.get("items", [])
                if isinstance(item, Mapping)
                and isinstance(item.get("id"), Mapping)
                and item["id"].get("videoId")
            ]
            if not video_ids:
                return []

            details_response = (
                self.youtube.videos()
                .list(
                    part="snippet,contentDetails,statistics",
                    id=",".join(video_ids),
                )
                .execute()
            )

            videos: List[Dict[str, Any]] = []
            for item in details_response.get("items", []):
                try:
                    video_data = self._build_video_data(item)
                    videos.append(self._enrich_with_transcript(video_data))
                except Exception as error:
                    logger.warning(
                        "Falha ao preparar dados do vídeo %s (%s)",
                        item.get("id", "unknown")
                        if isinstance(item, Mapping)
                        else "unknown",
                        type(error).__name__,
                    )
            return videos
        except Exception as error:
            logger.error(
                "Falha na API de busca do YouTube (%s)",
                type(error).__name__,
            )
            raise YouTubeRequestError(
                "Falha ao consultar a API de vídeos"
            ) from error

    async def get_video_data(self, video_id: str) -> Dict[str, Any]:
        """Obtém um vídeo individual usando o mesmo fluxo de transcrição."""

        return await asyncio.to_thread(self._get_video_data_sync, video_id)

    def _get_video_data_sync(self, video_id: str) -> Dict[str, Any]:
        """Executa a consulta individual no mesmo limite síncrono da busca."""

        try:
            response = (
                self.youtube.videos()
                .list(
                    part="snippet,contentDetails,statistics",
                    id=video_id,
                )
                .execute()
            )
            items = response.get("items", [])
            if not items:
                return {}
            return self._enrich_with_transcript(
                self._build_video_data(items[0])
            )
        except Exception as error:
            logger.error(
                "Falha ao obter dados do vídeo %s (%s)",
                video_id,
                type(error).__name__,
            )
            raise YouTubeRequestError(
                "Falha ao consultar os dados do vídeo"
            ) from error
