"""Outils partagés : chemins, templates de prompts, appel LLM journalisé."""
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from . import llm, projects

ROOT = Path(__file__).resolve().parent.parent
# Chemins du PROJET COURANT (pipeline/projects.py) : résolus à chaque usage.
# Pour le projet « bibliotheque » : requirements/, cases/, tests/generated/, reports/, docs/api.md.
REQ_DIR = projects.lazy("requirements")
CASES_DIR = projects.lazy("cases")
TESTS_DIR = projects.lazy("tests")
PROMPTS_DIR = ROOT / "prompts"
TEMPLATES_DIR = PROMPTS_DIR / "templates"
LOG_DIR = PROMPTS_DIR / "log"
PROMPT_LOG = PROMPTS_DIR / "prompt_log.jsonl"
REPORTS_DIR = projects.lazy("reports")
API_CONTRACT = projects.lazy("contract")

def load_dotenv():
    """Charge un fichier .env minimal (clé=valeur) s'il existe."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"'))


def requirements():
    """Liste triée de (id, texte) pour chaque exigence."""
    return [(p.stem, p.read_text(encoding="utf-8")) for p in sorted(REQ_DIR.glob("REQ-*.md"))]


def load_template(name):
    """Lit un template versionné et renvoie (métadonnées, system, user)."""
    path = TEMPLATES_DIR / f"{name}.md"
    text = path.read_text(encoding="utf-8")
    _, front, body = text.split("---", 2)
    meta = dict(
        line.split(":", 1) for line in front.strip().splitlines() if ":" in line
    )
    meta = {k.strip(): v.strip() for k, v in meta.items()}
    meta["file"] = path.name
    system = body.split("## system", 1)[1].split("## user", 1)[0].strip()
    user = body.split("## user", 1)[1].strip()
    return meta, system, user


def call_llm(step, item_id, template_meta, system, user, json_mode=False):
    """Appelle le LLM configuré (pipeline/llm.py) et journalise l'appel complet.

    Le fournisseur (Groq, Gemini) et le modèle sont choisis par variables
    d'environnement ; ce module ne dépend d'aucun fournisseur en particulier.
    """
    started = time.time()
    response = llm.complete(system, user, json_mode=json_mode)
    duration = round(time.time() - started, 2)
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "step": step,
        "item": item_id,
        "template": template_meta["file"],
        "template_version": template_meta.get("version"),
        "provider": response.provider,
        "model": response.model,
        "temperature": llm.TEMPERATURE,
        "prompt_sha256": hashlib.sha256((system + user).encode()).hexdigest()[:16],
        "input_tokens": response.input_tokens,
        "output_tokens": response.output_tokens,
        "duration_s": duration,
        "finish_reason": response.finish_reason,
    }
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
    detail = LOG_DIR / f"{stamp}_{step}_{item_id}.json"
    detail.write_text(
        json.dumps({**record, "system": system, "user": user, "response": response.text},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    try:
        record["detail_file"] = detail.relative_to(ROOT).as_posix()
    except ValueError:
        record["detail_file"] = str(detail)
    with PROMPT_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return response.text


def extract_json(text):
    """Extrait le premier objet JSON d'une réponse (tolère des balises ```json)."""
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError("Aucun objet JSON dans la réponse")
    return json.loads(match.group(0))


def strip_code_fences(text):
    """Renvoie le code d'une réponse : premier bloc ``` s'il y en a un, sinon le texte."""
    fence = re.search(r"```(?:python|py)?[ \t]*\n(.*?)\n```", text, re.S)
    return fence.group(1) if fence else text.strip()
