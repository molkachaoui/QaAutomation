# REQ-06 — Modification et suppression d'un livre

**Priorité :** moyenne · **Endpoints :** `PUT /books/{id}`, `DELETE /books/{id}`

## Critères d'acceptation
- `PUT` accepte une mise à jour partielle (un ou plusieurs champs) et renvoie 200 avec le livre modifié.
- `PUT` avec un corps vide (aucun champ) renvoie 400.
- `PUT` ou `DELETE` sur un livre inexistant renvoie 404.
- `DELETE` d'un livre sans emprunt en cours renvoie 204 ; un `GET` ultérieur renvoie 404.
- `DELETE` d'un livre ayant au moins un emprunt en cours renvoie 409.
