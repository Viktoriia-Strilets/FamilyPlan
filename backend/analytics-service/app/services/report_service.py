from sqlalchemy.orm import Session

from app import models


def get_all_reports(db: Session, family_id: int):
    """Повертає автоматично сформовані звіти конкретної сім'ї."""
    return (
        db.query(models.ExpenseReportModel)
        .filter(
            models.ExpenseReportModel.family_id == family_id
        )
        .order_by(
            models.ExpenseReportModel.period.desc()
        )
        .all()
    )