"""Outils partagés : chemins, templates de prompts, appel LLM journalisé."""
import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REQ_DIR = ROOT / "requirements"
CASES_DIR = ROOT / "cases"
TESTS_DIR = ROOT / "tests" / "generated"
PROMPTS_DIR = ROOT / "prompts"
TEMPLATES_DIR = PROMPTS_DIR / "templates"
LOG_DIR = PROMPTS_DIR / "log"
PROMPT_LOG = PROMPTS_DIR / "prompt_log.jsonl"
REPORTS_DIR = ROOT / "reports"
API_CONTRACT = ROOT / "docs" / "api.md"

DEFAULT_MODEL = "claude-opus-5-5"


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


def _client():
    try:
        import anthropic
    except ImportError as exc:  # pragma: no cover
        raise SystemExit("Le paquet 'anthropic' est requis : pip install anthropic") from exc
    return anthropic.Anthropic()


def call_llm(step, item_id, template_meta, system, user, max_tokens=32000):
    """Appelle Claude et journalise l'appel complet (prompt, réponse, usage, durée).

    Le modèle est configurable via ANTHROPIC_MODEL ; la clé est lue dans
    ANTHROPIC_API_KEY par le SDK.
    """
    model = os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL)
    effort = os.environ.get("ANTHROPIC_EFFORT", "medium")
    client = _client()
    started = time.time()
    kwargs = dict(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config={"effort": effort},
    )
    # Repli serveur en cas de refus de sécurité (désactivable : ANTHROPIC_FALLBACKS=0)
    if os.environ.get("ANTHROPIC_FALLBACKS", "1") == "1":
        kwargs.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    with client.beta.messages.stream(**kwargs) as stream:
        message = stream.get_final_message()
    duration = round(time.time() - started, 2)
    if message.stop_reason == "refusal":
        raise RuntimeError(f"{step}/{item_id} : requête refusée par le modèle")
    text = "".join(b.text for b in message.content if b.type == "text")
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "step": step,
        "item": item_id,
        "template": template_meta["file"],
        "template_version": template_meta.get("version"),
        "model": message.model,
        "effort": effort,
        "prompt_sha256": hashlib.sha256((system + user).encode()).hexdigest()[:16],
        "input_tokens": message.usage.input_tokens,
        "output_tokens": message.usage.output_tokens,
        "duration_s": duration,
        "stop_reason": message.stop_reason,
        "source": "api",
    }
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
    detail = LOG_DIR / f"{stamp}_{step}_{item_id}.json"
    detail.write_text(
        json.dumps({**record, "system": system, "user": user, "response": text},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    try:
        record["detail_file"] = detail.relative_to(ROOT).as_posix()
    except ValueError:
        record["detail_file"] = str(detail)
    with PROMPT_LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    return text


def extract_json(text):
    """Extrait le premier objet JSON d'une réponse (tolère des balises ```json)."""
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError("Aucun objet JSON dans la réponse")
    return json.loads(match.group(0))


def strip_code_fences(text):
    text = text.strip()
    fence = re.match(r"^```(?:python)?\s*\n(.*?)\n```\s*$", text, re.S)
    return fence.group(1) if fence else text
