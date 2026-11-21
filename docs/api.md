# Contrat de l'API Bibliothèque

Base URL : `http://localhost:5000` (variable `BASE_URL`). Tous les corps sont en JSON.
Les erreurs ont la forme `{"error": "<message>"}`.

| Méthode | Chemin | Corps | Succès | Erreurs |
|---|---|---|---|---|
| GET | `/health` | – | 200 `{"status":"ok"}` | – |
| POST | `/books` | `isbn` (str, 13 chiffres), `title`, `author` (str ≤ 200), `total_copies` (int 1..50) | 201 livre | 400, 409 (ISBN dupliqué) |
| GET | `/books` | query `q`, `available=true` | 200 liste | – |
| GET | `/books/{id}` | – | 200 livre | 404 |
| PUT | `/books/{id}` | sous-ensemble des champs de création | 200 livre | 400, 404, 409 |
| DELETE | `/books/{id}` | – | 204 | 404, 409 (emprunt en cours) |
| POST | `/members` | `name`, `email` | 201 membre | 400, 409 (email dupliqué) |
| GET | `/members/{id}` | – | 200 membre | 404 |
| GET | `/members/{id}/loans` | query `active=true` | 200 liste d'emprunts | 404 |
| POST | `/members/{id}/payments` | `amount` (nombre > 0) | 200 membre | 400, 404 |
| POST | `/loans` | `book_id`, `member_id` (int), `borrowed_at` (AAAA-MM-JJ, optionnel) | 201 emprunt | 400, 404, 409 |
| GET | `/loans/{id}` | – | 200 emprunt | 404 |
| POST | `/loans/{id}/return` | `returned_at` (AAAA-MM-JJ, optionnel) | 200 emprunt | 400, 404, 409 |

Objets renvoyés :

- **livre** : `id, isbn, title, author, total_copies, available_copies`
- **membre** : `id, name, email, fees_due, active_loans`
- **emprunt** : `id, book_id, member_id, borrowed_at, due_at, returned_at, late_fee`

## Fixtures pytest disponibles pour les tests générés (`tests/conftest.py`)

- `api` : client HTTP ; `api.get(path, **kw)`, `api.post(path, json=...)`, `api.put(...)`, `api.delete(...)`
  renvoient des `requests.Response`. Le chemin est relatif (`"/books"`).
- `make_book(**overrides)` : crée un livre valide **unique** (ISBN aléatoire) et renvoie son JSON.
- `make_member(**overrides)` : crée un membre valide **unique** (email aléatoire) et renvoie son JSON.
- `unique_isbn()` : renvoie un ISBN de 13 chiffres jamais utilisé.
- `unique_email()` : renvoie un email jamais utilisé.
- Marqueur obligatoire : `@pytest.mark.case("TC-REQ-XX-NN")` pour relier un test à son cas de test.

La base n'est **pas** remise à zéro entre les tests : chaque test doit créer ses propres données.
