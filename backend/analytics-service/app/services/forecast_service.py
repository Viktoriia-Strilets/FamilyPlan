
from sqlalchemy.orm import Session

from app import models


def _month_number(period: str) -> int:
    """Перетворює YYYY-MM на порядковий номер місяця."""
    year, month = map(int, period.split("-"))
    return year * 12 + month


def _calculate_weighted_average(amounts: list[float]) -> float:
    """Розраховує прогноз методом зваженого середнього."""
    if len(amounts) == 2:
        weights = [0.4, 0.6]
    else:
        weights = [0.2, 0.3, 0.5]

    predicted = sum(
        amount * weight
        for amount, weight in zip(amounts, weights)
    )

    return round(max(0, predicted), 2)


def _insufficient_data_response() -> dict:
    """Формує відповідь за недостатньої кількості даних."""
    return {
        "period": "Наступний місяць",
        "predicted_amount": None,
        "categories": [],
        "basis_description": (
            "Недостатньо даних для побудови прогнозу. "
            "Потрібні фактичні витрати щонайменше "
            "за два послідовні місяці."
        ),
    }


def forecast_future_expenses(
    db: Session,
    family_id: int
):
    """Прогнозує загальні та категоріальні витрати сім'ї."""

    # Отримуємо звіти сім'ї.
    reports = (
        db.query(models.ExpenseReportModel)
        .filter(
            models.ExpenseReportModel.family_id == family_id
        )
        .order_by(
            models.ExpenseReportModel.period.asc()
        )
        .all()
    )

    if len(reports) < 2:
        return _insufficient_data_response()

    # Використовуємо не більше трьох останніх місяців.
    recent_reports = reports[-3:]

    periods = [
        report.period
        for report in recent_reports
    ]

    # Перевіряємо послідовність місяців.
    month_numbers = [
        _month_number(period)
        for period in periods
    ]

    if any(
        month_numbers[index] - month_numbers[index - 1] != 1
        for index in range(1, len(month_numbers))
    ):
        return _insufficient_data_response()

    # Загальний прогноз.
    total_amounts = [
        float(report.total_spent or 0)
        for report in recent_reports
    ]

    predicted_total = _calculate_weighted_average(
        total_amounts
    )

    # Отримуємо статистику категорій за ті самі місяці.
    category_rows = (
        db.query(
            models.CategoryStatisticsModel.category,
            models.CategoryStatisticsModel.period,
            models.CategoryStatisticsModel.total_amount,
        )
        .filter(
            models.CategoryStatisticsModel.family_id == family_id,
            models.CategoryStatisticsModel.period.in_(periods),
        )
        .all()
    )

    # Створюємо структуру:
    # {категорія: {період: сума}}
    category_data = {}

    for row in category_rows:
        category_data.setdefault(
            row.category,
            {}
        )[row.period] = float(row.total_amount or 0)

    # Розраховуємо прогноз для кожної категорії.
    category_forecasts = []

    for category, monthly_amounts in category_data.items():

        # Якщо в певному місяці витрат за категорією не було,
        # використовуємо нуль.
        amounts = [
            monthly_amounts.get(period, 0.0)
            for period in periods
        ]

        predicted_amount = _calculate_weighted_average(
            amounts
        )

        if predicted_amount > 0:
            category_forecasts.append({
                "category": category,
                "predicted_amount": predicted_amount,
            })

    # Спочатку показуємо категорії з найбільшими прогнозованими витратами.
    category_forecasts.sort(
        key=lambda item: item["predicted_amount"],
        reverse=True,
    )

    return {
        "period": "Наступний місяць",
        "predicted_amount": predicted_total,
        "categories": category_forecasts,
        "basis_description": (
            "Прогноз розраховано методом зваженого "
            f"середнього за {len(recent_reports)} "
            "послідовні місяці фактичних витрат. "
            "Останній місяць має найбільшу вагу. "
            "Для категоріального прогнозу використано "
            "помісячну статистику фактичних витрат."
        ),
    }
