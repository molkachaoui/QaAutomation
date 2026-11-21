# REQ-02 — Création d'un livre

**Priorité :** haute · **Endpoint :** `POST /books`

Un bibliothécaire peut ajouter un livre au catalogue en fournissant `isbn`, `title`,
`author` et `total_copies`.

## Critères d'acceptation
- Une création valide renvoie 201 et le livre créé avec un `id` attribué.
- À la création, `available_copies` est égal à `total_copies`.
- Les espaces en début et fin de `title` et `author` sont supprimés.
- Si `title` ou `author` est absent, vide ou composé uniquement d'espaces : 400.
- `title` et `author` ne peuvent pas dépasser 200 caractères : 400 sinon.
- Un corps absent ou non JSON renvoie 400.
