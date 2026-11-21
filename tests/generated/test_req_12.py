"""Tests générés à partir de cases/REQ-12.json (jeu de référence relu)."""
import pytest


def _member_with_fees(api, make_book, make_member, days_late):
    """Crée un membre et lui inflige une pénalité de 0,50 € par jour de retard."""
    from datetime import date, timedelta

    member, book = make_member(), make_book()
    loan = api.post("/loans", json={"book_id": book["id"], "member_id": member["id"],
                                    "borrowed_at": "2026-01-01"}).json()
    returned = date(2026, 1, 15) + timedelta(days=days_late)
    resp = api.post(f"/loans/{loan['id']}/return", json={"returned_at": returned.isoformat()})
    assert resp.status_code == 200
    return member


def _borrow(api, make_book, member):
    return api.post("/loans", json={"book_id": make_book()["id"], "member_id": member["id"]})


@pytest.mark.case("TC-REQ-12-01")
def test_borrow_blocked_above_10(api, make_book, make_member):
    """Emprunt refusé au-delà de 10 € de pénalités."""
    member = _member_with_fees(api, make_book, make_member, days_late=21)  # 10,50 €
    assert api.get(f"/members/{member['id']}").json()["fees_due"] == 10.5
    resp = _borrow(api, make_book, member)
    assert resp.status_code == 409
    assert "10" in resp.json()["error"]


@pytest.mark.case("TC-REQ-12-02")
def test_borrow_allowed_at_exactly_10(api, make_book, make_member):
    """Emprunt autorisé avec exactement 10 € de pénalités."""
    member = _member_with_fees(api, make_book, make_member, days_late=20)  # 10,00 €
    assert api.get(f"/members/{member['id']}").json()["fees_due"] == 10.0
    assert _borrow(api, make_book, member).status_code == 201


@pytest.mark.case("TC-REQ-12-03")
def test_partial_payment(api, make_book, make_member):
    """Paiement partiel des pénalités."""
    member = _member_with_fees(api, make_book, make_member, days_late=10)  # 5,00 €
    resp = api.post(f"/members/{member['id']}/payments", json={"amount": 2})
    assert resp.status_code == 200
    assert resp.json()["fees_due"] == 3.0


@pytest.mark.case("TC-REQ-12-04")
@pytest.mark.parametrize("amount", [0, -1, "abc", 6])
def test_invalid_payment_amounts(api, make_book, make_member, amount):
    """Montants de paiement invalides."""
    member = _member_with_fees(api, make_book, make_member, days_late=10)  # 5,00 €
    resp = api.post(f"/members/{member['id']}/payments", json={"amount": amount})
    assert resp.status_code == 400
    assert api.get(f"/members/{member['id']}").json()["fees_due"] == 5.0


@pytest.mark.case("TC-REQ-12-05")
def test_borrow_again_after_payment(api, make_book, make_member):
    """Emprunt de nouveau possible après paiement."""
    member = _member_with_fees(api, make_book, make_member, days_late=21)  # 10,50 €
    resp = api.post(f"/members/{member['id']}/payments", json={"amount": 0.5})
    assert resp.status_code == 200
    assert resp.json()["fees_due"] == 10.0
    assert _borrow(api, make_book, member).status_code == 201
