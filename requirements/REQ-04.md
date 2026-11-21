# REQ-04 — Nombre d'exemplaires

**Priorité :** moyenne · **Endpoints :** `POST /books`, `PUT /books/{id}`

## Critères d'acceptation
- `total_copies` est un entier compris entre 1 et 50 inclus.
- Les valeurs limites 1 et 50 sont acceptées.
- 0, 51, un nombre négatif, un décimal, une chaîne ou un booléen renvoient 400.
- On ne peut pas réduire `total_copies` en dessous du nombre d'emprunts en cours : 409.
