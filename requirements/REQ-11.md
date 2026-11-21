# REQ-11 — Retour d'un livre et pénalités de retard

**Priorité :** haute · **Endpoint :** `POST /loans/{id}/return`

Le retour accepte facultativement `returned_at` (date ISO, aujourd'hui par défaut).

## Critères d'acceptation
- Un retour à la date d'échéance ou avant ne génère aucune pénalité (`late_fee = 0`).
- Chaque jour de retard coûte 0,50 € ; 1 jour de retard = 0,50 €, 10 jours = 5,00 €.
- La pénalité est plafonnée à 20,00 € par emprunt (ex. 60 jours de retard = 20,00 €).
- La pénalité est ajoutée à `fees_due` du membre.
- Retourner un emprunt déjà retourné renvoie 409 ; un emprunt inexistant renvoie 404.
- Une date de retour antérieure à la date d'emprunt renvoie 400.
