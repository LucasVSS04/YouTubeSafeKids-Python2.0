"""Contrato base dos filtros, sem carregamento de modelos na inicialização."""

from abc import ABC, abstractmethod
import re
from typing import Any, Dict, List


class BaseFilter(ABC):
    """Interface comum para os filtros da aplicação."""

    def __init__(
        self,
        name: str,
        description: str,
        default_enabled: bool = True,
        weight: float = 1.0,
    ) -> None:
        self.name = name
        self.description = description
        self.enabled = default_enabled
        self.weight = weight
        self.tokenizer = None

    @abstractmethod
    def process(self, video: Dict[str, Any]) -> Any:
        """Processa um vídeo e retorna o resultado específico do filtro."""

    @abstractmethod
    def get_filter_info(self) -> Dict[str, Any]:
        """Retorna os metadados públicos do filtro."""

    def is_enabled(self) -> bool:
        return self.enabled

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled

    def get_weight(self) -> float:
        return self.weight

    def set_weight(self, weight: float) -> None:
        self.weight = weight

    def validate_video(self, video: Dict[str, Any]) -> bool:
        return all(field in video for field in ("id", "title", "duration"))

    def _get_legacy_tokenizer(self):
        """Carrega o tokenizador legado somente se um filtro antigo o solicitar."""

        if self.tokenizer is None:
            from transformers import BertTokenizer

            self.tokenizer = BertTokenizer.from_pretrained(
                "neuralmind/bert-base-portuguese-cased"
            )
        return self.tokenizer

    def _split_text(self, text: str, max_length: int = 512) -> List[str]:
        tokenizer = self._get_legacy_tokenizer()
        normalized = re.sub(r"\s+", " ", text).strip()
        tokens = tokenizer.tokenize(normalized)
        return [
            tokenizer.convert_tokens_to_string(tokens[start : start + max_length])
            for start in range(0, len(tokens), max_length)
        ]
