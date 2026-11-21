"""Tests générés à partir de cases/REQ-08.json (jeu de référence relu)."""
import pytest


@pytest.mark.case("TC-REQ-08-01")
def test_valid_loan_due_in_14_days(api, make_book, make_member):
    """Emprunt valide avec date d'échéance à J+14."""
    book, member = make_book(), make_member()
    resp = api.post("/loans", json={"book_id": book["id"], "member_id": member["id"],
                                    "borrowed_at": "2026-01-10"})
    assert resp.status_code == 201
    loan = resp.json()
    assert loan["borrowed_at"] == "2026-01-10"
    assert loan["due_at"] == "2026-01-24"
    assert loan["returned_at"] is None
    assert loan["late_fee"] == 0


@pytest.mark.case("TC-REQ-08-02")
def test_loan_updates_counters(api, make_book, make_member):
    """L'emprunt met à jour les compteurs."""
    book, member = make_book(total_copies=2), make_member()
    assert api.post("/loans", json={"book_id": book["id"], "member_id": member["id"]}).status_code == 201
    assert api.get(f"/books/{book['id']}").json()["available_copies"] == 1
    assert api.get(f"/members/{member['id']}").json()["active_loans"] == 1


@pytest.mark.case("TC-REQ-08-03")
def test_non_integer_ids_rejected(api, make_book, make_member):
    """Identifiants non entiers refusés."""
    book, member = make_book(), make_member()
    assert api.post("/loans", json={"book_id": str(book["id"]), "member_id": member["id"]}).status_code == 400
    assert api.post("/loans", json={"book_id": book["id"]}).status_code == 400


@pytest.mark.case("TC-REQ-08-04")
def test_invalid_borrow_date_rejected(api, make_book, make_member):
    """Date d'emprunt invalide refusée."""
    book, member = make_book(), make_member()
    resp = api.post("/loans", json={"book_id": book["id"], "member_id": member["id"],
                                    "borrowed_at": "10/01/2026"})
    assert resp.status_code == 400
    assert "borrowed_at" in resp.json()["error"]


@pytest.mark.case("TC-REQ-08-05")
def test_unknown_book_or_member(api, make_book, make_member):
    """Livre ou membre inexistant."""
    book, member = make_book(), make_member()
    assert api.post("/loans", json={"book_id": 999999999, "member_id": member["id"]}).status_code == 404
    assert api.post("/loans", json={"book_id": book["id"], "member_id": 999999999}).status_code == 404
