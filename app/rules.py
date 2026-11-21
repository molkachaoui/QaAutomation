"""Règles métier pures (sans I/O) : validation et calcul des pénalités.

Ce module concentre la logique testée par le score de mutation.
"""
import re
from datetime import date, timedelta

LOAN_DAYS = 14
MAX_ACTIVE_LOANS = 3
FEE_PER_DAY = 0.5
MAX_FEE_PER_LOAN = 20.0
MAX_FEES_TO_BORROW = 10.0
MIN_COPIES = 1
MAX_COPIES = 50
MAX_TITLE_LENGTH = 200

ISBN_RE = re.compile(r"^\d{13}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


class ValidationError(Exception):
    """Entrée invalide -> HTTP 400."""


def _required_str(payload, field, max_len=None):
    value = payload.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"'{field}' est obligatoire")
    value = value.strip()
    if max_len is not None and len(value) > max_len:
        raise ValidationError(f"'{field}' dépasse {max_len} caractères")
    return value


def validate_isbn(isbn):
    if not isinstance(isbn, str) or not ISBN_RE.match(isbn):
        raise ValidationError("'isbn' doit contenir exactement 13 chiffres")
    return isbn


def validate_copies(copies):
    # bool est une sous-classe de int : on le refuse explicitement
    if isinstance(copies, bool) or not isinstance(copies, int):
        raise ValidationError("'total_copies' doit être un entier")
    if copies < MIN_COPIES or copies > MAX_COPIES:
        raise ValidationError(
            f"'total_copies' doit être compris entre {MIN_COPIES} et {MAX_COPIES}"
        )
    return copies


def validate_book(payload, partial=False):
    if not isinstance(payload, dict):
        raise ValidationError("Corps JSON attendu")
    clean = {}
    if not partial or "isbn" in payload:
        clean["isbn"] = validate_isbn(payload.get("isbn"))
    if not partial or "title" in payload:
        clean["title"] = _required_str(payload, "title", MAX_TITLE_LENGTH)
    if not partial or "author" in payload:
        clean["author"] = _required_str(payload, "author", MAX_TITLE_LENGTH)
    if not partial or "total_copies" in payload:
        clean["total_copies"] = validate_copies(payload.get("total_copies"))
    if partial and not clean:
        raise ValidationError("Aucun champ à mettre à jour")
    return clean


def validate_member(payload):
    if not isinstance(payload, dict):
        raise ValidationError("Corps JSON attendu")
    name = _required_str(payload, "name", 100)
    email = _required_str(payload, "email", 254).lower()
    if not EMAIL_RE.match(email):
        raise ValidationError("'email' invalide")
    return {"name": name, "email": email}


def parse_date(value, field):
    if value is None:
        return date.today()
    if not isinstance(value, str):
        raise ValidationError(f"'{field}' doit être une date ISO (AAAA-MM-JJ)")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValidationError(f"'{field}' doit être une date ISO (AAAA-MM-JJ)") from exc


def due_date(borrowed_at):
    return borrowed_at + timedelta(days=LOAN_DAYS)


def late_fee(due_at, returned_at):
    """0,50 € par jour de retard, plafonné à 20 € par emprunt."""
    days_late = (returned_at - due_at).days
    if days_late <= 0:
        return 0.0
    return min(days_late * FEE_PER_DAY, MAX_FEE_PER_LOAN)


def can_borrow(active_loans, fees_due):
    """Retourne (autorisé, motif)."""
    if active_loans >= MAX_ACTIVE_LOANS:
        return False, f"Limite de {MAX_ACTIVE_LOANS} emprunts actifs atteinte"
    if fees_due > MAX_FEES_TO_BORROW:
        return False, "Pénalités impayées supérieures à 10 €"
    return True, None
