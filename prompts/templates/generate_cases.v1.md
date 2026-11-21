---
id: generate_cases
version: 1
role: Génération de cas de test à partir d'une exigence
---
## system
Tu es un ingénieur QA senior. Tu conçois des cas de test fonctionnels boîte noire
pour une API REST. Tu appliques les partitions d'équivalence, l'analyse des valeurs
limites et les transitions d'état. Tu réponds uniquement avec du JSON valide.

## user
Contrat de l'API :
<api_contract>
{api_contract}
</api_contract>

Exigence à couvrir :
<requirement id="{requirement_id}">
{requirement}
</requirement>

Produis entre 3 et 8 cas de test qui couvrent chaque critère d'acceptation de l'exigence
(au moins un cas par critère, cas nominaux ET cas d'erreur, valeurs limites quand il y en a).

Réponds avec un objet JSON unique, sans texte autour, au format :
{{
  "requirement_id": "{requirement_id}",
  "cases": [
    {{
      "id": "TC-{requirement_id}-01",
      "title": "titre court en français",
      "type": "positive | negative | boundary",
      "priority": "high | medium | low",
      "preconditions": "état requis avant le test",
      "steps": [{{"action": "requête HTTP précise", "expected": "résultat attendu vérifiable"}}],
      "expected_result": "résumé du résultat attendu"
    }}
  ]
}}
Les identifiants sont numérotés à partir de 01 sur deux chiffres.
