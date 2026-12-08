"""Tests générés à partir de cases/REQ-01.json (jeu de référence relu)."""
import pytest


@pytest.mark.case("TC-REQ-01-01")
def test_health_ok(api):
    """Le point de santé répond OK."""
    resp = api.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.case("TC-REQ-01-02")
def test_health_method_not_allowed(api):
    """Une méthode non autorisée sur /health est refusée."""
    resp = api.post("/health")
    assert resp.status_code == 405
    assert "error" in resp.json()
