# REQ-08 — Emprunt d'un livre

**Priorité :** haute · **Endpoint :** `POST /loans`

Un membre emprunte un livre avec `book_id`, `member_id` et, facultativement,
`borrowed_at` (date ISO `AAAA-MM-JJ`, aujourd'hui par défaut).

## Critères d'acceptation
- Un emprunt valide renvoie 201 ; `due_at` = `borrowed_at` + 14 jours ; `returned_at` est `null`.
- Après l'emprunt, `available_copies` du livre diminue de 1 et `active_loans` du membre augmente de 1.
- `book_id` ou `member_id` non entier renvoie 400 ; une date `borrowed_at` invalide renvoie 400.
- Un livre ou un membre inexistant renvoie 404.
