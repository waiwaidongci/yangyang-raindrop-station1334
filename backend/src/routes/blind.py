from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from src.enums import Role
from src.principal import current_user, require
from src.schemas.blind import AnswerInput, BlindFramePage, RoundInput, RoundItem
from src.services import blind


router = APIRouter(tags=["Blind audit"])


@router.post("/runs/{run_id}/audit", response_model=RoundItem, status_code=201)
def open_round(run_id: UUID, data: RoundInput, user=Depends(require(Role.REVIEWER))):
    return blind.open_round(run_id, data, user["id"])


@router.get("/audit/rounds", response_model=list[RoundItem])
def list_rounds(
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(require(Role.REVIEWER)),
):
    return blind.rounds(limit, offset)


@router.get("/audit/rounds/{round_id}")
def detail(round_id: UUID, _user=Depends(require(Role.REVIEWER))):
    return blind.round_detail(round_id)


@router.post("/audit/rounds/{round_id}/dispatch")
def dispatch(round_id: UUID, user=Depends(require(Role.REVIEWER))):
    return blind.dispatch(round_id, user["id"])


@router.post("/audit/rounds/{round_id}/close")
def close(round_id: UUID, user=Depends(require(Role.REVIEWER))):
    return blind.close(round_id, user["id"])


# The blind sheet carries measurements only: no score, no stratum, no original
# verdict, so whoever fills it in cannot see how the frame was judged.
@router.get("/audit/rounds/{round_id}/sheets", response_model=BlindFramePage)
def sheet(
    round_id: UUID,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return blind.sheet(round_id, limit, offset)


@router.post("/audit/rounds/{round_id}/sheets/{item_id}")
def answer(
    round_id: UUID,
    item_id: UUID,
    data: AnswerInput,
    user=Depends(require(Role.AUDITOR)),
):
    return blind.answer(round_id, item_id, data, user["id"])


@router.post("/audit/rounds/{round_id}/sheets/{item_id}/void")
def void(
    round_id: UUID,
    item_id: UUID,
    user=Depends(require(Role.AUDITOR)),
):
    return blind.void(round_id, item_id, user["id"])
