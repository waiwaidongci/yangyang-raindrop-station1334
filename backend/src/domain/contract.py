"""Input contract for 雨滴谱观测帧剔除."""
from pydantic import BaseModel, ConfigDict, Field


SLUG = 'yangyang-raindrop-station'
TITLE = '雨滴谱观测帧剔除'
METHOD = '局部离群因子 LOF'
TEAM = '引潮河谷水文观测站'
WORKFLOW = '小雨与阵雨的整体密度不同，用局部邻域识别粒径和速度形态失配的观测帧。'
DOWNSTREAM = '向观测订正队交接疑点帧、邻域偏离和候选比例。'
RESOURCE = 'rain-frames'
SAMPLE_FILE = 'disdrometer-R11-event.csv'
MIN_ROWS = 40


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False, strict=True)
    id: str = Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9._-]+$")
    diameter_mm: float = Field(ge=0, le=8)
    fall_mps: float = Field(ge=0, le=15)
    small_fraction: float = Field(ge=0, le=1)
    drop_count: float = Field(ge=1, le=4000)


class Parameters(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    neighbors: int = Field(15, ge=5, le=32)


def normalize(rows):
    identifiers = {row["id"] for row in rows}
    if len(identifiers) != len(rows):
        raise ValueError("Observation IDs must be unique within a batch.")
    return rows
