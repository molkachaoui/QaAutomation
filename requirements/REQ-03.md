# REQ-03 — Format et unicité de l'ISBN

**Priorité :** haute · **Endpoints :** `POST /books`, `PUT /books/{id}`

## Critères d'acceptation
- L'ISBN doit être une chaîne d'exactement 13 chiffres ; sinon 400
  (12 ou 14 chiffres, lettres, tirets, nombre JSON au lieu de chaîne).
- Deux livres ne peuvent pas avoir le même ISBN : la seconde création renvoie 409.
- Modifier un livre avec l'ISBN d'un autre livre renvoie 409.
