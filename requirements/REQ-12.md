# REQ-12 — Blocage pour pénalités impayées et paiement

**Priorité :** moyenne · **Endpoints :** `POST /loans`, `POST /members/{id}/payments`

## Critères d'acceptation
- Un membre dont `fees_due` est strictement supérieur à 10,00 € ne peut pas emprunter (409).
- Un membre avec exactement 10,00 € de pénalités peut encore emprunter.
- `POST /members/{id}/payments` avec `amount` > 0 diminue `fees_due` et renvoie 200.
- Un montant nul, négatif, non numérique ou supérieur aux pénalités dues renvoie 400.
- Après paiement ramenant `fees_due` à 10,00 € ou moins, l'emprunt redevient possible.
