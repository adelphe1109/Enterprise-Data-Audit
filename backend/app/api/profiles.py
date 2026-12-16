from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.api.schemas.profiles import (
    DatasetProfileResponse,
    DatasetProfileSummary,
)
from app.core.exceptions import AuditError
from app.infrastructure.db.models.profiling import DatasetProfile
from app.infrastructure.db.session import get_db
from app.services.profiling_service import ProfilingService

router = APIRouter(
    prefix="/api/datasets/{dataset_id}/profiles",
    tags=["profiling"],
)


@router.post(
    "",
    response_model=DatasetProfileResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_profile(dataset_id: UUID, db: Session = Depends(get_db)):
    svc = ProfilingService(db=db)
    try:
        return svc.profile_dataset(dataset_id)
    except AuditError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e


@router.get("/latest", response_model=DatasetProfileResponse)
def get_latest_profile(dataset_id: UUID, db: Session = Depends(get_db)):
    profile = (
        db.query(DatasetProfile)
        .options(joinedload(DatasetProfile.columns))
        .filter(DatasetProfile.dataset_id == dataset_id)
        .order_by(DatasetProfile.created_at.desc())
        .first()
    )
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Aucun profil.")
    return profile


@router.get("", response_model=list[DatasetProfileSummary])
def list_profiles(dataset_id: UUID, db: Session = Depends(get_db)):
    return (
        db.query(DatasetProfile)
        .filter(DatasetProfile.dataset_id == dataset_id)
        .order_by(DatasetProfile.created_at.desc())
        .all()
    )