import pytest

@pytest.mark.case("TC-REQ-02-01")
def test_creation_valide_avec_espaces_a_trim(api, unique_isbn):
    """Création valide d'un livre avec espaces à trim"""
    payload = {
        "isbn": unique_isbn(),
        "title": "  Le Petit Prince  ",
        "author": "  Antoine de Saint-Exupéry  ",
        "total_copies": 5,
    }
    response = api.post("/books", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert "id" in data
    assert data["isbn"] == payload["isbn"]
    assert data["title"] == "Le Petit Prince"
    assert data["author"] == "Antoine de Saint-Exupéry"
    assert data["total_copies"] == 5
    assert data["available_copies"] == 5


@pytest.mark.case("TC-REQ-02-02")
def test_titre_manquant(api, unique_isbn):
    """Titre manquant"""
    payload = {
        "isbn": unique_isbn(),
        "author": "Victor Hugo",
        "total_copies": 3,
    }
    response = api.post("/books", json=payload)
    assert response.status_code == 400
    assert "error" in response.json()


@pytest.mark.case("TC-REQ-02-03")
def test_auteur_vide(api, unique_isbn):
    """Auteur vide"""
    payload = {
        "isbn": unique_isbn(),
        "title": "Les Misérables",
        "author": "",
        "total_copies": 2,
    }
    response = api.post("/books", json=payload)
    assert response.status_code == 400
    assert "error" in response.json()


@pytest.mark.case("TC-REQ-02-04")
def test_titre_uniquement_espaces(api, unique_isbn):
    """Titre composé uniquement d'espaces"""
    payload = {
        "isbn": unique_isbn(),
        "title": "   ",
        "author": "Jules Verne",
        "total_copies": 4,
    }
    response = api.post("/books", json=payload)
    assert response.status_code == 400
    assert "error" in response.json()


@pytest.mark.case("TC-REQ-02-05")
def test_longues_chaines_exactes_200(api, unique_isbn):
    """Longue chaîne exacte de 200 caractères pour title et author"""
    title = "A" * 200
    author = "B" * 200
    payload = {
        "isbn": unique_isbn(),
        "title": title,
        "author": author,
        "total_copies": 50,
    }
    response = api.post("/books", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["title"] == title
    assert data["author"] == author
    assert data["total_copies"] == 50
    assert data["available_copies"] == 50


@pytest.mark.case("TC-REQ-02-06")
def test_titre_depassant_200(api, unique_isbn):
    """Titre dépassant 200 caractères"""
    payload = {
        "isbn": unique_isbn(),
        "title": "C" * 201,
        "author": "Auteur valide",
        "total_copies": 1,
    }
    response = api.post("/books", json=payload)
    assert response.status_code == 400
    assert "error" in response.json()


@pytest.mark.case("TC-REQ-02-07")
def test_corps_non_json(api, unique_isbn):
    """Corps non JSON"""
    raw_body = "isbn=1234567890123&title=Test&author=Test&total_copies=1"
    headers = {"Content-Type": "text/plain"}
    response = api.post("/books", data=raw_body, headers=headers)
    assert response.status_code == 400
    assert "error" in response.json()
