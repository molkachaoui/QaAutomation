# REQ-05 — Consultation et recherche du catalogue

**Priorité :** moyenne · **Endpoints :** `GET /books`, `GET /books/{id}`

## Critères d'acceptation
- `GET /books/{id}` renvoie 200 et le livre, ou 404 si l'identifiant n'existe pas.
- `GET /books` renvoie la liste des livres triés par `id`.
- `GET /books?q=texte` filtre sur le titre ou l'auteur (recherche partielle, insensible à la casse ASCII).
- `GET /books?available=true` ne renvoie que les livres ayant au moins un exemplaire disponible.
