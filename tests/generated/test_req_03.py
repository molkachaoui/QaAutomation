"""Tests générés à partir de cases/REQ-03.json (jeu de référence relu)."""
import pytest


def _payload(isbn):
    return {"isbn": isbn, "title": "Fondation", "author": "Isaac Asimov", "total_copies": 1}


@pytest.mark.case("TC-REQ-03-01")
def test_isbn_13_digits_accepted(api, unique_isbn):
    """ISBN de 13 chiffres accepté."""
    isbn = unique_isbn()
    resp = api.post("/books", json=_payload(isbn))
    assert resp.status_code == 201
    assert resp.json()["isbn"] == isbn


@pytest.mark.case("TC-REQ-03-02")
@pytest.mark.parametrize("isbn", ["978207040850", "97820704085041"])
def test_isbn_wrong_length_rejected(api, isbn):
    """ISBN de 12 ou 14 chiffres refusé."""
    resp = api.post("/books", json=_payload(isbn))
    assert resp.status_code == 400
    assert "isbn" in resp.json()["error"]


@pytest.mark.case("TC-REQ-03-03")
@pytest.mark.parametrize("isbn", ["978-2-07-04", "97820704085AB"])
def test_isbn_non_digits_rejected(api, isbn):
    """ISBN contenant des lettres ou tirets refusé."""
    assert api.post("/books", json=_payload(isbn)).status_code == 400


@pytest.mark.case("TC-REQ-03-04")
def test_isbn_as_number_rejected(api):
    """ISBN fourni comme nombre JSON refusé."""
    assert api.post("/books", json=_payload(9782070408504)).status_code == 400


@pytest.mark.case("TC-REQ-03-05")
def test_duplicate_isbn_on_create(api, make_book):
    """ISBN dupliqué à la création."""
    book = make_book()
    resp = api.post("/books", json=_payload(book["isbn"]))
    assert resp.status_code == 409


@pytest.mark.case("TC-REQ-03-06")
def test_duplicate_isbn_on_update(api, make_book):
    """ISBN dupliqué à la modification."""
    first, second = make_book(), make_book()
    resp = api.put(f"/books/{second['id']}", json={"isbn": first["isbn"]})
    assert resp.status_code == 409
    assert api.get(f"/books/{second['id']}").json()["isbn"] == second["isbn"]
