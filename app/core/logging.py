"""Configuração central de logging com redação defensiva de credenciais."""

from __future__ import annotations

import logging
import os
from pathlib import Path
import re
import sys
from typing import Union


REDACTED = "[REDACTED]"
EXTERNAL_LOGGERS = (
    "googleapiclient",
    "googleapiclient.discovery",
    "google_auth_httplib2",
    "httplib2",
    "httpcore",
    "httpx",
    "requests",
    "urllib3",
)

_URL_USERINFO_PATTERN = re.compile(
    r"(?i)(https?://)([^/\s:@]+):([^@/\s]+)@"
)
_QUOTED_SENSITIVE_HEADER_PATTERN = re.compile(
    r"(?i)(\b(?:authorization|proxy-authorization|x-api-key|api-key|cookie|"
    r"set-cookie)[\"']?\s*[:=]\s*)([\"'])(.*?)\2"
)
_SENSITIVE_PATTERNS = (
    re.compile(
        r"(?i)([?&](?:key|api[_-]?key|developer[_-]?key|access[_-]?token|"
        r"auth[_-]?token|refresh[_-]?token|id[_-]?token|client[_-]?secret|"
        r"token)=)([^&\s\"']*)"
    ),
    re.compile(
        r"(?i)(\b(?:authorization|proxy-authorization)\s*[:=]\s*"
        r"(?:bearer|basic)\s+)([^\s,;]+)"
    ),
    re.compile(
        r"(?i)(\b(?:x-api-key|api-key|cookie|set-cookie)\s*[:=]\s*)"
        r"([^\r\n]+)"
    ),
    re.compile(
        r"(?i)((?:\"|')?(?:api[_-]?key|developer[_-]?key|access[_-]?token|"
        r"auth[_-]?token|refresh[_-]?token|id[_-]?token|client[_-]?secret|"
        r"token)(?:\"|')?\s*[:=]\s*(?:\"|')?)"
        r"((?!\[REDACTED\])[^\"',;\s}\]]+)"
    ),
)


def redact_sensitive_data(value: object) -> str:
    """Remove credenciais comuns de qualquer texto antes de sua emissão."""

    sanitized = str(value)
    sanitized = _URL_USERINFO_PATTERN.sub(
        lambda match: match.group(1) + REDACTED + "@",
        sanitized,
    )
    sanitized = _QUOTED_SENSITIVE_HEADER_PATTERN.sub(
        lambda match: match.group(1)
        + match.group(2)
        + REDACTED
        + match.group(2),
        sanitized,
    )
    for pattern in _SENSITIVE_PATTERNS:
        sanitized = pattern.sub(lambda match: match.group(1) + REDACTED, sanitized)
    return sanitized


class SensitiveDataFilter(logging.Filter):
    """Redige a mensagem já interpolada antes que um handler a processe."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_sensitive_data(record.getMessage())
        record.args = ()
        return True


class RedactingFormatter(logging.Formatter):
    """Última barreira de redação, incluindo tracebacks formatados."""

    def format(self, record: logging.LogRecord) -> str:
        return redact_sensitive_data(super().format(record))


def _close_root_handlers(root_logger: logging.Logger) -> None:
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)
        handler.close()


def setup_logging() -> logging.Logger:
    """Configura dois handlers seguros e reduz o ruído de clientes externos."""

    logs_dir = Path("logs")
    logs_dir.mkdir(exist_ok=True)

    root_logger = logging.getLogger()
    _close_root_handlers(root_logger)
    root_logger.setLevel(logging.INFO)

    log_format = RedactingFormatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    sensitive_filter = SensitiveDataFilter()

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.addFilter(sensitive_filter)
    console_handler.setFormatter(log_format)
    root_logger.addHandler(console_handler)

    file_handler = logging.FileHandler(
        logs_dir / "app.log",
        mode="a",
        encoding="utf-8",
    )
    file_handler.setLevel(logging.INFO)
    file_handler.addFilter(sensitive_filter)
    file_handler.setFormatter(log_format)
    root_logger.addHandler(file_handler)

    for logger_name in EXTERNAL_LOGGERS:
        logging.getLogger(logger_name).setLevel(logging.WARNING)

    logger = logging.getLogger("app")
    logger.info("Logging system initialized")
    return logger


def sanitize_log_file(path: Union[str, Path]) -> int:
    """Redige um log UTF-8 no lugar, sem preservar cópia com dados originais."""

    log_path = Path(path).resolve(strict=True)
    temporary_path = log_path.with_name(f".{log_path.name}.sanitizing")
    redacted_lines = 0

    try:
        with log_path.open("r", encoding="utf-8", errors="replace") as source:
            with temporary_path.open("w", encoding="utf-8", newline="") as target:
                for line in source:
                    sanitized = redact_sensitive_data(line)
                    if sanitized != line:
                        redacted_lines += 1
                    target.write(sanitized)
                target.flush()
                os.fsync(target.fileno())
        os.replace(temporary_path, log_path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()

    return redacted_lines
