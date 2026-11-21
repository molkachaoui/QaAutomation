"""Tests générés à partir de cases/REQ-13.json (jeu de référence relu)."""
import pytest


def _history(api, make_book, make_member):
    member = make_member()
    returned = api.post("/loans", json={"book_id": make_book()["id"], "member_id": member["id"]}).json()
    api.post(f"/loans/{returned['id']}/return", json={})
    active = api.post("/loans", json={"book_id": make_book()["id"], "member_id": member["id"]}).json()
    return member, returned, active


@pytest.mark.case("TC-REQ-13-01")
def test_full_history(api, make_book, make_member):
    """Historique complet des emprunts."""
    member, returned, active = _history(api, make_book, make_member)
    resp = api.get(f"/members/{member['id']}/loans")
    assert resp.status_code == 200
    assert [loan["id"] for loan in resp.json()] == [returned["id"], active["id"]]


@pytest.mark.case("TC-REQ-13-02")
def test_active_history_only(api, make_book, make_member):
    """Historique filtré sur les emprunts actifs."""
    member, _, active = _history(api, make_book, make_member)
    loans = api.get(f"/members/{member['id']}/loans", params={"active": "true"}).json()
    assert [loan["id"] for loan in loans] == [active["id"]]
    assert loans[0]["returned_at"] is None


@pytest.mark.case("TC-REQ-13-03")
def test_history_unknown_member(api):
    """Historique d'un membre inexistant."""
    assert api.get("/members/999999999/loans").status_code == 404


@pytest.mark.case("TC-REQ-13-04")
def test_get_loan(api, make_book, make_member):
    """Consulter un emprunt."""
    _, _, active = _history(api, make_book, make_member)
    resp = api.get(f"/loans/{active['id']}")
    assert resp.status_code == 200
    assert resp.json() == active
    assert api.get("/loans/999999999").status_code == 404
