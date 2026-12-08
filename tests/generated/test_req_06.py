import pytest
from datetime import datetime

@pytest.mark.case("TC-REQ-06-01")
def test_mise_a_jour_partielle_d_un_livre_existant(api, make_book):
    """Mise à jour partielle d'un livre existant"""
    # précondition : créer un livre
    book = make_book()
    book_id = book["id"]

    # action
    resp = api.put(f"/books/{book_id}", json={"title": "Nouveau titre"})

    # vérifications
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == book_id
    assert data["title"] == "Nouveau titre"
    # les autres champs restent inchangés
    assert data["isbn"] == book["isbn"]
    assert data["author"] == book["author"]
    assert data["total_copies"] == book["total_copies"]
    assert data["available_copies"] == book["available_copies"]


@pytest.mark.case("TC-REQ-06-02")
def test_put_avec_corps_vide(api, make_book):
    """PUT avec corps vide"""
    book = make_book()
    book_id = book["id"]

    resp = api.put(f"/books/{book_id}", json={})

    assert resp.status_code == 400
    body = resp.json()
    assert "error" in body


@pytest.mark.case("TC-REQ-06-03")
def test_put_sur_un_livre_inexistant(api):
    """PUT sur un livre inexistant"""
    resp = api.put("/books/999999", json={"title": "Titre"})
    assert resp.status_code == 404
    body = resp.json()
    assert "error" in body


@pytest.mark.case("TC-REQ-06-04")
def test_delete_sur_un_livre_inexistant(api):
    """DELETE sur un livre inexistant"""
    resp = api.delete("/books/888888")
    assert resp.status_code == 404
    body = resp.json()
    assert "error" in body


@pytest.mark.case("TC-REQ-06-05")
def test_suppression_d_un_livre_sans_emprunt_en_cours(api, make_book):
    """Suppression d'un livre sans emprunt en cours"""
    book = make_book()
    book_id = book["id"]

    # suppression
    del_resp = api.delete(f"/books/{book_id}")
    assert del_resp.status_code == 204

    # vérification de l'absence
    get_resp = api.get(f"/books/{book_id}")
    assert get_resp.status_code == 404
    body = get_resp.json()
    assert "error" in body


@pytest.mark.case("TC-REQ-06-06")
def test_delete_d_un_livre_avec_emprunt_actif(api, make_book, make_member):
    """DELETE d'un livre avec emprunt actif"""
    book = make_book()
    book_id = book["id"]
    member = make_member()
    member_id = member["id"]

    # créer un emprunt actif
    loan_resp = api.post(
        "/loans",
        json={"book_id": book_id, "member_id": member_id, "borrowed_at": datetime.utcnow().strftime("%Y-%m-%d")}
    )
    assert loan_resp.status_code == 201
    loan = loan_resp.json()
    assert loan["book_id"] == book_id
    assert loan["member_id"] == member_id

    # tentative de suppression du livre
    del_resp = api.delete(f"/books/{book_id}")
    assert del_resp.status_code == 409
    body = del_resp.json()
    assert "error" in body
