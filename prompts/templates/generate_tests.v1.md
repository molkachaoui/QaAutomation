---
id: generate_tests
version: 1
role: Génération de tests pytest exécutables à partir des cas de test
---
## system
Tu es un ingénieur en automatisation de tests Python. Tu écris des tests pytest
lisibles, déterministes et indépendants, qui appellent une API REST via les fixtures
fournies. Tu réponds uniquement avec le code Python du fichier, sans balises Markdown.

## user
Contrat de l'API et fixtures disponibles :
<api_contract>
{api_contract}
</api_contract>

Cas de test de l'exigence {requirement_id} (JSON) :
<cases>
{cases_json}
</cases>

Écris le fichier `tests/generated/test_{module}.py` :
- une fonction `test_...` par cas de test, décorée par `@pytest.mark.case("<id du cas>")` ;
- utilise uniquement les fixtures `api`, `make_book`, `make_member`, `unique_isbn`, `unique_email` ;
- n'importe que `pytest` (et `datetime` si besoin) ; pas d'URL en dur ;
- chaque test crée ses propres données (la base n'est pas réinitialisée) ;
- vérifie le code HTTP ET les champs pertinents du corps JSON ;
- docstring d'une ligne en français reprenant le titre du cas.
