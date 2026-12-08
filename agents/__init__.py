"""Agents du pipeline QA (architecture multi-agents avec humain dans la boucle).

    Analyste      exigence + RAG (cas validés similaires)        -> cas proposés
    [Humain 1]    accepter / modifier / rejeter chaque cas       -> cas validés (-> Qase)
    Générateur    cas validés + leçons (erreurs passées de l'IA) -> tests pytest, auto-correction
    [Outil]       pytest + couverture + mutmut (déterministe)    -> résultats
    Vérificateur  chaque échec                                   -> bug de l'application ou test faux
    Rapporteur    résultats + verdicts                           -> rapport développeurs + synthèse QA
    [Humain 2]    relecture, modification, approbation           -> rapports publiés
    Mémoire       cas validés, décisions, erreurs de l'IA        -> alimente le RAG
"""
