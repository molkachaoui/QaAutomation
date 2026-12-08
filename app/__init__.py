"""API REST « Bibliothèque » : système sous test (SUT) du pipeline QA."""
from . import demo_bugs
from .main import create_app

demo_bugs.apply()  # sans effet sauf si QA_DEMO_BUG est défini (démonstration du Vérificateur)

__all__ = ["create_app"]
