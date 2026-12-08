"""Tests générés à partir de cases/REQ-05.json (jeu de référence relu)."""
import pytest


@pytest.mark.case("TC-REQ-05-01")
def test_get_existing_book(api, make_book):
    """Consulter un livre existant."""
    book = make_book()
    resp = api.get(f"/books/{book['id']}")
    assert resp.status_code == 200
    assert resp.json() == book


@pytest.mark.case("TC-REQ-05-02")
def test_get_unknown_book(api):
    """Consulter un livre inexistant."""
    resp = api.get("/books/999999999")
    assert resp.status_code == 404
    assert "error" in resp.json()


@pytest.mark.case("TC-REQ-05-03")
def test_list_books_sorted(api, make_book):
    """Lister les livres triés par id."""
    first, second = make_book(), make_book()
    resp = api.get("/books")
    assert resp.status_code == 200
    ids = [b["id"] for b in resp.json()]
    assert first["id"] in ids and second["id"] in ids
    assert ids == sorted(ids)


@pytest.mark.case("TC-REQ-05-04")
def test_search_by_title_or_author(api, make_book, unique_isbn):
    """Rechercher par titre ou auteur, insensible à la casse."""
    token = unique_isbn()
    book = make_book(title=f"Voyage {token}", author=f"Auteur{token}")
    by_title = api.get("/books", params={"q": f"VOYAGE {token}"}).json()
    by_author = api.get("/books", params={"q": f"auteur{token}"}).json()
    assert [b["id"] for b in by_title] == [book["id"]]
    assert [b["id"] for b in by_author] == [book["id"]]


@pytest.mark.case("TC-REQ-05-05")
def test_filter_available_books(api, make_book, make_member):
    """Filtrer les livres disponibles."""
    borrowed = make_book(total_copies=1)
    free = make_book(total_copies=1)
    member = make_member()
    assert api.post("/loans", json={"book_id": borrowed["id"], "member_id": member["id"]}).status_code == 201
    books = api.get("/books", params={"available": "true"}).json()
    ids = [b["id"] for b in books]
    assert borrowed["id"] not in ids
    assert free["id"] in ids
    assert all(b["available_copies"] > 0 for b in books)
