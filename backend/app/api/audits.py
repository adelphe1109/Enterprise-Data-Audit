from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from fastapi import Response
from app.services.pdf_report_service import PDFReportService

from app.api.schemas.audits import (
    AnomalyPageResponse,
    AnomalyResponse,
    AuditCreateRequest,
    AuditDetailResponse,
    AuditResponse,
    RuleResultResponse,
)
from app.core.exceptions import AuditError
from app.infrastructure.db.models.audit import Anomaly, AuditRuleResult, AuditRun
from app.infrastructure.db.session import get_db
from app.services.audit_service import AuditService

router = APIRouter(prefix="/api", tags=["audits"])


@router.post(
    "/datasets/{dataset_id}/audits",
    response_model=AuditDetailResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_audit(
    dataset_id: UUID,
    payload: AuditCreateRequest | None = None,
    db: Session = Depends(get_db),
):
    payload = payload or AuditCreateRequest()
    svc = AuditService(db=db)
    try:
        audit = svc.create_and_execute(
            dataset_id, sample_limit=payload.sample_limit
        )
    except AuditError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(e)) from e
    # Retourne l'audit avec ses résultats
    return _to_detail(svc.get_audit(audit.id))


@router.get(
    "/datasets/{dataset_id}/audits",
    response_model=list[AuditResponse],
)
def list_audits(dataset_id: UUID, db: Session = Depends(get_db)):
    svc = AuditService(db=db)
    return svc.list_audits_for_dataset(dataset_id)


@router.get("/audits/{audit_id}", response_model=AuditDetailResponse)
def get_audit(audit_id: UUID, db: Session = Depends(get_db)):
    svc = AuditService(db=db)
    try:
        audit = svc.get_audit(audit_id)
    except AuditError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e
    return _to_detail(audit)


@router.get(
    "/audits/{audit_id}/results",
    response_model=list[RuleResultResponse],
)
def list_audit_results(audit_id: UUID, db: Session = Depends(get_db)):
    results = (
        db.query(AuditRuleResult)
        .filter(AuditRuleResult.audit_run_id == audit_id)
        .order_by(AuditRuleResult.created_at)
        .all()
    )
    return results


@router.get(
    "/audit-results/{result_id}/anomalies",
    response_model=AnomalyPageResponse,
)
def list_anomalies(
    result_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    base = db.query(Anomaly).filter(Anomaly.audit_rule_result_id == result_id)
    total = base.count()
    items = (
        base.order_by(Anomaly.row_index)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return AnomalyPageResponse(
        items=[AnomalyResponse.model_validate(a) for a in items],
        page=page,
        page_size=page_size,
        total=total,
    )


def _to_detail(audit: AuditRun) -> AuditDetailResponse:
    return AuditDetailResponse(
        id=audit.id,
        dataset_id=audit.dataset_id,
        status=audit.status.value,
        started_at=audit.started_at,
        finished_at=audit.finished_at,
        global_score=audit.global_score,
        coverage_rate=audit.coverage_rate,
        total_rules=audit.total_rules,
        executed_rules=audit.executed_rules,
        passed_rules=audit.passed_rules,
        failed_rules=audit.failed_rules,
        error_rules=audit.error_rules,
        summary=audit.summary,
        error_message=audit.error_message,
        created_at=audit.created_at,
        results=[
            RuleResultResponse.model_validate(r) for r in audit.results
        ],
    )

@router.get("/audits/{audit_id}/report")
def download_audit_report(audit_id: UUID, db: Session = Depends(get_db)):
    try:
        pdf_bytes = PDFReportService(db).generate(audit_id)
    except AuditError as e:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(e)) from e
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="audit-report-{audit_id}.pdf"'
            )
        },
    )