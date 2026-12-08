import pytest
from datetime import datetime, timedelta


@pytest.mark.case("TC-REQ-04-01")
def test_creation_livre_total_copies_limite_basse(api, unique_isbn):
    """Création d'un livre avec total_copies à la limite basse (1)"""
    payload = {
        "isbn": unique_isbn(),
        "title": "Livre min",
        "author": "Auteur",
        "total_copies": 1,
    }
    resp = api.post("/books", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["total_copies"] == 1
    assert data["available_copies"] == 1
    for field in ("id", "isbn", "title", "author"):
        assert field in data


@pytest.mark.case("TC-REQ-04-02")
def test_creation_livre_total_copies_limite_haute(api, unique_isbn):
    """Création d'un livre avec total_copies à la limite haute (50)"""
    payload = {
        "isbn": unique_isbn(),
        "title": "Livre max",
        "author": "Auteur",
        "total_copies": 50,
    }
    resp = api.post("/books", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["total_copies"] == 50
    assert data["available_copies"] == 50
    for field in ("id", "isbn", "title", "author"):
        assert field in data


@pytest.mark.case("TC-REQ-04-03")
def test_creation_livre_total_copies_valide(api, unique_isbn):
    """Création d'un livre avec total_copies valide (25)"""
    payload = {
        "isbn": unique_isbn(),
        "title": "Livre normal",
        "author": "Auteur",
        "total_copies": 25,
    }
    resp = api.post("/books", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["total_copies"] == 25
    assert data["available_copies"] == 25
    for field in ("id", "isbn", "title", "author"):
        assert field in data


@pytest.mark.case("TC-REQ-04-04")
def test_echec_creation_total_copies_zero(api, unique_isbn):
    """Échec de création avec total_copies = 0"""
    payload = {
        "isbn": unique_isbn(),
        "title": "Invalid",
        "author": "Auteur",
        "total_copies": 0,
    }
    resp = api.post("/books", json=payload)
    assert resp.status_code == 400
    assert resp.json() == {"error": "total_copies must be between 1 and 50"}


@pytest.mark.case("TC-REQ-04-05")
def test_echec_creation_total_copies_cinquante_un(api, unique_isbn):
    """Échec de création avec total_copies = 51"""
    payload = {
        "isbn": unique_isbn(),
        "title": "Invalid",
        "author": "Auteur",
        "total_copies": 51,
    }
    resp = api.post("/books", json=payload)
    assert resp.status_code == 400
    assert resp.json() == {"error": "total_copies must be between 1 and 50"}


@pytest.mark.case("TC-REQ-04-06")
def test_reduction_total_copies_en_dessous_des_prets_actifs(api, make_book, make_member):
    """Réduction de total_copies en dessous des prêts actifs (409)"""
    # créer le livre avec 5 exemplaires
    book_payload = {
        "isbn": api.client.session.get("/unique_isbn") if hasattr(api, "client") else None,
        "title": "Livre avec prêts",
        "author": "Auteur",
        "total_copies": 5,
    }
    # Utiliser la fixture make_book pour garantir unicité
    book = make_book(isbn=book_payload["isbn"], total_copies=5)
    book_id = book["id"]

    # créer un membre
    member = make_member()
    member_id = member["id"]

    # créer 3 prêts actifs
    for _ in range(3):
        loan_payload = {
            "book_id": book_id,
            "member_id": member_id,
            "borrowed_at": (datetime.utcnow() - timedelta(days=1)).strftime("%Y-%m-%d"),
        }
        loan_resp = api.post("/loans", json=loan_payload)
        assert loan_resp.status_code == 201

    # tenter de réduire total_copies à 2
    resp = api.put(f"/books/{book_id}", json={"total_copies": 2})
    assert resp.status_code == 409
    assert resp.json() == {"error": "cannot reduce total_copies below active loans"}


@pytest.mark.case("TC-REQ-04-07")
def test_mise_a_jour_total_copies_non_entier(api, make_book):
    """Échec de mise à jour avec total_copies non entier (chaîne)"""
    # créer un livre avec 10 exemplaires
    book = make_book(total_copies=10)
    book_id = book["id"]

    # mettre à jour avec une chaîne
    resp = api.put(f"/books/{book_id}", json={"total_copies": "10"})
    assert resp.status_code == 400
    assert resp.json() == {"error": "total_copies must be an integer"}
