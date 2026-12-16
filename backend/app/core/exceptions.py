from fastapi import HTTPException, status


class NotFoundException(HTTPException):
    def __init__(self, detail: str = "Resource not found") -> None:
        super().__init__(status_code=status.HTTP_404_NOT_FOUND, detail=detail)

class AuditError(Exception):
    """Erreur métier de base."""


class SourceConnectionError(AuditError):
    """La source n'est pas joignable."""


class RuleEvaluationError(AuditError):
    """Une règle n'a pas pu être évaluée (statut ERROR, pas FAILED)."""

class DatasetImportError(AuditError):
    """Échec d'import d'un dataset (fichier invalide, trop gros, illisible...)."""

