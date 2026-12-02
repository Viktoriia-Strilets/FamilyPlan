
import logging
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.auth import get_current_user, verify_internal_api_key
from app import models, schemas
from app.services.item_service import get_family_item
from app.messaging.publisher import (
    publish_purchase_completed,
    publish_purchase_updated,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Shopping Items"])


@router.post(
    "/internal/items/from-budget",
    response_model=schemas.ShoppingItemResponse,
    status_code=status.HTTP_201_CREATED
)
def create_item_from_budget(
    item_data: schemas.BudgetPurchaseCreate,
    db: Session = Depends(get_db),
    _: bool = Depends(verify_internal_api_key)
):
    # Перевіряємо, чи не створювали цей товар раніше.
    existing_item = (
        db.query(models.ShoppingItemModel)
        .filter(
            models.ShoppingItemModel.source_expense_id
            == item_data.expense_id
        )
        .first()
    )

    if existing_item:
        if existing_item.family_id != item_data.family_id:
            raise HTTPException(
                status_code=409,
                detail="Бюджетний план уже пов'язаний з іншою родиною"
            )

        return existing_item

    db_item = models.ShoppingItemModel(
        family_id=item_data.family_id,
        source_expense_id=item_data.expense_id,
        created_by=item_data.username,
        created_by_email=item_data.email,
        name=item_data.title.strip(),
        quantity=item_data.quantity,
        category=item_data.category,
        estimated_price=item_data.amount,
        planned_date=item_data.planned_date,
        is_purchased=False
    )

    db.add(db_item)

    try:
        db.commit()
        db.refresh(db_item)
    except Exception:
        db.rollback()

        # Захист від повторного запиту, який міг надійти
        # одночасно з іншим запитом для того самого плану.
        existing_item = (
            db.query(models.ShoppingItemModel)
            .filter(
                models.ShoppingItemModel.source_expense_id
                == item_data.expense_id
            )
            .first()
        )

        if existing_item and existing_item.family_id == item_data.family_id:
            return existing_item

        raise HTTPException(
            status_code=500,
            detail="Не вдалося додати товар зі спланованого бюджету"
        )

    return db_item

@router.get(
    "/items",
    response_model=List[schemas.ShoppingItemResponse]
)
def get_items(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    return (
        db.query(models.ShoppingItemModel)
        .filter(
            models.ShoppingItemModel.family_id
            == current_user["family_id"]
        )
        .order_by(
            models.ShoppingItemModel.is_purchased.asc(),
            models.ShoppingItemModel.created_at.desc()
        )
        .all()
    )


@router.post(
    "/items",
    response_model=schemas.ShoppingItemResponse,
    status_code=status.HTTP_201_CREATED
)
def create_item(
    item: schemas.ShoppingItemCreate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    username = current_user.get("username")

    if not username:
        raise HTTPException(
            status_code=401,
            detail="У токені відсутнє ім'я користувача. Повторно авторизуйтеся."
        )

    db_item = models.ShoppingItemModel(
        family_id=current_user["family_id"],
        created_by=username,
        created_by_email=current_user.get("email"),
        name=item.name.strip(),
        quantity=item.quantity,
        category=item.category,
        estimated_price=item.estimated_price,
        planned_date=item.planned_date,
        is_purchased=False
    )

    db.add(db_item)
    db.commit()
    db.refresh(db_item)

    return db_item


@router.put(
    "/items/{item_id}",
    response_model=schemas.ShoppingItemResponse
)
def update_item(
    item_id: int,
    item_update: schemas.ShoppingItemUpdate,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    item = get_family_item(
        item_id,
        current_user["family_id"],
        db
    )
    if item.source_expense_id is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                "Цей товар пов'язаний із запланованою витратою Budget. "
                "Редагуйте його через розділ бюджету."
            )
        )

    update_data = item_update.model_dump(exclude_unset=True)

    if "name" in update_data and update_data["name"] is not None:
        update_data["name"] = update_data["name"].strip()

    for field, value in update_data.items():
        setattr(item, field, value)

    db.commit()
    db.refresh(item)

    return item


@router.patch(
    "/items/{item_id}/buy",
    response_model=schemas.ShoppingItemResponse
)
async def mark_item_as_purchased(
    item_id: int,
    purchase: schemas.PurchaseUpdate = None,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    item = get_family_item(item_id, current_user["family_id"], db)
    if item.is_purchased:
        raise HTTPException(status_code=400, detail="Товар уже позначений як придбаний")

    actual_price = purchase.actual_price if purchase is not None else None
    budget_amount = actual_price if actual_price is not None else item.estimated_price
    if budget_amount is not None and budget_amount <= 0:
        raise HTTPException(status_code=400, detail="Фактична ціна повинна бути більшою за нуль")
    if item.source_expense_id is not None and budget_amount is None:
        raise HTTPException(status_code=400, detail="Для завершення запланованої витрати потрібна фактична або орієнтовна ціна")

    purchase_date = (
        purchase.purchase_date
        if purchase is not None and purchase.purchase_date is not None
        else datetime.now(timezone.utc)
    )

    # Якщо дата прийшла без часового поясу,
    # трактуємо її як UTC.
    if purchase_date.tzinfo is None:
        purchase_date = purchase_date.replace(tzinfo=timezone.utc)
    else:
        purchase_date = purchase_date.astimezone(timezone.utc)
    item.is_purchased = True
    item.purchased_at = purchase_date
    item.actual_price = actual_price

    try:
        db.commit()
        db.refresh(item)
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail="Не вдалося зберегти покупку")

    # Budget receives the purchase asynchronously; no direct HTTP dependency.
    if budget_amount is not None:
        published = publish_purchase_completed(item, current_user, budget_amount, purchase_date)
        if not published:
            # The Shopping record remains authoritative; surface that Budget sync is pending.
            logger = __import__("logging").getLogger(__name__)
            logger.error("Purchase %s saved but event could not be published", item.id)

    return item

@router.patch(
    "/items/{item_id}/purchase",
    response_model=schemas.ShoppingItemResponse
)
def edit_purchased_item(
    item_id: int,
    purchase_update: schemas.PurchaseEdit,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    item = get_family_item(
        item_id,
        current_user["family_id"],
        db
    )

    if not item.is_purchased:
        raise HTTPException(
            status_code=400,
            detail="Редагувати можна лише вже придбані товари"
        )

    update_data = purchase_update.model_dump(exclude_unset=True)

    if not update_data:
        raise HTTPException(
            status_code=400,
            detail="Необхідно вказати хоча б одне поле для редагування"
        )

    if "category" in update_data:
        category = update_data["category"]

        if category is not None:
            category = category.strip()

            if not category:
                raise HTTPException(
                    status_code=422,
                    detail="Категорія не може бути порожньою"
                )

            update_data["category"] = category

    for field, value in update_data.items():
        if field == "purchase_date":
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            else:
                value = value.astimezone(timezone.utc)

            item.purchased_at = value

        elif field == "actual_price":
            item.actual_price = value

        elif field == "category":
            item.category = value

    try:
        db.commit()
        db.refresh(item)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Не вдалося оновити дані покупки"
        )

    # Для Budget використовуємо фактичну суму.
    # Якщо її немає — орієнтовну суму зі списку покупок.
    budget_amount = (
        item.actual_price
        if item.actual_price is not None
        else item.estimated_price
    )

    if budget_amount is not None:
        purchase_date = item.purchased_at or datetime.now(timezone.utc)

        published = publish_purchase_updated(
            item,
            current_user,
            budget_amount,
            purchase_date
        )

        if not published:
            logger.error(
                "Purchase %s was updated in Shopping, "
                "but the update event could not be published",
                item.id
            )

    return item

@router.get(
    "/history",
    response_model=List[schemas.ShoppingItemResponse]
)
def get_purchase_history(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    return (
        db.query(models.ShoppingItemModel)
        .filter(
            models.ShoppingItemModel.family_id
            == current_user["family_id"],
            models.ShoppingItemModel.is_purchased.is_(True)
        )
        .order_by(
            models.ShoppingItemModel.purchased_at.desc()
        )
        .all()
    )


@router.delete("/items/{item_id}")
def delete_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    item = get_family_item(
        item_id,
        current_user["family_id"],
        db
    )
    if item.source_expense_id is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                "Цей товар пов'язаний із запланованою витратою Budget. "
                "Видаліть відповідний план у розділі бюджету."
            )
        )

    db.delete(item)
    db.commit()

    return {
        "message": f"Товар з ID {item_id} успішно видалено"
    }
