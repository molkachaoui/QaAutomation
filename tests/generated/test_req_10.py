"""Tests générés à partir de cases/REQ-10.json (jeu de référence relu)."""
import pytest


def _borrow(api, book, member):
    return api.post("/loans", json={"book_id": book["id"], "member_id": member["id"]})


@pytest.mark.case("TC-REQ-10-01")
def test_third_loan_accepted(api, make_book, make_member):
    """Le 3e emprunt est accepté."""
    member = make_member()
    for _ in range(2):
        assert _borrow(api, make_book(), member).status_code == 201
    assert _borrow(api, make_book(), member).status_code == 201
    assert api.get(f"/members/{member['id']}").json()["active_loans"] == 3


@pytest.mark.case("TC-REQ-10-02")
def test_fourth_loan_rejected(api, make_book, make_member):
    """Le 4e emprunt est refusé."""
    member = make_member()
    for _ in range(3):
        assert _borrow(api, make_book(), member).status_code == 201
    resp = _borrow(api, make_book(), member)
    assert resp.status_code == 409
    assert "3" in resp.json()["error"]


@pytest.mark.case("TC-REQ-10-03")
def test_borrow_after_return(api, make_book, make_member):
    """Emprunt possible après un retour."""
    member = make_member()
    loans = [_borrow(api, make_book(), member).json() for _ in range(3)]
    assert api.post(f"/loans/{loans[0]['id']}/return", json={}).status_code == 200
    assert _borrow(api, make_book(), member).status_code == 201
