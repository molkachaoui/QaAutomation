"""Bugs injectables pour la démonstration de l'Agent Vérificateur (désactivés par défaut).

    QA_DEMO_BUG=fee_cap   supprime le plafond de 20 € sur la pénalité de retard (REQ-11)

Le Vérificateur doit alors classer l'échec du test correspondant en « bug de l'application »
et non en « test incorrect ». Ce module est hors du périmètre de mutation et de couverture.
"""
import os

from . import rules


def _uncapped_late_fee(due_at, returned_at):
    days_late = max((returned_at - due_at).days, 0)
    return days_late * rules.FEE_PER_DAY


BUGS = {"fee_cap": ("late_fee", _uncapped_late_fee)}


def apply():
    name = os.environ.get("QA_DEMO_BUG", "").strip()
    if name in BUGS:
        attr, fn = BUGS[name]
        setattr(rules, attr, fn)
    return name if name in BUGS else None
