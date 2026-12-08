"""Scripts automatisés : authentification (page Login)."""
import pytest
from playwright.sync_api import expect


@pytest.mark.script("TC001")
def test_login_valid_credentials(page, login, seed_user):
    """TC001 : connexion avec des identifiants valides -> redirection vers le tableau de bord."""
    login()
    page.wait_for_url("**/dashboard")
    expect(page.get_by_test_id("welcome")).to_have_text(f"Bienvenue, {seed_user['name']}")


@pytest.mark.script("TC002")
def test_login_wrong_password(page, login, seed_user):
    """TC002 : mot de passe incorrect -> message d'erreur, pas de connexion."""
    login(password="Mauvais123!")
    expect(page.get_by_test_id("login-error")).to_have_text("Email ou mot de passe incorrect.")
    assert "/login" in page.url


@pytest.mark.script("TC003")
def test_login_unknown_email(page, login):
    """TC003 : email inexistant -> message d'erreur générique."""
    login(email="inconnu@test.com", password="Test123!")
    expect(page.get_by_test_id("login-error")).to_have_text("Email ou mot de passe incorrect.")


@pytest.mark.script("TC004")
def test_login_empty_fields(page, login):
    """TC004 : champs vides -> les deux champs sont signalés obligatoires."""
    login(email="", password="")
    expect(page.get_by_test_id("error-email")).to_have_text("L'email est obligatoire.")
    expect(page.get_by_test_id("error-password")).to_have_text("Le mot de passe est obligatoire.")


@pytest.mark.script("TC005")
def test_login_invalid_email_format(page, login):
    """TC005 : email au format invalide -> erreur de format."""
    login(email="user-at-test.com", password="Test123!")
    expect(page.get_by_test_id("error-email")).to_have_text("Le format de l'email est invalide.")
