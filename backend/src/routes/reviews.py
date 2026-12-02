from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from src.enums import Role
from src.principal import require, require_any
from src.schemas.reviews import ReviewInput, ReviewItem
from src.services import exports, reviews, triage


router = APIRouter(prefix="/runs/{run_id}", tags=["Review and handoff"])


@router.get("/review", response_model=ReviewItem)
def read_review(run_id: UUID, _user=Depends(require_any(Role.ANALYST, Role.REVIEWER, Role.READER))):
    return reviews.read(run_id)


@router.put("/review", response_model=ReviewItem)
def submit_review(run_id: UUID, data: ReviewInput, user=Depends(require(Role.REVIEWER))):
    return reviews.decide(run_id, user["id"], data)


@router.get("/triage")
def list_triage(
    run_id: UUID,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(require_any(Role.ANALYST, Role.REVIEWER, Role.READER)),
):
    return triage.candidates(run_id, limit, offset)


@router.get("/release")
def release(run_id: UUID, _user=Depends(require_any(Role.ANALYST, Role.REVIEWER, Role.READER))):
    return exports.publication(run_id)


@router.get("/release.csv", response_class=Response)
def download(run_id: UUID, _user=Depends(require_any(Role.ANALYST, Role.REVIEWER, Role.READER))):
    release = exports.publication(run_id)
    return Response(
        exports.render_csv(release), media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{release["resource"]}-{run_id}.csv"'},
    )
