# REQ-10 — Limite d'emprunts par membre

**Priorité :** haute · **Endpoint :** `POST /loans`

## Critères d'acceptation
- Un membre peut avoir au maximum 3 emprunts actifs simultanément.
- Le 3e emprunt est accepté (201), le 4e est refusé (409).
- Après le retour d'un livre, le membre peut de nouveau emprunter.
