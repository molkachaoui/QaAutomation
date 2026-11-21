"""Tests générés à partir de cases/REQ-11.json (jeu de référence relu)."""
import pytest


def _loan(api, make_book, make_member, borrowed_at="2026-01-01"):
    book, member = make_book(), make_member()
    resp = api.post("/loans", json={"book_id": book["id"], "member_id": member["id"],
                                    "borrowed_at": borrowed_at})
    assert resp.status_code == 201
    return resp.json()


def _return(api, loan, returned_at):
    return api.post(f"/loans/{loan['id']}/return", json={"returned_at": returned_at})


@pytest.mark.case("TC-REQ-11-01")
def test_return_on_due_date_no_fee(api, make_book, make_member):
    """Retour à la date d'échéance sans pénalité."""
    loan = _loan(api, make_book, make_member)
    resp = _return(api, loan, "2026-01-15")
    assert resp.status_code == 200
    assert resp.json()["late_fee"] == 0
    assert resp.json()["returned_at"] == "2026-01-15"


@pytest.mark.case("TC-REQ-11-02")
def test_one_day_late(api, make_book, make_member):
    """Retour avec 1 jour de retard."""
    loan = _loan(api, make_book, make_member)
    resp = _return(api, loan, "2026-01-16")
    assert resp.status_code == 200
    assert resp.json()["late_fee"] == 0.5


@pytest.mark.case("TC-REQ-11-03")
def test_ten_days_late_added_to_member(api, make_book, make_member):
    """Retour avec 10 jours de retard."""
    loan = _loan(api, make_book, make_member)
    resp = _return(api, loan, "2026-01-25")
    assert resp.status_code == 200
    assert resp.json()["late_fee"] == 5.0
    assert api.get(f"/members/{loan['member_id']}").json()["fees_due"] == 5.0


@pytest.mark.case("TC-REQ-11-04")
def test_fee_capped_at_20(api, make_book, make_member):
    """Pénalité plafonnée à 20 €."""
    loan = _loan(api, make_book, make_member)
    resp = _return(api, loan, "2026-03-16")
    assert resp.status_code == 200
    assert resp.json()["late_fee"] == 20.0


@pytest.mark.case("TC-REQ-11-05")
def test_double_return_rejected(api, make_book, make_member):
    """Double retour refusé."""
    loan = _loan(api, make_book, make_member)
    assert _return(api, loan, "2026-01-05").status_code == 200
    assert _return(api, loan, "2026-01-06").status_code == 409


@pytest.mark.case("TC-REQ-11-06")
def test_return_unknown_loan(api):
    """Retour d'un emprunt inexistant."""
    assert api.post("/loans/999999999/return", json={}).status_code == 404


@pytest.mark.case("TC-REQ-11-07")
def test_return_before_borrow_rejected(api, make_book, make_member):
    """Date de retour antérieure à la date d'emprunt."""
    loan = _loan(api, make_book, make_member, borrowed_at="2026-01-10")
    resp = _return(api, loan, "2026-01-09")
    assert resp.status_code == 400
    assert api.get(f"/loans/{loan['id']}").json()["returned_at"] is None
