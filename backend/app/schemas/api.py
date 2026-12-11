"""Pydantic request and response models for all API endpoints."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

GradeLevel = Literal["X", "XI", "XII"]
ConversionScopeInput = Literal["GLOBAL", "GRADE", "SUBJECT"]
ConversionModeInput = Literal["REAL", "CLAMP", "LINEAR"]
RecapViewMode = Literal["CONVERTED", "REAL"]
ExportModeInput = Literal["CONVERTED", "REAL", "BOTH", "TU_ONLY"]


# ---------------------------------------------------------------------------
# System
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    status: str = "ok"
    app_version: str


class SystemInfoResponse(BaseModel):
    app_name: str
    app_version: str
    data_dir: str
    db_path: str
    update_manifest_url: str
    active_session_id: int | None


# ---------------------------------------------------------------------------
# Sessions & Subjects
# ---------------------------------------------------------------------------
class SessionCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    academic_year: str | None = Field(default=None, max_length=30)
    semester: str | None = Field(default=None, max_length=30)
    set_active: bool = True


class SessionUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    academic_year: str | None = Field(default=None, max_length=30)
    semester: str | None = Field(default=None, max_length=30)


class SessionOut(BaseModel):
    id: int
    name: str
    academic_year: str | None
    semester: str | None
    is_active: bool
    is_locked: bool = False
    locked_at: str | None = None
    created_at: str
    updated_at: str
    student_count: int = 0
    subject_count: int = 0


class GradeOverviewOut(BaseModel):
    grade_level: GradeLevel
    student_count: int
    subject_count: int
    scored_count: int
    tu_count: int
    total_entries: int
    completion_pct: float


class SessionOverviewOut(BaseModel):
    session: SessionOut
    grades: list[GradeOverviewOut]
    conversion_rules_count: int
    batches_count: int
    snapshots_count: int


class SubjectOut(BaseModel):
    id: int
    session_id: int
    grade_level: GradeLevel
    canonical_key: str
    display_name: str
    sort_order: int
    scored_count: int = 0
    tu_count: int = 0


class SubjectRenameRequest(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=100)


class SubjectCreateRequest(BaseModel):
    grade_level: GradeLevel
    display_name: str = Field(..., min_length=1, max_length=100)


class SubjectReorderRequest(BaseModel):
    grade_level: GradeLevel
    subject_ids: list[int] = Field(..., min_length=1)


class SubjectAliasOut(BaseModel):
    id: int
    session_id: int
    grade_level: GradeLevel
    raw_name_norm: str
    subject_id: int
    subject_display_name: str


# ---------------------------------------------------------------------------
# Imports (CBT .xls & Master .xlsx)
# ---------------------------------------------------------------------------
class FileOverrideInput(BaseModel):
    input_index: int = Field(..., ge=0)
    grade_level: GradeLevel | None = None
    target_subject_id: int | None = None
    new_subject_name: str | None = None


class CbtCommitRequest(BaseModel):
    preview_token: str = Field(..., min_length=1)
    overrides: list[FileOverrideInput] = Field(default_factory=list)
    add_new_students: bool = True
    auto_heal_codes: bool = True
    overwrite_manual: bool = False


class MasterCommitRequest(BaseModel):
    preview_token: str = Field(..., min_length=1)
    include_scores: bool = False


# ---------------------------------------------------------------------------
# Recap & Manual Edit
# ---------------------------------------------------------------------------
class ManualScoreRequest(BaseModel):
    student_id: int
    subject_id: int
    action: Literal["SET_SCORE", "SET_TU", "CLEAR"]
    score_real: str | None = None


class ManualScoreResponse(BaseModel):
    student_id: int
    subject_id: int
    action: str
    status: str | None
    score_real: str | None
    source_type: str | None


class RecapCellTarget(BaseModel):
    student_id: int
    subject_id: int


class RecapStyleRequest(BaseModel):
    grade_level: GradeLevel
    scope: Literal["CELL", "ROW", "COLUMN"]
    student_ids: list[int] = Field(default_factory=list, max_length=2000)
    subject_ids: list[int] = Field(default_factory=list, max_length=200)
    cells: list[RecapCellTarget] = Field(default_factory=list, max_length=5000)
    background_color: str | None = None
    text_color: str | None = None
    bold: bool | None = None
    clear: bool = False


class RecapMoveRowsRequest(BaseModel):
    grade_level: GradeLevel
    student_ids: list[int] = Field(..., min_length=1, max_length=2000)
    direction: Literal["UP", "DOWN"]


# ---------------------------------------------------------------------------
# Conversions
# ---------------------------------------------------------------------------
class ConversionRuleUpsertRequest(BaseModel):
    scope: ConversionScopeInput
    grade_level: GradeLevel | None = None
    subject_id: int | None = None
    mode: ConversionModeInput
    min_target: str | None = None
    max_target: str | None = None
    min_real_override: str | None = None
    max_real_override: str | None = None
    decimal_places: int = Field(default=0, ge=0, le=2)
    zero_as_tu: bool = False


class GradeConversionTargetInput(BaseModel):
    grade_level: GradeLevel
    min_target: str | None = None
    max_target: str | None = None
    zero_as_tu: bool | None = None


class BulkGradeConversionRequest(BaseModel):
    mode: ConversionModeInput
    targets: list[GradeConversionTargetInput]
    min_real_override: str | None = None
    max_real_override: str | None = None
    decimal_places: int = Field(default=0, ge=0, le=2)
    zero_as_tu: bool = False


class ConversionPreviewRequest(BaseModel):
    subject_id: int
    mode: ConversionModeInput | None = None
    min_target: str | None = None
    max_target: str | None = None
    min_real_override: str | None = None
    max_real_override: str | None = None
    decimal_places: int = Field(default=0, ge=0, le=2)
    zero_as_tu: bool = False
    sample_limit: int = Field(default=12, ge=1, le=50)


class ConversionRuleOut(BaseModel):
    id: int | None
    session_id: int
    scope: str
    grade_level: str | None
    subject_id: int | None
    mode: str
    min_target: str | None
    max_target: str | None
    min_real_override: str | None
    max_real_override: str | None
    decimal_places: int
    zero_as_tu: bool
    updated_at: str | None


# ---------------------------------------------------------------------------
# Exports
# ---------------------------------------------------------------------------
class ExportRequest(BaseModel):
    export_mode: ExportModeInput = "CONVERTED"
    grades: list[GradeLevel] = Field(default_factory=lambda: ["X", "XI", "XII"])
    highlight_tu: bool = True
    highlight_empty_cells: bool | None = None
    empty_cell_color: str | None = None
    save_to_path: str | None = None


class DisplayPreferencesOut(BaseModel):
    highlight_empty_cells: bool = False
    empty_cell_color: str = "#F1F5F9"


class DisplayPreferencesUpdate(BaseModel):
    highlight_empty_cells: bool | None = None
    empty_cell_color: str | None = None


class ExportSavedResponse(BaseModel):
    saved_path: str
    filename: str
    bytes_written: int
    sheet_names: list[str]


class ExportLogOut(BaseModel):
    id: int
    session_id: int
    export_mode: ExportModeInput
    filename: str
    saved_path: str | None = None
    file_exists: bool | None = None
    sheet_names: list[str]
    bytes_size: int
    created_at: str


class ExportHistoryResponse(BaseModel):
    exports: list[ExportLogOut]
    latest_data_change_at: str | None = None
    has_newer_changes: bool = False


# ---------------------------------------------------------------------------
# Snapshots & Audit Batches
# ---------------------------------------------------------------------------
class RestoreSnapshotRequest(BaseModel):
    create_safety_snapshot: bool = True
    restore_conversion_rules: bool = False


class SnapshotOut(BaseModel):
    id: int
    session_id: int
    label: str
    created_at: str
    payload_bytes: int


class BatchFileOut(BaseModel):
    id: int
    filename: str
    detected_grade: str | None
    detected_subject: str | None
    mapped_subject_id: int | None
    cbt_exported_at: str | None
    summary: dict[str, Any]


class ImportBatchOut(BaseModel):
    id: int
    session_id: int
    batch_type: str
    snapshot_id: int | None
    file_count: int
    matched_count: int
    updated_followup: int
    preserved_count: int
    new_tu_count: int
    unmatched_count: int
    created_at: str
    files: list[BatchFileOut]
