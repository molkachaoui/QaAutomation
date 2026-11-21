# REQ-13 — Historique des emprunts d'un membre

**Priorité :** basse · **Endpoints :** `GET /members/{id}/loans`, `GET /loans/{id}`

## Critères d'acceptation
- `GET /members/{id}/loans` renvoie tous les emprunts du membre (actifs et retournés), triés par `id`.
- `?active=true` ne renvoie que les emprunts non retournés.
- Un membre inexistant renvoie 404.
- `GET /loans/{id}` renvoie l'emprunt, ou 404 s'il n'existe pas.
