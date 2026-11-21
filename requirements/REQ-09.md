# REQ-09 — Disponibilité des exemplaires

**Priorité :** haute · **Endpoint :** `POST /loans`

## Critères d'acceptation
- Si tous les exemplaires d'un livre sont empruntés, un nouvel emprunt renvoie 409.
- Dès qu'un exemplaire est retourné, le livre peut de nouveau être emprunté (201).
