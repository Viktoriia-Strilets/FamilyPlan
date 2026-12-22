
from app.models import ExpenseReportModel


def test_get_reports_empty(client, auth_headers):
    response = client.get(
        "/reports/",
        headers=auth_headers()
    )

    assert response.status_code == 200
    assert response.json() == []


def test_get_reports_only_current_family(client, db, auth_headers):
    db.add_all([
        ExpenseReportModel(
            family_id=1,
            period="2026-06",
            total_spent=3000
        ),
        ExpenseReportModel(
            family_id=2,
            period="2026-06",
            total_spent=7000
        )
    ])
    db.commit()

    response = client.get(
        "/reports/",
        headers=auth_headers(family_id=1)
    )

    assert response.status_code == 200

    reports = response.json()

    assert len(reports) == 1
    assert reports[0]["family_id"] == 1
    assert reports[0]["total_spent"] == 3000


def test_reports_require_authentication(client):
    response = client.get("/reports/")

    assert response.status_code == 403
