"""Projets de test : un projet = un système sous test + ses exigences, cas, mémoire et campagnes.

    projects/<id>.json              fiche du projet (nom, description, application cible)
    projects/<id>/requirements/     exigences REQ-XX.md du projet
    projects/<id>/cases/            cas VALIDÉS (+ cases/proposed/ : propositions de l'Analyste)
    projects/<id>/mapping.json      association cas validés -> scripts automatisés (validée par un humain)
    projects/<id>/memory/           mémoire du projet (cas validés pour le RAG, décisions, erreurs IA)
    projects/<id>/reports/          derniers résultats, verdicts et rapports du projet

Le projet historique « bibliotheque » garde ses chemins à la racine du dépôt (requirements/,
cases/, tests/generated/, memory/, reports/) : la CI, run_demo.py et le Makefile n'ont pas changé.

Le projet courant vient de la variable de contexte réglée par l'interface pour chaque requête
(ou pour chaque tâche de fond), sinon de la variable d'environnement QA_PROJECT, sinon
« bibliotheque ». Les chemins de pipeline/common.py (REQ_DIR, CASES_DIR…) sont des chemins
« paresseux » qui se résolvent sur le projet courant au moment où on les utilise.
"""
import json
import os
import re
import unicodedata
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROJECTS_DIR = ROOT / "projects"
DEFAULT = "bibliotheque"
PROJECT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,40}$")

# Applications cibles disponibles pour un nouveau projet (le testeur choisit, il ne code pas).
SUTS = {
    "usermgmt": {
        "label": "Application web User Management (connexion, inscription, profil)",
        "kind": "web", "module": "usermgmt", "contract": "docs/usermgmt.md",
        "automation": "automation/usermgmt", "cov": "usermgmt", "tool": "Playwright",
        "demo_bug": "short_password",
        "demo_bug_label": "longueur minimale du mot de passe non contrôlée à l'inscription",
    },
    "none": {
        "label": "Aucune pour l'instant (exigences et cas de test seulement)",
        "kind": "none", "contract": None,
    },
}

_current = ContextVar("qa_project", default=None)


# ------------------------------------------------------------------ projet courant
def current_id():
    return _current.get() or os.environ.get("QA_PROJECT") or DEFAULT


def set_current(pid):
    return _current.set(pid)


def reset_current(token):
    _current.reset(token)


@contextmanager
def use(pid):
    token = _current.set(pid)
    try:
        yield
    finally:
        _current.reset(token)


# ------------------------------------------------------------------ registre
def _read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def listing():
    rows = [_read(p) for p in sorted(PROJECTS_DIR.glob("*.json"))]
    rows = [r for r in rows if r and r.get("id")]
    if not any(r["id"] == DEFAULT for r in rows):
        rows.insert(0, {"id": DEFAULT, "name": "API Bibliothèque", "description": "Système sous test du projet"})
    rows.sort(key=lambda r: (r["id"] != DEFAULT, r.get("created_at", "")))
    return [_complete(r) for r in rows]


def _complete(p):
    if p["id"] == DEFAULT:
        p = {"kind": "api", "contract": "docs/api.md", "cov": "app", "tool": "pytest + requests",
             "demo_bug": "fee_cap", "demo_bug_label": "plafond de 20 € des pénalités supprimé", **p}
    else:
        p = {**SUTS.get(p.get("sut") or "none", SUTS["none"]), **p}
    return p


def get(pid=None):
    pid = pid or current_id()
    return next((p for p in listing() if p["id"] == pid), None)


def current():
    return get() or get(DEFAULT)


def base(pid=None):
    pid = pid or current_id()
    return ROOT if pid == DEFAULT else PROJECTS_DIR / pid


def path(key, pid=None):
    """Chemin d'un élément du projet : requirements, cases, tests, memory, reports, contract."""
    pid = pid or current_id()
    b = base(pid)
    if key in ("requirements", "cases", "memory", "reports"):
        return b / key
    if key == "tests":
        if pid == DEFAULT:
            return ROOT / "tests" / "generated"
        p = get(pid) or {}
        return ROOT / p["automation"] if p.get("automation") else b / "tests" / "generated"
    if key == "tests_proposed":
        return b / "tests_proposed"
    if key == "contract":
        p = get(pid) or {}
        return ROOT / (p.get("contract") or "docs/api.md")
    raise KeyError(key)


def is_web(pid=None):
    return (get(pid) or {}).get("kind") == "web"


class LazyPath(os.PathLike):
    """Chemin résolu à chaque usage sur le projet courant (se comporte comme un pathlib.Path)."""

    def __init__(self, resolve):
        self._resolve = resolve

    def real(self):
        return self._resolve()

    def __fspath__(self):
        return str(self._resolve())

    def __str__(self):
        return str(self._resolve())

    def __repr__(self):
        return f"LazyPath({self._resolve()!s})"

    def __truediv__(self, other):
        return LazyPath(lambda: self._resolve() / other)

    @property
    def parent(self):
        return LazyPath(lambda: self._resolve().parent)

    def __eq__(self, other):
        return Path(self) == Path(other)

    def __hash__(self):
        return hash(self._resolve())

    def __getattr__(self, name):
        return getattr(self._resolve(), name)


def lazy(key):
    return LazyPath(lambda: path(key))


# ------------------------------------------------------------------ création
def slug(text):
    t = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if unicodedata.category(c) != "Mn")
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")[:40].strip("-")
    return t or "projet"


def split_requirements(text):
    """Découpe un texte d'exigences en blocs (titre, corps).

    Un bloc commence par une ligne de titre Markdown (« # » ou « ## ») ou par « REQ-xx » ;
    sans titres, chaque paragraphe séparé par une ligne vide est une exigence.
    """
    text = (text or "").replace("\r\n", "\n").strip()
    if not text:
        return []
    head = re.compile(r"^(#{1,3}\s+.+|REQ[-\s]?\d+\b.*)$", re.M)
    blocks = []
    if head.search(text):
        starts = [m.start() for m in head.finditer(text)]
        for i, s in enumerate(starts):
            chunk = text[s:starts[i + 1] if i + 1 < len(starts) else len(text)].strip()
            first, _, body = chunk.partition("\n")
            blocks.append((first, body.strip()))
    else:
        for para in re.split(r"\n\s*\n", text):
            first, _, body = para.strip().partition("\n")
            blocks.append((first, body.strip() or first))
    out = []
    for first, body in blocks:
        title = re.sub(r"^#+\s*", "", first)
        title = re.sub(r"^REQ[-\s]?\d+\s*[—:.-]*\s*", "", title).strip(" —:-") or "Exigence"
        if body:
            out.append((title[:120], body))
    return out


def create(name, description, sut, requirements_text, author="", base_url=""):
    """Crée un projet et ses exigences ; renvoie la fiche du projet."""
    name = (name or "").strip()
    if not name:
        raise ValueError("Donnez un nom au projet.")
    if sut not in SUTS:
        raise ValueError("Application cible inconnue.")
    base_url = (base_url or "").strip().rstrip("/")
    if base_url and not re.match(r"^https?://[^\s/]+(:\d+)?(/\S*)?$", base_url):
        raise ValueError("Adresse de l'application invalide : écrivez par exemple http://localhost:5001")
    reqs = split_requirements(requirements_text)
    if not reqs:
        raise ValueError("Ajoutez au moins une exigence (texte collé ou fichier .txt / .md).")
    pid, n = slug(name), 2
    while pid == DEFAULT or (PROJECTS_DIR / f"{pid}.json").exists():
        pid = f"{slug(name)}-{n}"
        n += 1
    data = {"id": pid, "name": name, "description": (description or "").strip(), "sut": sut,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "created_by": author}
    if base_url:
        data["base_url"] = base_url
    req_dir = PROJECTS_DIR / pid / "requirements"
    req_dir.mkdir(parents=True, exist_ok=True)
    for i, (title, body) in enumerate(reqs, 1):
        rid = f"REQ-{i:02d}"
        (req_dir / f"{rid}.md").write_text(f"# {rid} — {title}\n\n{body}\n", encoding="utf-8", newline="\n")
    (PROJECTS_DIR / f"{pid}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                                              encoding="utf-8")
    return get(pid)


# ------------------------------------------------------------------ scripts automatisés (projets web)
def scripts(pid=None):
    """Catalogue des scripts automatisés : [{id, test, file, doc}] (marqueur @pytest.mark.script)."""
    p = get(pid) or {}
    if p.get("kind") != "web":
        return []
    folder = path("tests", p["id"])
    out = []
    pattern = re.compile(r'@pytest\.mark\.script\(\s*["\'](\w+)["\']\s*\)\s*\ndef\s+(\w+)\([^)]*\):\s*\n\s*"""(.*?)"""', re.S)
    for f in sorted(folder.glob("test_*.py")):
        for sid, fn, doc in pattern.findall(f.read_text(encoding="utf-8")):
            doc = re.sub(rf"^{sid}\s*:\s*", "", " ".join(doc.split()))
            out.append({"id": sid, "test": fn, "file": f.name, "doc": doc})
    return sorted(out, key=lambda s: s["id"])


def script_source(script_id, pid=None):
    """Code source (décorateurs compris) d'un script automatisé, pour l'afficher dans le chat."""
    import ast
    item = next((x for x in scripts(pid) if x["id"] == script_id), None)
    if not item:
        return None
    text = (path("tests", pid) / item["file"]).read_text(encoding="utf-8")
    for node in ast.parse(text).body:
        if isinstance(node, ast.FunctionDef) and node.name == item["test"]:
            first = min([node.lineno] + [d.lineno for d in node.decorator_list])
            code = "\n".join(text.splitlines()[first - 1:node.end_lineno])
            return {"id": script_id, "file": item["file"], "code": code}
    return None


def mapping_file(pid=None):
    return base(pid) / "mapping.json"


def mapping(pid=None):
    return _read(mapping_file(pid)) or {"cases": {}, "requirements": {}}


def save_mapping(data, pid=None):
    f = mapping_file(pid)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
