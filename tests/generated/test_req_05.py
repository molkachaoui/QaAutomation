import pytest
from datetime import datetime

@pytest.mark.case("TC-REQ-05-01")
def test_recuperation_livre_existant_par_id(api, make_book):
    """Récupération d'un livre existant par ID"""
    # création du livre
    created = api.post("/books", json=make_book()).json()
    book_id = created["id"]
    # récupération
    resp = api.get(f"/books/{book_id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == book_id
    for field in ("isbn", "title", "author", "total_copies", "available_copies"):
        assert data[field] == created[field]

@pytest.mark.case("TC-REQ-05-02")
def test_erreur_404_id_livre_inexistant(api):
    """Erreur 404 pour un ID de livre inexistant"""
    resp = api.get("/books/999999")
    assert resp.status_code == 404
    assert resp.json() == {"error": "Book not found"}

@pytest.mark.case("TC-REQ-05-03")
def test_liste_livres_triee_par_id_croissant(api, make_book):
    """Liste des livres triée par ID croissant"""
    # créer trois livres
    ids = []
    for _ in range(3):
        created = api.post("/books", json=make_book()).json()
        ids.append(created["id"])
    # récupérer la liste
    resp = api.get("/books")
    assert resp.status_code == 200
    books = resp.json()
    # extraire les ids présents dans la réponse
    returned_ids = [b["id"] for b in books if b["id"] in ids]
    # vérifier l'ordre croissant
    assert returned_ids == sorted(returned_ids)

@pytest.mark.case("TC-REQ-05-04")
def test_recherche_partielle_insensible_casse_titre(api, make_book):
    """Recherche partielle insensible à la casse sur le titre"""
    book = make_book(title="Le Petit Prince")
    created = api.post("/books", json=book).json()
    resp = api.get("/books", params={"q": "petit"})
    assert resp.status_code == 200
    results = resp.json()
    assert any(b["id"] == created["id"] for b in results)

@pytest.mark.case("TC-REQ-05-05")
def test_recherche_partielle_insensible_casse_auteur(api, make_book):
    """Recherche partielle insensible à la casse sur l'auteur"""
    book = make_book(author="Jules Verne")
    created = api.post("/books", json=book).json()
    resp = api.get("/books", params={"q": "VERNE"})
    assert resp.status_code == 200
    results = resp.json()
    assert any(b["id"] == created["id"] for b in results)

@pytest.mark.case("TC-REQ-05-06")
def test_filtrage_livres_disponibles_seulement(api, make_book, make_member):
    """Filtrage des livres disponibles uniquement (boundary)"""
    # livre A avec une copie disponible
    book_a = make_book(total_copies=1)
    created_a = api.post("/books", json=book_a).json()
    # livre B avec une copie mais sera emprunté pour rendre disponible_copies = 0
    book_b = make_book(total_copies=1)
    created_b = api.post("/books", json=book_b).json()
    # créer un membre
    member = api.post("/members", json=make_member()).json()
    # créer un prêt pour le livre B afin d'épuiser ses copies
    loan_payload = {
        "book_id": created_b["id"],
        "member_id": member["id"],
        "borrowed_at": datetime.utcnow().strftime("%Y-%m-%d")
    }
    api.post("/loans", json=loan_payload)
    # requête filtrée
    resp = api.get("/books", params={"available": "true"})
    assert resp.status_code == 200
    results = resp.json()
    ids = [b["id"] for b in results]
    assert created_a["id"] in ids
    assert created_b["id"] not in ids
