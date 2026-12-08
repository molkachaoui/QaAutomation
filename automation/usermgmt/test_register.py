"""Scripts automatisés : inscription (page Register)."""
import pytest
from playwright.sync_api import expect


def _register(page, name, email, password):
    page.goto("/register")
    page.get_by_test_id("register-name").fill(name)
    page.get_by_test_id("register-email").fill(email)
    page.get_by_test_id("register-password").fill(password)
    page.get_by_test_id("register-submit").click()


@pytest.mark.script("TC006")
def test_register_valid(page, login):
    """TC006 : inscription valide -> message de confirmation, puis connexion possible."""
    _register(page, "Nadia Ben Ali", "nadia@test.com", "Secret2026!")
    page.wait_for_url("**/login")
    expect(page.get_by_test_id("flash-success")).to_have_text("Compte créé avec succès. Vous pouvez vous connecter.")
    login(email="nadia@test.com", password="Secret2026!")
    expect(page.get_by_test_id("welcome")).to_have_text("Bienvenue, Nadia Ben Ali")


@pytest.mark.script("TC007")
def test_register_duplicate_email(page, seed_user):
    """TC007 : email déjà utilisé (quelle que soit la casse) -> refus."""
    _register(page, "Autre", seed_user["email"].upper(), "Secret2026!")
    expect(page.get_by_test_id("error-email")).to_have_text("Cet email est déjà utilisé.")


@pytest.mark.script("TC008")
def test_register_short_password(page):
    """TC008 : mot de passe de 7 caractères (limite : 8) -> refus."""
    _register(page, "Sami", "sami@test.com", "Abc123!")
    expect(page.get_by_test_id("error-password")).to_have_text(
        "Le mot de passe doit contenir au moins 8 caractères.")
    assert "/register" in page.url


@pytest.mark.script("TC009")
def test_register_empty_required_fields(page):
    """TC009 : champs obligatoires vides -> trois messages d'erreur."""
    _register(page, "", "", "")
    expect(page.get_by_test_id("error-name")).to_have_text("Le nom est obligatoire.")
    expect(page.get_by_test_id("error-email")).to_have_text("L'email est obligatoire.")
    expect(page.get_by_test_id("error-password")).to_have_text("Le mot de passe est obligatoire.")
