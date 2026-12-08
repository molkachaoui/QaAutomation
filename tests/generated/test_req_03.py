import pytest

@pytest.mark.case("TC-REQ-03-01")
def test_creation_livre_isbn_valide_13_chiffres(api, unique_isbn):
    """Création d'un livre avec un ISBN valide de 13 chiffres"""
    isbn = "1234567890123"
    payload = {
        "isbn": isbn,
        "title": "Titre",
        "author": "Auteur",
        "total_copies": 5,
    }
    response = api.post("/books", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["isbn"] == isbn
    assert data["title"] == payload["title"]
    assert data["author"] == payload["author"]
    assert data["total_copies"] == payload["total_copies"]
    assert "id" in data
    assert "available_copies" in data


@pytest.mark.case("TC-REQ-03-02")
def test_isbn_12_chiffres_rejete(api):
    """ISBN de 12 chiffres doit être rejeté"""
    payload = {
        "isbn": "123456789012",
        "title": "Titre",
        "author": "Auteur",
        "total_copies": 5,
    }
    response = api.post("/books", json=payload)
    assert response.status_code == 400
    assert response.json() == {"error": "ISBN must be a 13‑digit string"}


@pytest.mark.case("TC-REQ-03-03")
def test_isbn_14_chiffres_rejete(api):
    """ISBN de 14 chiffres doit être rejeté"""
    payload = {
        "isbn": "12345678901234",
        "title": "Titre",
        "author": "Auteur",
        "total_copies": 5,
    }
    response = api.post("/books", json=payload)
    assert response.status_code == 400
    assert response.json() == {"error": "ISBN must be a 13‑digit string"}


@pytest.mark.case("TC-REQ-03-04")
def test_isbn_avec_lettres_rejete(api):
    """ISBN contenant des lettres doit être rejeté"""
    payload = {
        "isbn": "12345ABC9012",
        "title": "Titre",
        "author": "Auteur",
        "total_copies": 5,
    }
    response = api.post("/books", json=payload)
    assert response.status_code == 400
    assert response.json() == {"error": "ISBN must be a 13‑digit string"}


@pytest.mark.case("TC-REQ-03-05")
def test_creation_livre_isbn_deja_utilise_renvoie_409(api, make_book):
    """Création d'un livre avec un ISBN déjà utilisé doit renvoyer 409"""
    existing_isbn = "9876543210123"
    # créer le livre existant
    make_book(isbn=existing_isbn)
    payload = {
        "isbn": existing_isbn,
        "title": "Nouveau titre",
        "author": "Nouvel auteur",
        "total_copies": 3,
    }
    response = api.post("/books", json=payload)
    assert response.status_code == 409
    assert response.json() == {"error": "ISBN already exists"}


@pytest.mark.case("TC-REQ-03-06")
def test_mise_a_jour_isbn_vers_isbn_existant_renvoie_409(api, make_book):
    """Mise à jour d'un livre avec l'ISBN d'un autre livre doit renvoyer 409"""
    isbn_a = "1111111111111"
    isbn_b = "2222222222222"
    book_a = make_book(isbn=isbn_a)
    book_b = make_book(isbn=isbn_b)

    payload = {"isbn": isbn_b}
    response = api.put(f"/books/{book_a['id']}", json=payload)
    assert response.status_code == 409
    assert response.json() == {"error": "ISBN already exists"}


@pytest.mark.case("TC-REQ-03-07")
def test_isbn_tous_zeros_accepte(api):
    """ISBN composé uniquement de zéros (13 chiffres) est accepté (valeur limite)"""
    isbn = "0000000000000"
    payload = {
        "isbn": isbn,
        "title": "Zéro",
        "author": "Auteur",
        "total_copies": 1,
    }
    response = api.post("/books", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["isbn"] == isbn
    assert data["title"] == payload["title"]
    assert data["author"] == payload["author"]
    assert data["total_copies"] == payload["total_copies"]
    assert "id" in data
    assert "available_copies" in data
