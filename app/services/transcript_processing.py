"""Reconstrução e amostragem temporal de frases de transcrições.

Os limites deste módulo são parâmetros iniciais de demonstração. A amostra
estratificada não deve ser interpretada como representação cientificamente
validada de todo o conteúdo de um vídeo.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, replace
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from app.services.educational_classifier import clean_educational_text


DEFAULT_MAX_WORDS = 40
DEFAULT_MAX_DURATION_SECONDS = 20.0
STRATIFIED_SAMPLE_LIMIT = 9
PER_THIRD_LIMIT = 3
TEMPORAL_REGIONS = ("start", "middle", "end")

_TERMINAL_PUNCTUATION = re.compile(r"[.!?…]+[\"'”’)]*(?=\s|$)")
_ISOLATED_NOISE = re.compile(
    r"^(?:\[|\()?\s*(?:música|musica|music|aplausos?|risos?|"
    r"inaudível|inaudivel|som)\s*(?:\]|\))?[.!…]*$",
    re.IGNORECASE,
)
_MUSICAL_SYMBOLS_ONLY = re.compile(r"^[\s♪♫♬♩♭♮♯]+$")


@dataclass(frozen=True)
class TranscriptSentence:
    """Frase reconstruída com sua posição real na transcrição."""

    index: int
    text: str
    start: float
    end: float
    source_fragment_indices: Tuple[int, ...]
    region: Optional[str] = None


@dataclass(frozen=True)
class TranscriptProcessingResult:
    """Resultado estruturado da reconstrução e seleção de frases."""

    status: str
    strategy: str
    available_count: int
    selected_count: int
    available_sentences: List[TranscriptSentence]
    selected_sentences: List[TranscriptSentence]
    available_region_counts: Dict[str, int]
    selected_region_counts: Dict[str, int]
    reason: Optional[str] = None
    sampling_note: str = (
        "Configuração inicial de demonstração; a amostra não é uma validação "
        "científica da representatividade integral do vídeo."
    )


@dataclass(frozen=True)
class _PreparedFragment:
    text: str
    start: float
    end: float
    source_fragment_indices: Tuple[int, ...]


def _valid_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _is_obvious_noise(text: str) -> bool:
    return bool(_ISOLATED_NOISE.fullmatch(text) or _MUSICAL_SYMBOLS_ONLY.fullmatch(text))


def _normalized_token(token: str) -> str:
    return re.sub(r"^\W+|\W+$", "", token, flags=re.UNICODE).casefold()


def _overlap_token(token: str) -> Tuple[str, str]:
    terminal = re.search(r"([.!?…]+)[\"'”’)]*$", token)
    return _normalized_token(token), terminal.group(1) if terminal else ""


def _terminal_suffix(token: str) -> str:
    terminal = re.search(r"[.!?…]+[\"'”’)]*$", token)
    return terminal.group(0) if terminal else ""


def _overlap_size(previous_text: str, current_text: str) -> int:
    previous_tokens = previous_text.split()
    current_tokens = current_text.split()
    previous_normalized = [_overlap_token(token) for token in previous_tokens]
    current_normalized = [_overlap_token(token) for token in current_tokens]
    maximum = min(len(previous_tokens), len(current_tokens))

    for size in range(maximum, 0, -1):
        pairs = zip(previous_normalized[-size:], current_normalized[:size])
        if all(
            previous_core == current_core
            and (previous_terminal == current_terminal or not previous_terminal)
            for (previous_core, previous_terminal), (current_core, current_terminal)
            in pairs
        ):
            return size
    return 0


def _should_remove_overlap(
    previous_text: str,
    current_text: str,
    *,
    intervals_overlap: bool,
    adjacent: bool,
) -> int:
    """Retorna sobreposição removível apenas quando há evidência suficiente."""

    previous_tokens = previous_text.split()
    current_tokens = current_text.split()
    overlap = _overlap_size(previous_text, current_text)
    if not overlap:
        return 0

    exact_repetition = previous_text.casefold() == current_text.casefold()
    if exact_repetition and (intervals_overlap or adjacent):
        return overlap
    if not intervals_overlap:
        return 0

    previous_terminal = _overlap_token(previous_tokens[-1])[1]
    current_terminal = _overlap_token(current_tokens[overlap - 1])[1]
    adds_terminal_punctuation = not previous_terminal and bool(current_terminal)
    if adds_terminal_punctuation and overlap == len(current_tokens):
        return overlap

    covers_half = (
        overlap / len(previous_tokens) >= 0.5
        or overlap / len(current_tokens) >= 0.5
    )
    if overlap >= 2 and covers_half:
        return overlap

    previous_is_unfinished = not re.search(
        r"[.!?…]+[\"'”’)]*$", previous_text
    )
    return overlap if overlap == 1 and previous_is_unfinished else 0


def _prepare_fragments(fragments: Any) -> List[_PreparedFragment]:
    if fragments is None or isinstance(fragments, (str, bytes, Mapping)):
        return []
    try:
        iterator: Iterable[Any] = iter(fragments)
    except TypeError:
        return []

    prepared: List[_PreparedFragment] = []
    previous_full_text: Optional[str] = None
    previous_end: Optional[float] = None

    for source_index, fragment in enumerate(iterator):
        if not isinstance(fragment, Mapping):
            continue
        start_value = fragment.get("start")
        duration_value = fragment.get("duration")
        if not _valid_number(start_value) or not _valid_number(duration_value):
            continue

        start = float(start_value)
        duration = float(duration_value)
        if start < 0 or duration < 0:
            continue

        full_text = clean_educational_text(fragment.get("text"))
        if not full_text or _is_obvious_noise(full_text):
            continue

        end = start + duration
        if not math.isfinite(end):
            continue
        text = full_text
        if previous_full_text is not None and previous_end is not None:
            intervals_overlap = start < previous_end
            overlap = _should_remove_overlap(
                previous_full_text,
                full_text,
                intervals_overlap=intervals_overlap,
                adjacent=start <= previous_end + 0.5,
            )
            if overlap:
                previous_terminal = _terminal_suffix(previous_full_text.split()[-1])
                current_terminal = _terminal_suffix(full_text.split()[overlap - 1])
                if not previous_terminal and current_terminal and prepared:
                    punctuation_target = prepared[-1]
                    prepared[-1] = _PreparedFragment(
                        text=f"{punctuation_target.text}{current_terminal}",
                        start=punctuation_target.start,
                        end=punctuation_target.end,
                        source_fragment_indices=(
                            punctuation_target.source_fragment_indices
                        ),
                    )
                text = " ".join(full_text.split()[overlap:])

        previous_full_text = full_text
        previous_end = end
        if text:
            prepared.append(
                _PreparedFragment(
                    text=text,
                    start=start,
                    end=end,
                    source_fragment_indices=(source_index,),
                )
            )
        elif prepared:
            absorbed = prepared[-1]
            prepared[-1] = _PreparedFragment(
                text=absorbed.text,
                start=min(absorbed.start, start),
                end=max(absorbed.end, end),
                source_fragment_indices=(
                    *absorbed.source_fragment_indices,
                    source_index,
                ),
            )

    return prepared


def _split_at_terminal_punctuation(text: str) -> List[Tuple[str, bool]]:
    """Divide sentenças explícitas e marca quais terminam com pontuação final."""

    pieces: List[Tuple[str, bool]] = []
    cursor = 0
    for match in _TERMINAL_PUNCTUATION.finditer(text):
        piece = clean_educational_text(text[cursor : match.end()])
        if piece:
            pieces.append((piece, True))
        cursor = match.end()
    remainder = clean_educational_text(text[cursor:])
    if remainder:
        pieces.append((remainder, False))
    return pieces


def _uniform_positions(positions: Sequence[int], amount: int) -> List[int]:
    """Escolhe posições uniformes e determinísticas, incluindo os extremos."""

    if amount <= 0 or not positions:
        return []
    if len(positions) <= amount:
        return list(positions)
    if amount == 1:
        return [positions[len(positions) // 2]]
    return [
        positions[math.floor(step * (len(positions) - 1) / (amount - 1))]
        for step in range(amount)
    ]


def _assign_temporal_regions(
    sentences: Sequence[TranscriptSentence],
) -> List[TranscriptSentence]:
    """Identifica a região pelo ponto médio e pelo intervalo temporal real."""

    available = list(sentences)
    if not available:
        return []

    transcript_start = min(sentence.start for sentence in available)
    transcript_end = max(sentence.end for sentence in available)
    span = transcript_end - transcript_start
    annotated: List[TranscriptSentence] = []
    for sentence in available:
        midpoint = (sentence.start + sentence.end) / 2
        if span <= 0:
            region_index = 1
        else:
            relative = (midpoint - transcript_start) / span
            region_index = min(2, max(0, int(relative * 3)))
        annotated.append(
            replace(sentence, region=TEMPORAL_REGIONS[region_index])
        )
    return annotated


def _region_counts(sentences: Sequence[TranscriptSentence]) -> Dict[str, int]:
    return {
        region: sum(sentence.region == region for sentence in sentences)
        for region in TEMPORAL_REGIONS
    }


def reconstruct_sentences(
    fragments: Any,
    *,
    max_words: int = DEFAULT_MAX_WORDS,
    max_duration_seconds: float = DEFAULT_MAX_DURATION_SECONDS,
) -> List[TranscriptSentence]:
    """Reconstrói frases na ordem recebida, preservando os tempos de origem.

    O limite de duração encerra a agregação somente nas fronteiras entre
    fragmentos. Um fragmento atômico mais longo conserva seu intervalo real,
    pois não há timestamps por palavra que permitam subdividi-lo com precisão.
    """

    if max_words <= 0:
        raise ValueError("max_words deve ser positivo")
    if max_duration_seconds <= 0 or not math.isfinite(max_duration_seconds):
        raise ValueError("max_duration_seconds deve ser positivo e finito")

    prepared = _prepare_fragments(fragments)
    sentences: List[TranscriptSentence] = []
    buffer_words: List[str] = []
    buffer_start: Optional[float] = None
    buffer_end: Optional[float] = None
    buffer_sources: List[int] = []

    def flush() -> None:
        nonlocal buffer_words, buffer_start, buffer_end, buffer_sources
        text = clean_educational_text(" ".join(buffer_words))
        if text and not _is_obvious_noise(text):
            sentences.append(
                TranscriptSentence(
                    index=len(sentences),
                    text=text,
                    start=float(buffer_start),
                    end=float(buffer_end),
                    source_fragment_indices=tuple(dict.fromkeys(buffer_sources)),
                )
            )
        buffer_words = []
        buffer_start = None
        buffer_end = None
        buffer_sources = []

    for fragment in prepared:
        for piece, has_terminal in _split_at_terminal_punctuation(fragment.text):
            words = piece.split()
            while words:
                if buffer_words and (
                    len(buffer_words) + len(words) > max_words
                    or fragment.end - float(buffer_start) > max_duration_seconds
                ):
                    flush()

                capacity = max_words - len(buffer_words)
                portion = words[:capacity]
                words = words[capacity:]

                if buffer_start is None:
                    buffer_start = fragment.start
                buffer_end = max(buffer_end or fragment.end, fragment.end)
                buffer_sources.extend(fragment.source_fragment_indices)
                buffer_words.extend(portion)

                if words or has_terminal or len(buffer_words) >= max_words:
                    flush()

    flush()
    return sentences


def select_sentences(
    sentences: Sequence[TranscriptSentence],
    *,
    strategy: str = "stratified",
) -> List[TranscriptSentence]:
    """Seleciona todas as frases ou até nove por terços do tempo real.

    Quando há mais de nove frases, cada terço fornece no máximo três. Vagas de
    regiões vazias não são preenchidas por outras regiões. Com nove frases ou
    menos, todas são analisadas, ainda que estejam concentradas em um terço.
    A saída conserva a ordem original e nunca duplica uma posição.
    """

    if strategy not in {"all", "stratified"}:
        raise ValueError("strategy deve ser 'all' ou 'stratified'")

    available = _assign_temporal_regions(sentences)
    if strategy == "all" or len(available) <= STRATIFIED_SAMPLE_LIMIT:
        return available

    thirds: List[List[int]] = [[], [], []]

    for position, sentence in enumerate(available):
        thirds[TEMPORAL_REGIONS.index(sentence.region)].append(position)

    selected_positions = {
        position
        for bucket in thirds
        for position in _uniform_positions(bucket, PER_THIRD_LIMIT)
    }

    return [
        sentence
        for position, sentence in enumerate(available)
        if position in selected_positions
    ]


def process_transcript(
    fragments: Any,
    *,
    strategy: str = "stratified",
    max_words: int = DEFAULT_MAX_WORDS,
    max_duration_seconds: float = DEFAULT_MAX_DURATION_SECONDS,
) -> TranscriptProcessingResult:
    """Reconstrói e seleciona frases, retornando contagens e timestamps."""

    available = _assign_temporal_regions(
        reconstruct_sentences(
            fragments,
            max_words=max_words,
            max_duration_seconds=max_duration_seconds,
        )
    )
    selected = select_sentences(available, strategy=strategy)
    if not available:
        return TranscriptProcessingResult(
            status="unavailable",
            reason="no_valid_sentences",
            strategy=strategy,
            available_count=0,
            selected_count=0,
            available_sentences=[],
            selected_sentences=[],
            available_region_counts=_region_counts([]),
            selected_region_counts=_region_counts([]),
        )

    return TranscriptProcessingResult(
        status="ok",
        reason=None,
        strategy=strategy,
        available_count=len(available),
        selected_count=len(selected),
        available_sentences=available,
        selected_sentences=selected,
        available_region_counts=_region_counts(available),
        selected_region_counts=_region_counts(selected),
    )
