# REQ-01 — Disponibilité du service

**Priorité :** haute · **Endpoint :** `GET /health`

L'API expose un point de santé. Un appel à `GET /health` renvoie le code HTTP 200
et le corps JSON `{"status": "ok"}`.

## Critères d'acceptation
- Le code de réponse est 200.
- Le champ `status` vaut `"ok"`.
