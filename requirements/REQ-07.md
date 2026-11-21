# REQ-07 — Inscription d'un membre

**Priorité :** haute · **Endpoints :** `POST /members`, `GET /members/{id}`

## Critères d'acceptation
- Une inscription valide (`name`, `email`) renvoie 201 avec `fees_due = 0` et `active_loans = 0`.
- L'email est normalisé en minuscules.
- Un email mal formé (sans `@`, sans domaine, sans extension) renvoie 400.
- Un nom absent ou vide renvoie 400.
- Un email déjà utilisé (quelle que soit la casse) renvoie 409.
- `GET /members/{id}` renvoie 404 pour un membre inexistant.
