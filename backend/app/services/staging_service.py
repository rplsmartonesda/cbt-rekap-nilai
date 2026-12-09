"""Temporary local staging for Preview -> Commit multi-file uploads."""

from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Literal

from app.config import get_staging_dir

StagingKind = Literal["cbt", "master"]
DEFAULT_TTL_SECONDS = 2 * 60 * 60  # 2 hours

_TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")


def cleanup_expired_staging(
    max_age_seconds: int = DEFAULT_TTL_SECONDS,
    *,
    staging_root: Path | None = None,
) -> int:
    """Delete staged upload directories older than `max_age_seconds`."""
    root = staging_root if staging_root is not None else get_staging_dir()
    if not root.exists():
        return 0

    now = time.time()
    removed = 0
    for child in root.iterdir():
        if not child.is_dir():
            continue
        manifest = child / "manifest.json"
        try:
            mtime = manifest.stat().st_mtime if manifest.exists() else child.stat().st_mtime
            if now - mtime > max_age_seconds:
                shutil.rmtree(child, ignore_errors=True)
                removed += 1
        except OSError:
            continue
    return removed


def _resolve_token_dir(preview_token: str, staging_root: Path | None = None) -> Path:
    if not _TOKEN_RE.match(preview_token):
        raise ValueError("Token preview tidak valid.")
    root = staging_root if staging_root is not None else get_staging_dir()
    return root / preview_token


def save_staged_files(
    kind: StagingKind,
    session_id: int,
    files: list[tuple[str, bytes]],
    *,
    staging_root: Path | None = None,
) -> str:
    """Persist uploaded raw files into a unique staging token directory."""
    if not files:
        raise ValueError("Tidak ada file yang diunggah.")

    cleanup_expired_staging(staging_root=staging_root)
    token = uuid.uuid4().hex
    token_dir = _resolve_token_dir(token, staging_root)
    token_dir.mkdir(parents=True, exist_ok=True)

    manifest_entries: list[dict[str, str]] = []
    for idx, (orig_name, payload) in enumerate(files):
        safe_ext = Path(orig_name).suffix.lower()
        stored_name = f"{idx:03d}{safe_ext or '.bin'}"
        (token_dir / stored_name).write_bytes(payload)
        manifest_entries.append({"filename": orig_name, "stored_name": stored_name})

    manifest = {
        "kind": kind,
        "session_id": session_id,
        "created_at": time.time(),
        "files": manifest_entries,
    }
    (token_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )
    return token


def load_staged_files(
    preview_token: str,
    *,
    expected_kind: StagingKind,
    expected_session_id: int,
    staging_root: Path | None = None,
) -> list[tuple[str, bytes]]:
    """Read staged raw files for commit or re-preview."""
    token_dir = _resolve_token_dir(preview_token, staging_root)
    manifest_path = token_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(
            "Sesi preview unggahan tidak ditemukan atau sudah kedaluwarsa. Silakan unggah ulang file."
        )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("kind") != expected_kind:
        raise ValueError("Jenis token preview tidak sesuai dengan endpoint ini.")
    if int(manifest.get("session_id", -1)) != expected_session_id:
        raise ValueError("Token preview bukan milik sesi ujian yang dipilih.")

    loaded: list[tuple[str, bytes]] = []
    for entry in manifest.get("files", []):
        file_path = token_dir / entry["stored_name"]
        if not file_path.exists():
            raise FileNotFoundError("Sebagian file staging hilang. Silakan unggah ulang.")
        loaded.append((str(entry["filename"]), file_path.read_bytes()))
    return loaded


def delete_staged_files(preview_token: str, *, staging_root: Path | None = None) -> None:
    """Delete a staged preview directory after successful commit."""
    try:
        token_dir = _resolve_token_dir(preview_token, staging_root)
    except ValueError:
        return
    if token_dir.exists():
        shutil.rmtree(token_dir, ignore_errors=True)
