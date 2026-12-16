from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.schemas.rules import (
    RuleCreateRequest,
    RuleDetailResponse,
    RuleSummaryResponse,
    RuleTypeSummary,
    RuleUpdateRequest,
    RuleVersionResponse,
)
from app.core.exceptions import AuditError
from app.domain.rules.registry import list_rule_type_summaries
from app.infrastructure.db.models.rules import QualityRule, RuleVersion
from app.infrastructure.db.session import get_db
from app.services.rule_service import RuleService

router = APIRouter(prefix="/api", tags=["rules"])


def _to_summary(rule: QualityRule, version_number: int) -> RuleSummaryResponse:
    return RuleSummaryResponse(
        id=rule.id,
        dataset_id=rule.dataset_id,
        name=rule.name,
        description=rule.description,
        dimension=rule.dimension.value,
        rule_type=rule.rule_type,
        severity=rule.severity.value,
        is_active=rule.is_active,
        current_version=version_number,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )


def _to_detail(rule: QualityRule, version: RuleVersion) -> RuleDetailResponse:
    return RuleDetailResponse(
        id=rule.id,
        dataset_id=rule.dataset_id,
        name=rule.name,
        description=rule.description,
        dimension=rule.dimension.value,
        rule_type=rule.rule_type,
        severity=rule.severity.value,
        is_active=rule.is_active,
        current_version=version.version,
        params=version.params,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )


@router.post(
    "/datasets/{dataset_id}/rules",
    response_model=RuleDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_rule(
    dataset_id: UUID,
    payload: RuleCreateRequest,
    db: Session = Depends(get_db),
) -> RuleDetailResponse:
    svc = RuleService(db=db)
    try:
        rule, version = svc.create_rule(
            dataset_id=dataset_id,
            name=payload.name,
            description=payload.description,
            rule_type=payload.rule_type,
            severity=payload.severity,
            params=payload.params,
            is_active=payload.is_active,
        )
    except AuditError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    return _to_detail(rule, version)


@router.get(
    "/datasets/{dataset_id}/rules",
    response_model=list[RuleSummaryResponse],
)
def list_rules(dataset_id: UUID, db: Session = Depends(get_db)):
    svc = RuleService(db=db)
    try:
        pairs = svc.list_rules_for_dataset(dataset_id)
    except AuditError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    return [_to_summary(rule, vnum) for rule, vnum in pairs]


@router.get("/rules/{rule_id}", response_model=RuleDetailResponse)
def get_rule(rule_id: UUID, db: Session = Depends(get_db)):
    svc = RuleService(db=db)
    try:
        rule, version = svc.get_rule_with_current_version(rule_id)
    except AuditError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e
    return _to_detail(rule, version)


@router.patch("/rules/{rule_id}", response_model=RuleDetailResponse)
def update_rule(
    rule_id: UUID,
    payload: RuleUpdateRequest,
    db: Session = Depends(get_db),
):
    svc = RuleService(db=db)
    try:
        rule, current = svc.update_rule(
            rule_id,
            name=payload.name,
            description=payload.description,
            severity=payload.severity,
            is_active=payload.is_active,
            params=payload.params,
            change_reason=payload.change_reason,
        )
    except AuditError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    return _to_detail(rule, current)


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(rule_id: UUID, db: Session = Depends(get_db)):
    svc = RuleService(db=db)
    try:
        svc.delete_rule(rule_id)
    except AuditError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e


@router.get(
    "/rules/{rule_id}/versions",
    response_model=list[RuleVersionResponse],
)
def list_rule_versions(rule_id: UUID, db: Session = Depends(get_db)):
    svc = RuleService(db=db)
    try:
        return svc.list_versions(rule_id)
    except AuditError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e


@router.get("/rule-types", response_model=list[RuleTypeSummary])
def list_rule_types() -> list[dict]:
    return list_rule_type_summaries()