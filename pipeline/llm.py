"""Couche d'abstraction LLM : un seul point d'entrée, plusieurs fournisseurs gratuits.

Le reste du pipeline n'appelle que `complete(system, user, json_mode)` et ne connaît
pas le fournisseur. Choix par variable d'environnement :

    LLM_PROVIDER=groq    (défaut)  clé GROQ_API_KEY    https://console.groq.com/keys
    LLM_PROVIDER=gemini            clé GEMINI_API_KEY  https://aistudio.google.com/apikey
    LLM_MODEL=...                  remplace le modèle par défaut du fournisseur

Les deux API sont appelées en HTTP avec `requests` (aucun SDK propriétaire).
Température basse pour limiter la variabilité, et nouvelle tentative automatique
quand le quota gratuit renvoie HTTP 429.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass

import requests

TEMPERATURE = float(os.environ.get("LLM_TEMPERATURE", "0.2"))
MAX_RETRIES = 8


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    finish_reason: str | None


class LLMError(RuntimeError):
    def __init__(self, message, status=None, body=""):
        super().__init__(message)
        self.status = status
        self.body = body


def _post_with_retry(url, headers, payload):
    """POST avec attente/réessai sur 429 (quota gratuit), 5xx et coupure réseau.

    Une coupure persistante devient une LLMError : les agents passent alors à leur
    solution de repli (règles, texte par défaut) au lieu d'interrompre le pipeline."""
    for attempt in range(MAX_RETRIES):
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=120)
        except (requests.ConnectionError, requests.Timeout) as exc:
            if attempt >= 3:
                raise LLMError(f"Connexion au fournisseur LLM impossible : {exc}") from exc
            wait = 2 ** (attempt + 2)
            print(f"  … connexion interrompue ({type(exc).__name__}), nouvel essai dans {wait} s")
            time.sleep(wait)
            continue
        if resp.status_code == 429 or resp.status_code >= 500:
            wait = float(resp.headers.get("retry-after", 0) or 0) or 2 ** (attempt + 2)
            print(f"  … HTTP {resp.status_code}, nouvel essai dans {wait:.0f} s")
            time.sleep(min(wait, 60))
            continue
        if resp.status_code >= 400:
            raise LLMError(f"HTTP {resp.status_code} : {resp.text[:400]}",
                           status=resp.status_code, body=resp.text)
        return resp.json()
    raise LLMError(f"Échec après {MAX_RETRIES} tentatives (quota ou serveur indisponible)")


class GroqProvider:
    """Groq : API compatible OpenAI, modèles open source, offre gratuite.

    Les modèles proposés changent avec le temps et selon le compte : si le modèle demandé
    est introuvable (HTTP 404 model_not_found), on choisit automatiquement le premier
    modèle disponible de la liste de préférence, d'après GET /models.
    """
    name = "groq"
    key_env = "GROQ_API_KEY"
    default_model = "llama-3.3-70b-versatile"
    preferred = ["llama-3.3-70b-versatile", "openai/gpt-oss-120b", "openai/gpt-oss-20b",
                 "llama-3.1-8b-instant"]
    base = "https://api.groq.com/openai/v1"
    _resolved = {}

    def _headers(self):
        return {"Authorization": f"Bearer {os.environ[self.key_env]}"}

    def available_models(self):
        resp = requests.get(f"{self.base}/models", headers=self._headers(), timeout=30)
        if resp.status_code >= 400:
            raise LLMError(f"HTTP {resp.status_code} : {resp.text[:400]}", status=resp.status_code)
        excluded = ("whisper", "guard", "tts", "playai", "orpheus", "compound", "prompt-guard")
        return sorted(m["id"] for m in resp.json().get("data", [])
                      if m.get("active", True) and not any(x in m["id"] for x in excluded))

    def _fallback_model(self, missing):
        available = self.available_models()
        for candidate in self.preferred:
            if candidate in available and candidate != missing:
                return candidate
        if not available:
            raise LLMError("Aucun modèle de texte disponible pour cette clé Groq")
        return available[0]

    def _call(self, model, system, user, json_mode):
        payload = {
            "model": model,
            "temperature": TEMPERATURE,
            "max_tokens": 8000,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if model.startswith("openai/gpt-oss"):
            # modèle à raisonnement : effort bas = moins de tokens consommés sur le quota gratuit
            payload["reasoning_effort"] = os.environ.get("LLM_REASONING_EFFORT", "low")
        return _post_with_retry(f"{self.base}/chat/completions", self._headers(), payload)

    def complete(self, model, system, user, json_mode):
        model = self._resolved.get(model, model)
        try:
            data = self._call(model, system, user, json_mode)
        except LLMError as exc:
            if exc.status == 400 and json_mode and (
                    "response_format" in exc.body or "json_validate_failed" in exc.body):
                # mode JSON non supporté ou JSON refusé par Groq : on redemande sans le mode
                # JSON ; le prompt exige déjà du JSON et extract_json + validate_cases contrôlent
                print("  ! JSON refusé par le mode JSON de Groq, nouvel essai en texte libre")
                data = self._call(model, system, user, json_mode=False)
                return self._to_response(data, model)
            if exc.status != 404 or "model" not in exc.body:
                raise
            replacement = self._fallback_model(model)
            print(f"  ! modèle {model} indisponible pour cette clé : utilisation de {replacement}")
            self._resolved[model] = replacement
            model = replacement
            data = self._call(model, system, user, json_mode)
        return self._to_response(data, model)

    def _to_response(self, data, model):
        choice = data["choices"][0]
        usage = data.get("usage", {})
        return LLMResponse(choice["message"]["content"] or "", self.name, data.get("model", model),
                           usage.get("prompt_tokens"), usage.get("completion_tokens"),
                           choice.get("finish_reason"))


class GeminiProvider:
    """Google Gemini (AI Studio) : offre gratuite avec quota par minute et par jour."""
    name = "gemini"
    key_env = "GEMINI_API_KEY"
    default_model = "gemini-2.5-flash"
    url = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    def complete(self, model, system, user, json_mode):
        config = {"temperature": TEMPERATURE, "maxOutputTokens": 8192}
        if json_mode:
            config["responseMimeType"] = "application/json"
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": config,
        }
        data = _post_with_retry(self.url.format(model=model),
                                {"x-goog-api-key": os.environ[self.key_env]}, payload)
        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMError(f"Réponse vide de Gemini : {data.get('promptFeedback')}")
        parts = candidates[0].get("content", {}).get("parts", [])
        usage = data.get("usageMetadata", {})
        return LLMResponse("".join(p.get("text", "") for p in parts), self.name,
                           data.get("modelVersion", model), usage.get("promptTokenCount"),
                           usage.get("candidatesTokenCount"), candidates[0].get("finishReason"))


PROVIDERS = {p.name: p for p in (GroqProvider(), GeminiProvider())}


def provider():
    name = os.environ.get("LLM_PROVIDER", "groq").lower()
    if name not in PROVIDERS:
        raise LLMError(f"LLM_PROVIDER inconnu : {name} (valeurs : {', '.join(PROVIDERS)})")
    return PROVIDERS[name]


def is_configured():
    """Vrai si la clé du fournisseur choisi est définie."""
    try:
        return bool(os.environ.get(provider().key_env))
    except LLMError:
        return False


def missing_key_message():
    p = provider()
    return f"{p.key_env} absente (LLM_PROVIDER={p.name})"


def current_model():
    """« fournisseur/modèle » réellement utilisé (après remplacement automatique éventuel)."""
    p = provider()
    model = os.environ.get("LLM_MODEL") or p.default_model
    model = getattr(p, "_resolved", {}).get(model, model)
    return f"{p.name}/{model}"


def complete(system, user, json_mode=False):
    p = provider()
    model = os.environ.get("LLM_MODEL") or p.default_model
    return p.complete(model, system, user, json_mode)


if __name__ == "__main__":
    # Diagnostic : python -m pipeline.llm  -> fournisseur, modèle et modèles disponibles
    from .common import load_dotenv

    load_dotenv()
    p = provider()
    print(f"Fournisseur : {p.name} ; modèle configuré : {os.environ.get('LLM_MODEL') or p.default_model}")
    if not is_configured():
        raise SystemExit(missing_key_message())
    if hasattr(p, "available_models"):
        print("Modèles disponibles :", ", ".join(p.available_models()))
    print("Test :", complete("Réponds en un mot.", "Dis OK").text.strip()[:50])
