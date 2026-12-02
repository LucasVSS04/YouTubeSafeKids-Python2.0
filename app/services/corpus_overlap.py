"""Auditoria offline de IDs; não usa rótulos nem modifica o dataset original."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from app.services.local_demo_corpus import LocalDemoCorpus, VIDEO_ID


def youtube_id_from_url(value: str) -> str | None:
    try:
        parsed = urlparse(value.strip())
        if parsed.scheme not in {"http", "https"}:
            return None
        host = parsed.hostname
        if host == "youtu.be":
            candidate = parsed.path.lstrip("/").split("/")[0]
        elif host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
            parts = parsed.path.strip("/").split("/")
            if parts == ["watch"]:
                candidate = parse_qs(parsed.query).get("v", [""])[0]
            elif len(parts) == 2 and parts[0] in {"shorts", "embed", "live"}:
                candidate = parts[1]
            else:
                return None
        else:
            return None
        return candidate if VIDEO_ID.fullmatch(candidate) else None
    except (ValueError, AttributeError):
        return None


def compare_original_dataset(video_ids, csv_path: str | Path) -> dict:
    path = Path(csv_path)
    present = set()
    rows = 0
    unverifiable = 0
    complete = False
    source = {"filename": path.name, "sha256": None}
    reason = None
    try:
        raw = path.read_bytes()
        source["sha256"] = hashlib.sha256(raw).hexdigest()
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
        header = next(reader, [])
        identifier_columns = [(index, name) for index, name in enumerate(header)
                              if name in {"video_id", "Link"}]
        duplicate_headers = len(set(header)) != len(header)
        for row in reader:
            if not row:
                continue
            rows += 1
            identifiers = set()
            invalid_identifier = False
            for index, name in identifier_columns:
                value = row[index].strip() if index < len(row) else ""
                candidate = (value if VIDEO_ID.fullmatch(value) else None) if name == "video_id" else youtube_id_from_url(value)
                if candidate is not None:
                    identifiers.add(candidate)
                elif value:
                    invalid_identifier = True
            if (len(identifiers) != 1 or len(row) != len(header)
                    or invalid_identifier):
                unverifiable += 1
            present.update(identifiers)
        complete = rows > 0 and unverifiable == 0 and not duplicate_headers
        source["duplicate_headers"] = duplicate_headers
        if not complete:
            reason = "empty_or_incomplete_video_identifiers"
    except (OSError, UnicodeError, csv.Error):
        reason = "source_unreadable"
    source.update(rows=rows, unverifiable_rows=unverifiable,
                  unique_video_ids=len(present), complete=complete, reason=reason)
    return {"checked_at_utc": datetime.now(timezone.utc).isoformat(), "source": source,
            "videos": {video_id: "present_in_original" if video_id in present
                       else "absent_from_original" if complete else "not_verifiable"
                       for video_id in video_ids}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus-dir", default="data/demo_corpus")
    parser.add_argument("--query", required=True)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--output", help="Relatório privado opcional; não deve apontar para o dataset")
    args = parser.parse_args()
    corpus = LocalDemoCorpus(args.corpus_dir)
    videos = corpus.load_corpus(args.query)
    report = compare_original_dataset([video["id"] for video in videos], args.dataset)
    report["corpus"] = corpus.source_context["corpus"]
    serialized = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        output = Path(args.output).resolve()
        root = Path(args.corpus_dir).resolve()
        if (not output.is_relative_to(root) or output.name == "manifest.json"
                or output == Path(args.dataset).resolve()
                or output.exists()):
            parser.error("Saída deve ser um novo relatório dentro da raiz do corpus")
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8") as handle:
            handle.write(serialized)
    print(serialized, end="")


if __name__ == "__main__":
    main()
