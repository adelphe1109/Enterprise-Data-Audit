from io import BytesIO
from uuid import UUID

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy.orm import Session, joinedload

from app.core.exceptions import AuditError
from app.infrastructure.db.models.audit import Anomaly, AuditRuleResult, AuditRun
from app.infrastructure.db.models.enums import RuleResultStatus
from app.infrastructure.db.models.rules import QualityRule, RuleVersion
from app.infrastructure.db.models.source import Dataset


class PDFReportService:
    def __init__(self, db: Session) -> None:
        self.db = db

    def generate(self, audit_id: UUID) -> bytes:
        audit = self._load_audit(audit_id)
        dataset = self.db.get(Dataset, audit.dataset_id)
        if dataset is None:
            raise AuditError("Dataset introuvable.")

        results = self._load_results(audit.id)
        rules_by_version = self._load_rules(results)

        buf = BytesIO()
        doc = SimpleDocTemplate(
            buf, pagesize=A4,
            leftMargin=2 * cm, rightMargin=2 * cm,
            topMargin=2 * cm, bottomMargin=2 * cm,
            title=f"Audit Report — {dataset.name}",
        )
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "Title2", parent=styles["Title"], fontSize=20, spaceAfter=12,
        )
        h2 = ParagraphStyle("H2", parent=styles["Heading2"], fontSize=14, spaceAfter=8)
        body = styles["BodyText"]

        story: list = []
        story += self._title_page(audit, dataset, title_style, h2, body)
        story += self._general_info(audit, dataset, h2, body)
        story += self._scope(results, rules_by_version, h2, body)
        story += self._methodology(h2, body)
        story += self._results_table(results, rules_by_version, h2, body)
        story += self._anomalies_section(audit, results, h2, body)
        story += self._indicators(audit, h2, body)
        story += self._recommendations(audit, results, rules_by_version, h2, body)
        doc.build(story)
        return buf.getvalue()

    # --- chargement ---

    def _load_audit(self, audit_id: UUID) -> AuditRun:
        audit = (
            self.db.query(AuditRun)
            .options(joinedload(AuditRun.results))
            .filter(AuditRun.id == audit_id).first()
        )
        if audit is None:
            raise AuditError("Audit introuvable.")
        return audit

    def _load_results(self, audit_id: UUID) -> list[AuditRuleResult]:
        return (
            self.db.query(AuditRuleResult)
            .filter(AuditRuleResult.audit_run_id == audit_id)
            .order_by(AuditRuleResult.created_at).all()
        )

    def _load_rules(
        self, results: list[AuditRuleResult]
    ) -> dict[UUID, tuple[QualityRule, RuleVersion]]:
        version_ids = [r.rule_version_id for r in results]
        versions = {
            v.id: v
            for v in self.db.query(RuleVersion)
            .filter(RuleVersion.id.in_(version_ids)).all()
        }
        rule_ids = list({v.rule_id for v in versions.values()})
        rules = {
            r.id: r
            for r in self.db.query(QualityRule)
            .filter(QualityRule.id.in_(rule_ids)).all()
        }
        return {
            vid: (rules[v.rule_id], v) for vid, v in versions.items()
        }

    # --- sections ---

    def _title_page(self, audit, dataset, title_style, h2, body):
        return [
            Spacer(1, 2 * cm),
            Paragraph("Audit Report", title_style),
            Paragraph(f"Dataset: {dataset.name}", h2),
            Spacer(1, 0.5 * cm),
            Paragraph(
                f"Audit ID: <font face='Courier'>{audit.id}</font>", body,
            ),
            Paragraph(f"Date: {audit.created_at.strftime('%Y-%m-%d %H:%M')}", body),
            Paragraph(f"Status: <b>{audit.status.value}</b>", body),
            PageBreak(),
        ]

    def _general_info(self, audit, dataset, h2, body):
        rows = [
            ["Dataset", dataset.name],
            ["Rows", f"{dataset.row_count:,}"],
            ["Columns", str(dataset.column_count)],
            ["Snapshot hash", dataset.snapshot_hash[:16] + "…"],
            ["Total rules", str(audit.total_rules or 0)],
            ["Executed rules", str(audit.executed_rules or 0)],
        ]
        t = Table(rows, colWidths=[5 * cm, 10 * cm])
        t.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        return [Paragraph("1. Informations générales", h2), t, Spacer(1, 0.5 * cm)]

    def _scope(self, results, rules_by_version, h2, body):
        by_dim: dict[str, int] = {}
        for r in results:
            rule, _ = rules_by_version.get(r.rule_version_id, (None, None))
            if rule:
                d = rule.dimension.value
                by_dim[d] = by_dim.get(d, 0) + 1
        rows = [["Dimension", "Rules"]] + [
            [d, str(n)] for d, n in sorted(by_dim.items())
        ]
        t = Table(rows, colWidths=[8 * cm, 4 * cm])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ]))
        return [Paragraph("2. Périmètre de l'audit", h2), t, Spacer(1, 0.5 * cm)]

    def _methodology(self, h2, body):
        return [
            Paragraph("3. Méthodologie", h2),
            Paragraph(
                "Score par dimension = 100 × Σ(poids des règles PASSED) / "
                "Σ(poids des règles PASSED+FAILED). Poids par sévérité : "
                "critical=3, major=2, minor=1.", body,
            ),
            Paragraph(
                "Score global = moyenne des scores de dimensions pondérée par le "
                "nombre de règles exécutables de chaque dimension.", body,
            ),
            Paragraph(
                "Les statuts <b>ERROR</b> et <b>SKIPPED</b> sont exclus du calcul "
                "du score mais comptés dans la couverture (executed / total). "
                "Un score doit toujours être lu conjointement avec son taux de "
                "couverture.", body,
            ),
            Spacer(1, 0.5 * cm),
        ]

    def _results_table(self, results, rules_by_version, h2, body):
        rows = [["Rule", "Dimension", "Severity", "Status", "Failed", "Rate"]]
        for r in results:
            rule, _ = rules_by_version.get(r.rule_version_id, (None, None))
            rows.append([
                (rule.name if rule else "?")[:35],
                rule.dimension.value if rule else "?",
                rule.severity.value if rule else "?",
                r.status.value,
                str(r.rows_failed),
                f"{(r.failure_rate * 100):.1f}%",
            ])
        t = Table(rows, repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
            ("ALIGN", (4, 0), (5, -1), "RIGHT"),
        ]))
        return [
            Paragraph("4. Résultats des contrôles", h2), t,
            Spacer(1, 0.5 * cm),
        ]

    def _anomalies_section(self, audit, results, h2, body):
        total = sum(r.anomaly_count for r in results)
        items: list = [
            Paragraph("5. Anomalies détectées", h2),
            Paragraph(f"Total anomalies signalées : <b>{total}</b>.", body),
        ]
        # Échantillon : on montre les 20 premières anomalies des 3 règles
        # qui ont le plus échoué.
        top_results = sorted(
            [r for r in results if r.rows_failed > 0],
            key=lambda x: x.rows_failed, reverse=True,
        )[:3]

        rows = [["Rule", "Row", "Column", "Detected", "Message"]]
        for r in top_results:
            anomalies = (
                self.db.query(Anomaly)
                .filter(Anomaly.audit_rule_result_id == r.id)
                .order_by(Anomaly.row_index)
                .limit(10).all()
            )
            for a in anomalies:
                rows.append([
                    r.id.hex[:6],
                    str(a.row_index),
                    (a.column_name or "—")[:15],
                    (a.detected_value or "∅")[:20],
                    (a.message or "")[:40],
                ])

        if len(rows) > 1:
            t = Table(rows, repeatRows=1)
            t.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
            ]))
            items.append(t)
        else:
            items.append(Paragraph("Aucune anomalie à signaler.", body))
        items.append(Spacer(1, 0.5 * cm))
        return items

    def _indicators(self, audit, h2, body):
        gs = f"{audit.global_score:.1f}" if audit.global_score is not None else "N/A"
        cov = (
            f"{audit.coverage_rate * 100:.1f}%"
            if audit.coverage_rate is not None else "N/A"
        )
        rows = [
            ["Indicateur", "Valeur"],
            ["Score global", gs],
            ["Couverture", cov],
            ["Règles en succès", str(audit.passed_rules or 0)],
            ["Règles en échec", str(audit.failed_rules or 0)],
            ["Règles en erreur", str(audit.error_rules or 0)],
        ]
        bd = (audit.summary or {}).get("by_dimension", {})
        for dim, info in sorted(bd.items()):
            score = info.get("score")
            rows.append([
                f"  → {dim}",
                f"{score:.1f}" if score is not None else "N/A",
            ])
        t = Table(rows, colWidths=[8 * cm, 4 * cm])
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
            ("ALIGN", (1, 1), (1, -1), "RIGHT"),
        ]))
        return [Paragraph("6. Indicateurs de qualité", h2), t, Spacer(1, 0.5 * cm)]

    def _recommendations(self, audit, results, rules_by_version, h2, body):
        items: list = [Paragraph("7. Recommandations techniques", h2)]
        recs: list[str] = []

        for r in results:
            rule, _ = rules_by_version.get(r.rule_version_id, (None, None))
            if rule is None:
                continue
            if r.status == RuleResultStatus.FAILED and rule.severity.value == "critical":
                recs.append(
                    f"<b>[Critique]</b> Corriger la règle « {rule.name} » : "
                    f"{r.rows_failed} ligne(s) en échec."
                )
            elif r.status == RuleResultStatus.FAILED and rule.severity.value == "major":
                recs.append(
                    f"<b>[Majeur]</b> Examiner la règle « {rule.name} » : "
                    f"{r.rows_failed} ligne(s) en échec."
                )
            elif r.status == RuleResultStatus.ERROR:
                recs.append(
                    f"<b>[Erreur d'évaluation]</b> La règle « {rule.name} » n'a pas pu "
                    f"être évaluée : {r.error_message or 'raison inconnue'}."
                )

        if audit.coverage_rate is not None and audit.coverage_rate < 1.0:
            recs.append(
                f"Le taux de couverture est de {audit.coverage_rate * 100:.1f}%. "
                f"Résoudre les erreurs d'évaluation pour améliorer la couverture "
                f"avant d'interpréter le score global."
            )

        if not recs:
            recs.append(
                "Aucune recommandation critique. Continuer à surveiller la qualité "
                "des données au fil de l'eau."
            )

        for rec in recs:
            items.append(Paragraph(f"• {rec}", body))
        return items