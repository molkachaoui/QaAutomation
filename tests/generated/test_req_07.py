"""Tests générés à partir de cases/REQ-07.json (jeu de référence relu)."""
import pytest


@pytest.mark.case("TC-REQ-07-01")
def test_create_member(api, unique_email):
    """Inscrire un membre valide."""
    email = unique_email()
    resp = api.post("/members", json={"name": "Alice Martin", "email": email})
    assert resp.status_code == 201
    body = resp.json()
    assert body["name"] == "Alice Martin"
    assert body["email"] == email
    assert body["fees_due"] == 0
    assert body["active_loans"] == 0


@pytest.mark.case("TC-REQ-07-02")
def test_email_lowercased(api, unique_email):
    """Email normalisé en minuscules."""
    email = unique_email()
    resp = api.post("/members", json={"name": "Bob", "email": email.upper()})
    assert resp.status_code == 201
    assert resp.json()["email"] == email.lower()


@pytest.mark.case("TC-REQ-07-03")
@pytest.mark.parametrize("email", ["alice.example.com", "alice@", "alice@example"])
def test_malformed_email_rejected(api, email):
    """Emails mal formés refusés."""
    resp = api.post("/members", json={"name": "Alice", "email": email})
    assert resp.status_code == 400
    assert "email" in resp.json()["error"]


@pytest.mark.case("TC-REQ-07-04")
def test_missing_name_rejected(api, unique_email):
    """Nom manquant refusé."""
    assert api.post("/members", json={"email": unique_email()}).status_code == 400


@pytest.mark.case("TC-REQ-07-05")
def test_duplicate_email_rejected(api, make_member):
    """Email dupliqué refusé quelle que soit la casse."""
    member = make_member()
    resp = api.post("/members", json={"name": "Clone", "email": member["email"].upper()})
    assert resp.status_code == 409


@pytest.mark.case("TC-REQ-07-06")
def test_get_unknown_member(api):
    """Consulter un membre inexistant."""
    assert api.get("/members/999999999").status_code == 404
