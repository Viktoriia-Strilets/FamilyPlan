# familyplan_common

Спільний пакет для сервісів. Підключається через `PYTHONPATH` (локально — `pytest.ini`,
у Docker — `ENV PYTHONPATH=/common`). Залежності: `fastapi`, `sqlalchemy`, `python-jose`, `pika`.
