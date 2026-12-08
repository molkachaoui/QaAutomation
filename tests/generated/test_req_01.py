import pytest

@pytest.mark.case("TC-REQ-01-01")
def test_verifier_la_reponse_sante_standard(api):
    """Vérifier la réponse santé standard"""
    response = api.get("/health")
    assert response.status_code == 200, "Le code HTTP doit être 200"
    json_body = response.json()
    assert isinstance(json_body, dict), "Le corps doit être un objet JSON"
    assert json_body.get("status") == "ok", "Le champ status doit valoir \"ok\""


@pytest.mark.case("TC-REQ-01-02")
def test_methode_http_non_autorisee_sur_health(api):
    """Méthode HTTP non autorisée sur /health"""
    response = api.post("/health", json={})
    # Selon l'implémentation, on attend 405 Method Not Allowed ou 404 Not Found
    assert response.status_code in (405, 404), f"Code inattendu : {response.status_code}"


@pytest.mark.case("TC-REQ-01-03")
def test_en_tete_http_tres_volumineux(api):
    """En-tête HTTP très volumineux"""
    large_header = "X-Dummy"
    large_value = "A" * 10_000
    response = api.get("/health", headers={large_header: large_value})
    assert response.status_code == 200, "Le code HTTP doit être 200 même avec un gros en‑tête"
    json_body = response.json()
    assert json_body.get("status") == "ok", "Le champ status doit valoir \"ok\""


@pytest.mark.case("TC-REQ-01-04")
def test_verifier_le_type_de_contenu_de_la_reponse(api):
    """Vérifier le type de contenu de la réponse"""
    response = api.get("/health")
    assert response.status_code == 200, "Le code HTTP doit être 200"
    content_type = response.headers.get("Content-Type", "")
    assert "application/json" in content_type, f"Content-Type attendu 'application/json', reçu '{content_type}'"
    json_body = response.json()
    assert isinstance(json_body, dict), "Le corps doit être un objet JSON"
    assert json_body.get("status") == "ok", "Le champ status doit valoir \"ok\""
