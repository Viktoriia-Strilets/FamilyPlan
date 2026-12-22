from datetime import datetime

from sqlalchemy.orm import Session

from app import models


def _month_number(period: str) -> int:
    """Перетворює YYYY-MM на порядковий номер місяця."""
    year, month = map(int, period.split("-"))
    return year * 12 + month


def forecast_future_expenses(
    db: Session,
    family_id: int
):
    reports = (
        db.query(models.ExpenseReportModel)
        .filter(
            models.ExpenseReportModel.family_id == family_id
        )
        .order_by(models.ExpenseReportModel.period.asc())
        .all()
    )

    if len(reports) < 2:
        return {
            "period": "Наступний місяць",
            "predicted_amount": None,
            "basis_description": (
                "Недостатньо даних для прогнозу. "
                "Потрібні фактичні витрати щонайменше за два місяці."
            ),
        }

    # Беремо не більше трьох останніх звітних місяців.
    recent_reports = reports[-3:]

    # Перевіряємо, чи місяці йдуть послідовно.
    month_numbers = [
        _month_number(report.period)
        for report in recent_reports
    ]

    if any(
        month_numbers[index] - month_numbers[index - 1] != 1
        for index in range(1, len(month_numbers))
    ):
        return {
            "period": "Наступний місяць",
            "predicted_amount": None,
            "basis_description": (
                "Недостатньо послідовних місячних даних "
                "для надійного прогнозу."
            ),
        }

    amounts = [
        float(report.total_spent or 0)
        for report in recent_reports
    ]

    if len(amounts) == 2:
        # Для двох місяців більшу вагу має останній.
        predicted_amount = (
            amounts[-2] * 0.4
            + amounts[-1] * 0.6
        )
    else:
        # Для трьох місяців ваги: 20%, 30%, 50%.
        predicted_amount = (
            amounts[-3] * 0.2
            + amounts[-2] * 0.3
            + amounts[-1] * 0.5
        )

    return {
        "period": "Наступний місяць",
        "predicted_amount": round(
            max(0, predicted_amount),
            2
        ),
        "basis_description": (
            "Прогноз розраховано методом зваженого "
            f"середнього за {len(recent_reports)} "
            "послідовні місяці фактичних витрат. "
            "Останній місяць має найбільшу вагу."
        ),
    }