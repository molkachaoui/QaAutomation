"""Tests générés à partir de cases/REQ-09.json (jeu de référence relu)."""
import pytest


@pytest.mark.case("TC-REQ-09-01")
def test_no_copy_available(api, make_book, make_member):
    """Emprunt refusé quand aucun exemplaire n'est disponible."""
    book = make_book(total_copies=1)
    first, second = make_member(), make_member()
    assert api.post("/loans", json={"book_id": book["id"], "member_id": first["id"]}).status_code == 201
    resp = api.post("/loans", json={"book_id": book["id"], "member_id": second["id"]})
    assert resp.status_code == 409
    assert "exemplaire" in resp.json()["error"]


@pytest.mark.case("TC-REQ-09-02")
def test_borrow_again_after_return(api, make_book, make_member):
    """Emprunt possible après retour d'un exemplaire."""
    book = make_book(total_copies=1)
    first, second = make_member(), make_member()
    loan = api.post("/loans", json={"book_id": book["id"], "member_id": first["id"]}).json()
    assert api.post(f"/loans/{loan['id']}/return", json={}).status_code == 200
    resp = api.post("/loans", json={"book_id": book["id"], "member_id": second["id"]})
    assert resp.status_code == 201
