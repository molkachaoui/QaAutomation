"""Tests générés à partir de cases/REQ-02.json (jeu de référence relu)."""
import pytest


def _payload(unique_isbn, **overrides):
    data = {"isbn": unique_isbn(), "title": "Dune", "author": "Frank Herbert", "total_copies": 3}
    data.update(overrides)
    return data


@pytest.mark.case("TC-REQ-02-01")
def test_create_valid_book(api, unique_isbn):
    """Créer un livre valide."""
    payload = _payload(unique_isbn)
    resp = api.post("/books", json=payload)
    assert resp.status_code == 201
    body = resp.json()
    assert isinstance(body["id"], int)
    for key in ("isbn", "title", "author", "total_copies"):
        assert body[key] == payload[key]


@pytest.mark.case("TC-REQ-02-02")
def test_available_equals_total_on_creation(api, unique_isbn):
    """available_copies égal à total_copies à la création."""
    resp = api.post("/books", json=_payload(unique_isbn, total_copies=4))
    assert resp.status_code == 201
    assert resp.json()["available_copies"] == 4


@pytest.mark.case("TC-REQ-02-03")
def test_title_and_author_are_trimmed(api, unique_isbn):
    """Les espaces autour du titre et de l'auteur sont supprimés."""
    resp = api.post("/books", json=_payload(unique_isbn, title="  Dune  ", author=" Frank Herbert "))
    assert resp.status_code == 201
    assert resp.json()["title"] == "Dune"
    assert resp.json()["author"] == "Frank Herbert"


@pytest.mark.case("TC-REQ-02-04")
@pytest.mark.parametrize("title", [None, "", "   "])
def test_missing_or_blank_title_rejected(api, unique_isbn, title):
    """Titre manquant, vide ou blanc refusé."""
    payload = _payload(unique_isbn, title=title)
    if title is None:
        payload.pop("title")
    resp = api.post("/books", json=payload)
    assert resp.status_code == 400
    assert "title" in resp.json()["error"]


@pytest.mark.case("TC-REQ-02-05")
def test_missing_author_rejected(api, unique_isbn):
    """Auteur manquant refusé."""
    payload = _payload(unique_isbn)
    payload.pop("author")
    resp = api.post("/books", json=payload)
    assert resp.status_code == 400
    assert "author" in resp.json()["error"]


@pytest.mark.case("TC-REQ-02-06")
def test_title_length_boundary(api, unique_isbn):
    """Titre de 200 caractères accepté, 201 refusé."""
    assert api.post("/books", json=_payload(unique_isbn, title="a" * 200)).status_code == 201
    assert api.post("/books", json=_payload(unique_isbn, title="a" * 201)).status_code == 400


@pytest.mark.case("TC-REQ-02-07")
def test_non_json_body_rejected(api):
    """Corps non JSON refusé."""
    resp = api.post("/books", data="abc", headers={"Content-Type": "text/plain"})
    assert resp.status_code == 400
