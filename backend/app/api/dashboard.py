from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.schemas.dashboard import (
    AuditComparisonResponse,
    DashboardOverviewResponse,
    EvolutionPoint,
    RankingItem,
)
from app.core.exceptions import AuditError
from app.infrastructure.db.session import get_db
from app.services.dashboard_service import DashboardService

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/overview", response_model=DashboardOverviewResponse)
def overview(db: Session = Depends(get_db)):
    return DashboardService(db).overview()


@router.get("/ranking", response_model=list[RankingItem])
def ranking(
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return DashboardService(db).ranking(limit=limit)


@router.get(
    "/evolution/{dataset_id}",
    response_model=list[EvolutionPoint],
)
def evolution(dataset_id: UUID, db: Session = Depends(get_db)):
    try:
        return DashboardService(db).evolution(dataset_id)
    except AuditError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e


@router.get(
    "/compare/{audit_a_id}/{audit_b_id}",
    response_model=AuditComparisonResponse,
)
def compare(
    audit_a_id: UUID,
    audit_b_id: UUID,
    db: Session = Depends(get_db),
):
    try:
        return DashboardService(db).compare_audits(
            audit_a_id, audit_b_id,
        )
    except AuditError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e