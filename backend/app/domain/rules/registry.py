from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from app.domain.rules.params import (
    ComparisonParams,
    ConditionalRequiredParams,
    DateOrderParams,
    InSetParams,
    NotEmptyParams,
    NotNullParams,
    RangeParams,
    RegexParams,
    UniqueParams,
    ForeignKeyExistsParams,
)
from app.infrastructure.db.models.enums import QualityDimension


@dataclass(frozen=True)
class RuleTypeInfo:
    dimension: QualityDimension
    params_model: type[BaseModel]
    column_fields: tuple[str, ...]
    description: str


RULE_TYPES: dict[str, RuleTypeInfo] = {
    "completeness.not_null": RuleTypeInfo(
        dimension=QualityDimension.COMPLETENESS,
        params_model=NotNullParams,
        column_fields=("column",),
        description="La colonne ne doit contenir aucune valeur NULL.",
    ),
    "completeness.not_empty": RuleTypeInfo(
        dimension=QualityDimension.COMPLETENESS,
        params_model=NotEmptyParams,
        column_fields=("column",),
        description="La colonne ne doit contenir ni NULL ni chaîne vide/espaces.",
    ),
    "uniqueness.unique": RuleTypeInfo(
        dimension=QualityDimension.UNIQUENESS,
        params_model=UniqueParams,
        column_fields=("column",),
        description="Les valeurs de la colonne doivent être uniques (hors NULL).",
    ),
    "validity.regex": RuleTypeInfo(
        dimension=QualityDimension.VALIDITY,
        params_model=RegexParams,
        column_fields=("column",),
        description="Chaque valeur non NULL doit correspondre au motif regex.",
    ),
    "validity.range": RuleTypeInfo(
        dimension=QualityDimension.VALIDITY,
        params_model=RangeParams,
        column_fields=("column",),
        description="Chaque valeur numérique doit être dans les bornes.",
    ),
    "validity.in_set": RuleTypeInfo(
        dimension=QualityDimension.VALIDITY,
        params_model=InSetParams,
        column_fields=("column",),
        description="Chaque valeur doit appartenir à l'ensemble autorisé.",
    ),
    "consistency.comparison": RuleTypeInfo(
        dimension=QualityDimension.CONSISTENCY,
        params_model=ComparisonParams,
        column_fields=("left_column", "right_column"),
        description="Comparaison entre deux colonnes (ex. TTC >= HT).",
    ),
    "consistency.date_order": RuleTypeInfo(
        dimension=QualityDimension.CONSISTENCY,
        params_model=DateOrderParams,
        column_fields=("earlier_column", "later_column"),
        description="Une date doit précéder (ou égaler) une autre date.",
    ),
    "consistency.conditional_required": RuleTypeInfo(
        dimension=QualityDimension.CONSISTENCY,
        params_model=ConditionalRequiredParams,
        column_fields=("condition_column", "required_column"),
        description="Si condition = valeur, alors required_column ne doit pas être NULL.",
    ),
    "referential_integrity.foreign_key_exists": RuleTypeInfo(
        dimension=QualityDimension.REFERENTIAL_INTEGRITY,
        params_model=ForeignKeyExistsParams,
        column_fields=("column",),  # reference_column est sur un autre dataset
        description="Chaque valeur non NULL doit exister dans la colonne de référence.",
    ),
}


def get_rule_type_info(rule_type: str) -> RuleTypeInfo:
    info = RULE_TYPES.get(rule_type)
    if info is None:
        raise ValueError(f"Type de règle inconnu : {rule_type}")
    return info


def referenced_columns(info: RuleTypeInfo, validated_params: BaseModel) -> set[str]:
    """Retourne l'ensemble des noms de colonnes référencés dans les params."""
    return {getattr(validated_params, f) for f in info.column_fields}


def list_rule_type_summaries() -> list[dict[str, Any]]:
    """Métadonnées pour l'UI : types disponibles + JSON schema de params."""
    return [
        {
            "rule_type": rt,
            "dimension": info.dimension.value,
            "description": info.description,
            "params_schema": info.params_model.model_json_schema(),
        }
        for rt, info in RULE_TYPES.items()
    ]