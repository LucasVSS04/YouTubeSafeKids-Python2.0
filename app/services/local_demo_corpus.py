"""Fonte local de entradas documentadas; não calcula nem aceita classificações."""
from __future__ import annotations

import asyncio
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import re
import unicodedata
from typing import Any


VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}\Z")
_METADATA = {
    "description", "thumbnail", "published_at", "duration", "duration_seconds",
    "view_count", "like_count", "comment_count", "tags", "category_id",
}


class CorpusValidationError(ValueError):
    """Corpus incompleto ou inconsistente; nunca permite fallback de fonte."""


class CorpusNotFoundError(LookupError):
    """Consulta não cadastrada na fonte local."""


def normalize_query(query: str) -> str:
    return " ".join(unicodedata.normalize("NFC", query).split()).casefold()


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise CorpusValidationError(message)


def _object(value: Any, required: set[str], optional: set[str], name: str) -> dict:
    _require(isinstance(value, dict), f"{name}: objeto esperado")
    _require(required <= value.keys(), f"{name}: campos obrigatórios ausentes")
    _require(value.keys() <= required | optional, f"{name}: campos não permitidos")
    return value


def _text(value: Any, name: str) -> str:
    _require(isinstance(value, str) and bool(value.strip()), f"{name}: texto obrigatório")
    return value


def _date(value: Any, name: str) -> None:
    _text(value, name)
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise CorpusValidationError(f"{name}: data ISO inválida") from error
    _require(date.tzinfo is not None and date.utcoffset() is not None,
             f"{name}: informe data, hora e fuso")


def _number(value: Any, name: str) -> None:
    _require(isinstance(value, (int, float)) and not isinstance(value, bool)
             and math.isfinite(value) and value >= 0, f"{name}: número não negativo esperado")


def _read_json(path: Path) -> tuple[dict, str]:
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8-sig"))
    except (OSError, UnicodeError, ValueError) as error:
        raise CorpusValidationError("Arquivo JSON local ausente ou inválido") from error
    _require(isinstance(value, dict), "Arquivo JSON deve conter objeto")
    return value, hashlib.sha256(raw).hexdigest()


class LocalDemoCorpus:
    """Implementa o contrato de search_videos sem importar clientes externos."""

    def __init__(self, root: str | Path):
        self.root = Path(root).resolve()
        self.source_context: dict[str, Any] | None = None

    def _manifests(self):
        for path in sorted(self.root.glob("*/manifest.json")):
            _require(path.resolve().is_relative_to(self.root), "Manifesto fora da raiz local")
            manifest, digest = _read_json(path)
            _object(manifest, {"schema_version", "corpus_id", "version", "query",
                    "collected_at", "collection_method", "videos"}, set(), "manifesto")
            _require(type(manifest["schema_version"]) is int and manifest["schema_version"] == 1,
                     "Versão de schema não suportada")
            for field in ("corpus_id", "version", "query", "collection_method"):
                _text(manifest[field], field)
            _date(manifest["collected_at"], "collected_at")
            _require(isinstance(manifest["videos"], list) and bool(manifest["videos"]),
                     "Corpus deve conter candidatos cadastrados")
            yield path, manifest, digest

    def list_corpora(self) -> list[dict[str, Any]]:
        result = []
        queries = set()
        identities = set()
        for _, manifest, digest in self._manifests():
            query = normalize_query(manifest["query"])
            identity = (manifest["corpus_id"], manifest["version"])
            _require(query not in queries and identity not in identities,
                     "Consulta ou identidade do corpus ambígua")
            queries.add(query)
            identities.add(identity)
            result.append({**self._context(manifest, digest), "video_count": len(manifest["videos"])})
        return result

    @staticmethod
    def _context(manifest: dict, digest: str) -> dict:
        return {field: manifest[field] for field in (
            "corpus_id", "version", "query", "collected_at", "collection_method"
        )} | {"manifest_sha256": digest}

    def load_corpus(self, query: str) -> list[dict[str, Any]]:
        self.source_context = None
        matches = [(p, m, h) for p, m, h in self._manifests()
                   if normalize_query(m["query"]) == normalize_query(query)]
        if not matches:
            raise CorpusNotFoundError("Consulta não cadastrada no corpus local")
        _require(len(matches) == 1, "Mais de um corpus corresponde à consulta")
        path, manifest, digest = matches[0]
        videos = [self._candidate(entry, path.parent) for entry in manifest["videos"]]
        _require(len({v["id"] for v in videos}) == len(videos), "IDs de vídeo duplicados")
        _require(len({v["original_position"] for v in videos}) == len(videos),
                 "Posições originais duplicadas")
        videos.sort(key=lambda v: v["original_position"])
        self.source_context = {"mode": "local", "candidate_source": "local",
                               "corpus": self._context(manifest, digest)}
        return videos

    def _candidate(self, entry: Any, folder: Path) -> dict:
        _object(entry, {"id", "url", "title", "channel_title", "original_position",
                       "metadata_collected_at", "metadata", "transcript"}, set(), "vídeo")
        video_id = _text(entry["id"], "id")
        _require(bool(VIDEO_ID.fullmatch(video_id)), "ID do YouTube inválido")
        _require(entry["url"] == f"https://www.youtube.com/watch?v={video_id}",
                 "URL não corresponde ao ID do vídeo")
        for field in ("title", "channel_title"):
            _text(entry[field], field)
        position = entry["original_position"]
        _require(type(position) is int and position > 0, "Posição original inválida")
        _date(entry["metadata_collected_at"], "metadata_collected_at")
        metadata = _object(entry["metadata"], set(), _METADATA, "metadata")
        for key, value in metadata.items():
            if key in {"duration_seconds", "view_count", "like_count", "comment_count"}:
                _number(value, key)
            elif key == "tags":
                _require(isinstance(value, list) and all(isinstance(x, str) for x in value), "Tags inválidas")
            else:
                _require(isinstance(value, str), f"{key}: texto esperado")
        transcript = self._transcript(entry["transcript"], video_id, folder)
        return {**metadata, **{k: entry[k] for k in (
            "id", "url", "title", "channel_title", "original_position", "metadata_collected_at")},
            # Impede carregamento automático de miniaturas remotas no modo local.
            "thumbnail": "", "candidate_source": "local",
            "metadata_provenance": {"collected_at": entry["metadata_collected_at"], "snapshot": metadata},
            **transcript}

    def _transcript(self, transcript: Any, video_id: str, folder: Path) -> dict:
        _object(transcript, {"status", "provenance"}, {"file"}, "transcript")
        status = transcript["status"]
        _require(isinstance(status, str) and status in {"ok", "unavailable", "no_transcript", "unsupported_language", "request_error"},
                 "Status de transcrição inválido")
        provenance = _object(transcript["provenance"], {
            "source", "obtained_at", "method", "language", "authorized",
            "timestamps_reliable", "is_complete",
        }, {"limitation", "is_generated"}, "proveniência")
        for field in ("source", "method", "language"):
            _text(provenance[field], field)
        _date(provenance["obtained_at"], "obtained_at")
        _require(provenance["authorized"] is True, "Uso da transcrição deve ser autorizado")
        for field in ("timestamps_reliable", "is_complete", "is_generated"):
            if field in provenance:
                _require(type(provenance[field]) is bool, f"{field}: booleano esperado")
        if status != "ok" or not provenance["timestamps_reliable"] or not provenance["is_complete"]:
            _text(provenance.get("limitation"), "limitation")
        fragments = []
        text = ""
        digest = None
        if status == "ok":
            filename = _text(transcript.get("file"), "file")
            relative = Path(filename)
            target = (folder / relative).resolve()
            _require(not relative.is_absolute() and not relative.drive
                     and ".." not in relative.parts and target.is_relative_to(folder.resolve()),
                     "Arquivo de transcrição deve permanecer no conjunto")
            payload, digest = _read_json(target)
            _require(payload.get("video_id") == video_id, "Transcrição associada a outro vídeo")
            if provenance["timestamps_reliable"]:
                _object(payload, {"video_id", "segments"}, set(), "transcrição com tempos")
                segments = payload["segments"]
                _require(isinstance(segments, list) and bool(segments), "Segmentos ausentes")
                for fragment in segments:
                    _object(fragment, {"text", "start", "duration"}, set(), "segmento")
                    _text(fragment["text"], "segment.text")
                    _number(fragment["start"], "segment.start")
                    _number(fragment["duration"], "segment.duration")
                fragments = segments
                text = " ".join(f["text"] for f in fragments)
            else:
                _object(payload, {"video_id", "text"}, set(), "transcrição sem tempos")
                text = _text(payload["text"], "text")
                status = "timestamps_unavailable"
        else:
            _require(transcript.get("file") is None, "Transcrição indisponível não deve referenciar arquivo")
        return {"transcript_status": status, "transcript_language": provenance["language"],
                "transcript_is_generated": provenance.get("is_generated"),
                "transcript_fragments": fragments, "transcription": text,
                "transcript_error": provenance.get("limitation"),
                "transcript_provenance": {**provenance, "file": transcript.get("file"), "sha256": digest}}

    async def search_videos(self, query: str, video_duration=None) -> list[dict[str, Any]]:
        # O conjunto é fixo; video_duration não altera silenciosamente seus candidatos.
        return await asyncio.to_thread(self.load_corpus, query)
