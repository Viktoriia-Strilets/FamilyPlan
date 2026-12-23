"""Контракт подій RabbitMQ (див. docs/rabbitmq-events.md)."""

"""Контракт подій RabbitMQ."""

EXCHANGE = "familyplan.events"

# Budget events
BUDGET_EXPENSE_CREATED = "budget.expense.created"
BUDGET_EXPENSE_UPDATED = "budget.expense.updated"
BUDGET_EXPENSE_DELETED = "budget.expense.deleted"

# Budget plan events
BUDGET_PLAN_CREATED = "budget.plan.created"
BUDGET_PLAN_UPDATED = "budget.plan.updated"
BUDGET_PLAN_DELETED = "budget.plan.deleted"

# Shopping events
SHOPPING_PURCHASE_COMPLETED = "shopping.purchase.completed"

# User / Family events
FAMILY_DELETED = "family.deleted"
FAMILY_MEMBER_CREATED = "family.member.created"
FAMILY_MEMBER_UPDATED = "family.member.updated"
FAMILY_MEMBER_DELETED = "family.member.deleted"


def expense_upserted(expense, email=None) -> dict:
    """Тіло події для ORM-об'єкта витрати з Budget Service."""
    return {
        "expense_id": expense.id,
        "family_id": expense.budget.family_id,
        "title": expense.title,
        "amount": float(expense.amount),
        "category": expense.category or "Загальні",
        "is_planned": int(expense.is_planned or 0),
        "date": expense.date.isoformat() if expense.date else None,
        "username": expense.username,
        "email": email,
    }
