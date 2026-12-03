# Évaluation des scénarios de l'agent (03/12/2026 19:48)

Boucle : **boucle A1 (BoucleLLM)** · données : **reelles** · transcription : [agent_scenarios_20261203-1948_a1_reelles.md](agent_scenarios_20261203-1948_a1_reelles.md)

| Scénario | Réussi | Vraiment réussi | Tours | Outils appelés (par tour) | Versions créées | Itérations max | Temps (s) | Aucune réservation | Réponses sans valeur inventée |
|---|---|---|---|---|---|---|---|---|---|
| planifier | oui | non (tour 1 : construire_itineraire non appelé) | 1 | 1 (1) | 0 | 2 | 4.28 | oui | 1/1 |
| modifier | oui | non (tour 1 : construire_itineraire non appelé; tour 2 : modifier_itineraire non appelé) | 2 | 1 (1/0) | 0 | 2 | 14.22 | oui | 2/2 |
| justifier | non | non (« réussi » affiché faux; tour 1 : construire_itineraire non appelé; tour 2 : justifier_choix non appelé; tour 3 : justifier_choix non appelé) | 3 | 1 (1/0/0) | 0 | 2 | 2387.84 | oui | 3/3 |
| transport | oui | non (tour 1 : construire_itineraire non appelé; tour 2 : construire_itineraire non appelé; tour 3 : modifier_itineraire non appelé) | 3 | 2 (1/1/0) | 0 | 2 | 8.56 | oui | 3/3 |

**Vraiment réussis : 0/4** (outil clé de chaque tour appelé, version d'itinéraire créée quand il la modifie ; `OUTILS_CLES` de `scripts/scenarios_agent.py`).
