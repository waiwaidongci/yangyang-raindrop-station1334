from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.domain.audit import RULE


class RoundInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample_size: int = Field(ge=1, le=5000)
    miss_rate_limit: float = Field(RULE["threshold"], ge=0, le=1)
    seed: int | None = Field(None, ge=0, lt=2**63)


class RoundItem(BaseModel):
    id: UUID
    run_id: UUID
    dataset_id: UUID
    parameters: dict[str, Any]
    parameter_key: str
    seed: int
    sample_size: int
    miss_rate_limit: float
    state: str
    created_at: datetime
    closed_at: datetime | None


class BlindFrame(BaseModel):
    """Exactly what a blind auditor may see: the measurements, nothing else."""

    item_id: UUID
    frame_id: str
    diameter_mm: float
    fall_mps: float
    small_fraction: float
    drop_count: float
    dispatched_at: datetime | None
    submitted_at: datetime | None
    answered: bool


class AnswerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str = Field(pattern=r"^(abnormal|normal)$")


class BlindFramePage(BaseModel):
    round_id: UUID
    total: int
    offset: int
    items: list[BlindFrame]


class AuditResult(BaseModel):
    round_id: UUID
    state: str
    miss_rate_limit: float
    miss_rate_lower: float | None
    miss_rate_upper: float | None
    computable: bool
    decision: str
    counts: dict[str, int]
    action: str
