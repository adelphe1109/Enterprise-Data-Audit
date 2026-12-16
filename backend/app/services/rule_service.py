from uuid import UUID

import duckdb
from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.exceptions import AuditError
from app.domain.rules.registry import (
    RULE_TYPES,
    referenced_columns,
)
from app.infrastructure.db.models.enums import Severity
from app.infrastructure.db.models.rules import QualityRule, RuleVersion
from app.infrastructure.db.models.source import Dataset


class RuleService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # --- création ---

    def create_rule(
        self,
        *,
        dataset_id: UUID,
        name: str,
        description: str | None,
        rule_type: str,
        severity: Severity,
        params: dict,
        is_active: bool = True,
    ) -> tuple[QualityRule, RuleVersion]:
        info = self._info(rule_type)
        validated = self._validate_params(info, params)
        available = self._available_columns(dataset_id)
        self._check_columns(info, validated, available, dataset_id)

        rule = QualityRule(
            dataset_id=dataset_id,
            name=name,
            description=description,
            dimension=info.dimension,
            rule_type=rule_type,
            severity=severity,
            is_active=is_active,
        )
        self.db.add(rule)
        self.db.flush()
        version = RuleVersion(
            rule_id=rule.id,
            version=1,
            params=validated.model_dump(mode="json"),
        )
        self.db.add(version)
        self.db.commit()
        self.db.refresh(rule)
        self.db.refresh(version)
        return rule, version

    # --- mise à jour ---

    def update_rule(
        self,
        rule_id: UUID,
        *,
        name: str | None = None,
        description: str | None = None,
        severity: Severity | None = None,
        is_active: bool | None = None,
        params: dict | None = None,
        change_reason: str | None = None,
    ) -> tuple[QualityRule, RuleVersion]:
        rule = self.db.get(QualityRule, rule_id)
        if rule is None:
            raise AuditError("Règle introuvable.")

        if name is not None:
            rule.name = name
        if description is not None:
            rule.description = description
        if severity is not None:
            rule.severity = severity
        if is_active is not None:
            rule.is_active = is_active

        current = self._current_version(rule)
        if current is None:
            raise AuditError("Règle sans version : état incohérent.")

        if params is not None:
            info = self._info(rule.rule_type)
            validated = self._validate_params(info, params)
            available = self._available_columns(rule.dataset_id)
            self._check_columns(info, validated, available, rule.dataset_id)
            new_params = validated.model_dump(mode="json")
            if new_params != current.params:
                current = RuleVersion(
                    rule_id=rule.id,
                    version=current.version + 1,
                    params=new_params,
                    change_reason=change_reason,
                )
                self.db.add(current)

        self.db.commit()
        self.db.refresh(rule)
        self.db.refresh(current)
        return rule, current

    # --- lecture ---

    def get_rule_with_current_version(
        self, rule_id: UUID
    ) -> tuple[QualityRule, RuleVersion]:
        rule = self.db.get(QualityRule, rule_id)
        if rule is None:
            raise AuditError("Règle introuvable.")
        current = self._current_version(rule)
        if current is None:
            raise AuditError("Règle sans version.")
        return rule, current

    def list_rules_for_dataset(
        self, dataset_id: UUID
    ) -> list[tuple[QualityRule, int]]:
        """Retourne [(rule, current_version_number), ...] en 2 requêtes."""
        rules = (
            self.db.query(QualityRule)
            .filter(QualityRule.dataset_id == dataset_id)
            .order_by(QualityRule.created_at.desc())
            .all()
        )
        if not rules:
            return []
        rule_ids = [r.id for r in rules]
        versions = dict(
            self.db.query(RuleVersion.rule_id, func.max(RuleVersion.version))
            .filter(RuleVersion.rule_id.in_(rule_ids))
            .group_by(RuleVersion.rule_id)
            .all()
        )
        return [(r, int(versions.get(r.id, 0))) for r in rules]

    def list_versions(self, rule_id: UUID) -> list[RuleVersion]:
        rule = self.db.get(QualityRule, rule_id)
        if rule is None:
            raise AuditError("Règle introuvable.")
        return (
            self.db.query(RuleVersion)
            .filter(RuleVersion.rule_id == rule_id)
            .order_by(RuleVersion.version.desc())
            .all()
        )

    # --- suppression ---

    def delete_rule(self, rule_id: UUID) -> None:
        rule = self.db.get(QualityRule, rule_id)
        if rule is None:
            raise AuditError("Règle introuvable.")
        self.db.delete(rule)
        self.db.commit()

    # --- internes ---

    @staticmethod
    def _info(rule_type: str):
        info = RULE_TYPES.get(rule_type)
        if info is None:
            raise AuditError(f"Type de règle inconnu : {rule_type}")
        return info

    @staticmethod
    def _validate_params(info, params: dict):
        try:
            return info.params_model.model_validate(params)
        except ValidationError as e:
            raise AuditError(f"Paramètres invalides : {e.errors()}") from e

    def _check_columns(self, info, validated, available: set[str], dataset_id: UUID) -> None:
        referenced = referenced_columns(info, validated)
        missing = referenced - available
        if missing:
            raise AuditError(
                f"Colonnes inconnues dans le dataset : {sorted(missing)}"
            )

        # Cas particulier : référentielle. On valide la colonne de
        # référence dans le dataset cible.
        from app.domain.rules.params import ForeignKeyExistsParams
        if isinstance(validated, ForeignKeyExistsParams):
            ref_dataset = self.db.get(Dataset, validated.reference_dataset_id)
            if ref_dataset is None:
                raise AuditError(
                    f"Dataset de référence introuvable : "
                    f"{validated.reference_dataset_id}"
                )
            ref_cols = self._available_columns(ref_dataset.id)
            if validated.reference_column not in ref_cols:
                raise AuditError(
                    f"Colonne de référence '{validated.reference_column}' "
                    f"introuvable dans le dataset cible."
                )

    def _available_columns(self, dataset_id: UUID) -> set[str]:
        dataset = self.db.get(Dataset, dataset_id)
        if dataset is None:
            raise AuditError("Dataset introuvable.")
        con = duckdb.connect()
        try:
            escaped = str(dataset.storage_path).replace("'", "''")
            rows = con.execute(
                f"DESCRIBE SELECT * FROM read_parquet('{escaped}')"
            ).fetchall()
            return {r[0] for r in rows}
        finally:
            con.close()

    def _current_version(self, rule: QualityRule) -> RuleVersion | None:
        return (
            self.db.query(RuleVersion)
            .filter(RuleVersion.rule_id == rule.id)
            .order_by(RuleVersion.version.desc())
            .first()
        )

    def get_active_rules_for_audit(
        self, dataset_id: UUID
    ) -> list[tuple[QualityRule, RuleVersion]]:
        rules = (
            self.db.query(QualityRule)
            .filter(
                QualityRule.dataset_id == dataset_id,
                QualityRule.is_active.is_(True),
            )
            .all()
        )
        result = []
        for rule in rules:
            version = self._current_version(rule)
            if version is not None:
                result.append((rule, version))
        return result