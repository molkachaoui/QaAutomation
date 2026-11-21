"""Tests générés à partir de cases/REQ-04.json (jeu de référence relu)."""
import pytest


def _payload(unique_isbn, copies):
    return {"isbn": unique_isbn(), "title": "Germinal", "author": "Émile Zola",
            "total_copies": copies}


@pytest.mark.case("TC-REQ-04-01")
@pytest.mark.parametrize("copies", [1, 50])
def test_copies_boundaries_accepted(api, unique_isbn, copies):
    """Valeurs limites 1 et 50 acceptées."""
    resp = api.post("/books", json=_payload(unique_isbn, copies))
    assert resp.status_code == 201
    assert resp.json()["total_copies"] == copies


@pytest.mark.case("TC-REQ-04-02")
@pytest.mark.parametrize("copies", [0, 51])
def test_copies_out_of_range_rejected(api, unique_isbn, copies):
    """Valeurs 0 et 51 refusées."""
    resp = api.post("/books", json=_payload(unique_isbn, copies))
    assert resp.status_code == 400
    assert "total_copies" in resp.json()["error"]


@pytest.mark.case("TC-REQ-04-03")
@pytest.mark.parametrize("copies", [-1, 2.5, "3", True])
def test_copies_invalid_types_rejected(api, unique_isbn, copies):
    """Valeurs négative, décimale, chaîne, booléen refusées."""
    assert api.post("/books", json=_payload(unique_isbn, copies)).status_code == 400


@pytest.mark.case("TC-REQ-04-04")
def test_reduce_copies_below_active_loans_rejected(api, make_book, make_member):
    """Réduire total_copies sous le nombre d'emprunts en cours refusé."""
    book = make_book(total_copies=2)
    for _ in range(2):
        member = make_member()
        assert api.post("/loans", json={"book_id": book["id"], "member_id": member["id"]}).status_code == 201
    resp = api.put(f"/books/{book['id']}", json={"total_copies": 1})
    assert resp.status_code == 409
    assert api.get(f"/books/{book['id']}").json()["total_copies"] == 2


@pytest.mark.case("TC-REQ-04-05")
def test_reduce_copies_to_active_loans_accepted(api, make_book, make_member):
    """Réduire total_copies au nombre d'emprunts en cours accepté."""
    book = make_book(total_copies=3)
    member = make_member()
    assert api.post("/loans", json={"book_id": book["id"], "member_id": member["id"]}).status_code == 201
    resp = api.put(f"/books/{book['id']}", json={"total_copies": 1})
    assert resp.status_code == 200
    assert resp.json()["total_copies"] == 1
    assert resp.json()["available_copies"] == 0
