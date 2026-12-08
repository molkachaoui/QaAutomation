"""Scripts automatisés : gestion du profil (page Profile)."""
import pytest
from playwright.sync_api import expect


@pytest.mark.script("TC010")
def test_profile_view(page, login, seed_user):
    """TC010 : consultation du profil -> nom et email de l'utilisateur connecté."""
    login()
    page.get_by_test_id("nav-profile").click()
    expect(page.get_by_test_id("profile-name")).to_have_text(seed_user["name"])
    expect(page.get_by_test_id("profile-email")).to_have_text(seed_user["email"])


@pytest.mark.script("TC011")
def test_profile_update_name(page, login):
    """TC011 : modification du nom -> confirmation et nouveau nom affiché partout."""
    login()
    page.goto("/profile")
    page.get_by_test_id("profile-name-input").fill("Molka QA")
    page.get_by_test_id("profile-submit").click()
    expect(page.get_by_test_id("flash-success")).to_have_text("Profil mis à jour.")
    expect(page.get_by_test_id("profile-name")).to_have_text("Molka QA")
    page.get_by_test_id("nav-dashboard").click()
    expect(page.get_by_test_id("welcome")).to_have_text("Bienvenue, Molka QA")


@pytest.mark.script("TC012")
def test_profile_requires_authentication(page):
    """TC012 : accès au profil sans être connecté -> redirection vers la connexion."""
    page.goto("/profile")
    page.wait_for_url("**/login?next=/profile")
    expect(page.get_by_test_id("flash-error")).to_have_text("Veuillez vous connecter pour accéder à cette page.")
