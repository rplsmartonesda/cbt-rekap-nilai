"""Shared normalization helpers and default subject alias dictionary."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

VALID_GRADES = ("X", "XI", "XII")

# Order MUST check XII before XI before X
_TITLE_PREFIX_RE = re.compile(r"^\s*daftar\s+nilai\s+ujian\s+", re.IGNORECASE)
_TITLE_GRADE_SUFFIX_RE = re.compile(r"\s+(XII|XI|X)\s*$", re.IGNORECASE)
_CLASS_GRADE_PREFIX_RE = re.compile(r"^\s*(XII|XI|X)\b", re.IGNORECASE)
_TRAILING_ZERO_FLOAT_RE = re.compile(r"^(\d+)\.0+$")
_STANDALONE_TU_RE = re.compile(r"(?:^|\s)TU(?:\s|$)", re.IGNORECASE)

# Kamus alias umum untuk auto-mapping judul mapel .xls CBT <-> header Master .xlsx
DEFAULT_SUBJECT_ALIASES: dict[str, str] = {
    "B. INDONESIA": "INDONESIA",
    "B INDONESIA": "INDONESIA",
    "B.INDONESIA": "INDONESIA",
    "BAHASA INDONESIA": "INDONESIA",
    "BHS. INDONESIA": "INDONESIA",
    "BHS INDONESIA": "INDONESIA",
    "B. INGGRIS": "INGGRIS",
    "B INGGRIS": "INGGRIS",
    "B.INGGRIS": "INGGRIS",
    "BAHASA INGGRIS": "INGGRIS",
    "BHS. INGGRIS": "INGGRIS",
    "BHS INGGRIS": "INGGRIS",
    "B. DAERAH": "BADER",
    "B DAERAH": "BADER",
    "B.DAERAH": "BADER",
    "BAHASA DAERAH": "BADER",
    "B. JAWA": "BADER",
    "BAHASA JAWA": "BADER",
    "B. MANDARIN": "MANDARIN",
    "BAHASA MANDARIN": "MANDARIN",
    "PENDIDIKAN PANCASILA": "PPKN",
    "PEND. PANCASILA": "PPKN",
    "PKN": "PPKN",
    "MTK": "MATEMATIKA",
    "SENBUD": "SENI BUDAYA",
    "BIMBINGAN KONSELING": "BK",
    "PAI": "PAI",
    "PABP": "PAI",
    "PENDIDIKAN AGAMA ISLAM": "PAI",
    "PENJASORKES": "PJOK",
}


def normalize_whitespace(text: str) -> str:
    """Trim leading/trailing whitespace and collapse internal whitespace runs."""
    return " ".join(text.strip().split())


def normalize_name(name: str) -> str:
    """Normalize student full name for reliable fallback matching."""
    return normalize_whitespace(name).upper()


def normalize_subject_key(raw: str) -> str:
    """Normalize a subject display label into a canonical lookup key."""
    cleaned = normalize_whitespace(raw).upper()
    return cleaned


def decimal_to_clean_str(value: Decimal) -> str:
    """Serialize Decimal cleanly without scientific notation or redundant '.0'."""
    if value == 0:
        return "0"
    normalized = value.normalize()
    return format(normalized, "f")


def parse_decimal_value(raw: Any) -> Decimal | None:
    """Parse an Excel numeric or string cell into an exact Decimal, or None if blank.

    Raises ValueError if the non-empty cell cannot be parsed as a finite number.
    """
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValueError(f"Boolean value tidak valid sebagai nilai: {raw!r}")
    if isinstance(raw, Decimal):
        if not raw.is_finite():
            raise ValueError(f"Nilai non-finite: {raw!r}")
        return raw
    if isinstance(raw, int):
        return Decimal(raw)
    if isinstance(raw, float):
        # str(float) in Python 3 uses shortest exact round-trip representation
        d = Decimal(str(raw))
        if not d.is_finite():
            raise ValueError(f"Nilai non-finite: {raw!r}")
        return d

    text = str(raw).strip()
    if not text:
        return None
    # Support Indonesian decimal comma e.g. "72,5"
    normalized = text.replace(",", ".")
    try:
        d = Decimal(normalized)
    except InvalidOperation as exc:
        raise ValueError(f"Bukan angka valid: {raw!r}") from exc
    if not d.is_finite():
        raise ValueError(f"Nilai non-finite: {raw!r}")
    return d


def normalize_participant_code(raw: Any) -> str:
    """Normalize participant code to a clean string (e.g. 20261424.0 -> '20261424')."""
    if raw is None:
        return ""
    if isinstance(raw, bool):
        return str(raw)
    if isinstance(raw, int):
        return str(raw)
    if isinstance(raw, float):
        if raw.is_integer():
            return str(int(raw))
        return decimal_to_clean_str(Decimal(str(raw)))
    if isinstance(raw, Decimal):
        if raw == raw.to_integral_value():
            return str(int(raw))
        return decimal_to_clean_str(raw)

    text = normalize_whitespace(str(raw))
    if not text:
        return ""
    m = _TRAILING_ZERO_FLOAT_RE.match(text)
    if m:
        return m.group(1)
    return text


def is_anomalous_participant_code(code: str) -> bool:
    """Return True if a non-empty participant code contains non-digit characters."""
    if not code:
        return False
    return not code.isdigit()


def is_anomalous_class_name(class_name: str) -> bool:
    """Return True if class name appears corrupted by stray 'TU' replacement."""
    if not class_name:
        return False
    return bool(_STANDALONE_TU_RE.search(class_name))


def parse_class_label(raw: Any) -> tuple[str, str, str | None]:
    """Parse raw class label like 'XI RPL  / Sesi - 2'.

    Returns:
        (class_label_raw_clean, class_name, exam_shift)
    """
    if raw is None:
        return "", "", None
    cleaned = normalize_whitespace(str(raw))
    if not cleaned:
        return "", "", None

    if "/" in cleaned:
        left, right = cleaned.split("/", 1)
        class_name = normalize_whitespace(left)
        exam_shift = normalize_whitespace(right) or None
        label_clean = f"{class_name} / {exam_shift}" if exam_shift else class_name
        return label_clean, class_name, exam_shift

    return cleaned, cleaned, None


def extract_grade_from_class(class_name: str) -> str | None:
    """Extract grade level ('XII', 'XI', or 'X') from the start of a class name."""
    if not class_name:
        return None
    m = _CLASS_GRADE_PREFIX_RE.match(class_name)
    if not m:
        return None
    return m.group(1).upper()


def extract_grade_and_subject_from_title(title: str) -> tuple[str | None, str]:
    """Extract (grade_level, subject_display) from a CBT .xls title row.

    Example:
        'Daftar Nilai Ujian B. Indonesia XII' -> ('XII', 'B. Indonesia')
        'Daftar Nilai Ujian PKK XI'           -> ('XI', 'PKK')
        'Daftar Nilai Ujian B. Indonesia X'   -> ('X', 'B. Indonesia')
    """
    cleaned = normalize_whitespace(title)
    without_prefix = _TITLE_PREFIX_RE.sub("", cleaned).strip()
    if not without_prefix:
        return None, ""

    m = _TITLE_GRADE_SUFFIX_RE.search(without_prefix)
    if not m:
        return None, without_prefix

    grade = m.group(1).upper()
    subject = without_prefix[: m.start()].strip()
    return grade, subject


def resolve_subject_canonical_key(
    raw_subject: str,
    existing_keys: set[str] | None = None,
    custom_aliases: dict[str, str] | None = None,
) -> tuple[str, str]:
    """Resolve a raw subject name to a canonical key using custom & default aliases.

    Returns:
        (canonical_key, match_source) where match_source is one of:
        'custom_alias', 'exact', 'default_alias', or 'new'.
    """
    norm = normalize_subject_key(raw_subject)
    if not norm:
        return "", "new"

    if custom_aliases and norm in custom_aliases:
        return custom_aliases[norm], "custom_alias"

    if existing_keys and norm in existing_keys:
        return norm, "exact"

    alias_target = DEFAULT_SUBJECT_ALIASES.get(norm)
    if alias_target:
        if existing_keys is None or alias_target in existing_keys:
            return alias_target, "default_alias"

    return norm, "new"
