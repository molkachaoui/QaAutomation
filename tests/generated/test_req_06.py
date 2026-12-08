"""Tests générés à partir de cases/REQ-06.json (jeu de référence relu)."""
import pytest


@pytest.mark.case("TC-REQ-06-01")
def test_partial_update(api, make_book):
    """Mise à jour partielle d'un livre."""
    book = make_book()
    resp = api.put(f"/books/{book['id']}", json={"title": "Nouveau titre"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["title"] == "Nouveau titre"
    assert body["author"] == book["author"]
    assert body["isbn"] == book["isbn"]


@pytest.mark.case("TC-REQ-06-02")
def test_update_without_fields_rejected(api, make_book):
    """Mise à jour sans champ refusée."""
    book = make_book()
    assert api.put(f"/books/{book['id']}", json={}).status_code == 400


@pytest.mark.case("TC-REQ-06-03")
def test_update_or_delete_unknown_book(api):
    """Modifier ou supprimer un livre inexistant."""
    assert api.put("/books/999999999", json={"title": "X"}).status_code == 404
    assert api.delete("/books/999999999").status_code == 404


@pytest.mark.case("TC-REQ-06-04")
def test_delete_book_without_loan(api, make_book):
    """Supprimer un livre sans emprunt en cours."""
    book = make_book()
    assert api.delete(f"/books/{book['id']}").status_code == 204
    assert api.get(f"/books/{book['id']}").status_code == 404


@pytest.mark.case("TC-REQ-06-05")
def test_delete_borrowed_book_rejected(api, make_book, make_member):
    """Supprimer un livre emprunté refusé."""
    book = make_book(total_copies=2)
    member = make_member()
    assert api.post("/loans", json={"book_id": book["id"], "member_id": member["id"]}).status_code == 201
    assert api.delete(f"/books/{book['id']}").status_code == 409
    assert api.get(f"/books/{book['id']}").status_code == 200
