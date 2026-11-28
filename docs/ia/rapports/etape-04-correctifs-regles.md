# Étape 04 — Correctifs des règles NLU signalés en démo (sous-tâche)

> Date : 2026-11-28 · Branche : ia/nlu-correctifs (depuis `main`) · Module(s) : 1 (NLU)

## 1. Objectif

Corriger deux erreurs vues sur l'accueil (« Curation intelligente »), quand la réponse vient des
règles (badge « Règles », Ollama au-delà de 25 s) :

- « … avec ma femme et **deux petites enfants** … » : ni le nombre d'enfants ni le total ne sont
  compris. La carte affichait « Famille » et demandait « Combien de personnes voyagent… ? ».
- « **4jrs** », « 4 jr » : l'abréviation n'est pas reconnue, et la durée reste vide.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/app/nlu/regles.py` | modifié | `_JOURS` accepte aussi `jr`, `jrs`, `journee(s)`, `nhar`, `nharat` ; le motif des enfants accepte `petite(s)` en plus de `petit(s)` |
| `services/ai/tests/test_nlu_extraction.py` | modifié | 6 cas ajoutés à `test_regles_cas` : les 2 phrases de la démo, « 4 jr », « 4 journées … mes deux petits enfants », « 5 nhar », et l'excursion « nhar wa7ed » (doit rester 1 jour, 0 nuit) |

## 3. Choix techniques

- **Corriger les règles plutôt que le prompt** : sur ce poste, l'accueil répond surtout par les
  règles, car Ollama dépasse le délai de 25 s de la route. Une correction du prompt n'aurait pas
  changé ces réponses.
- **« nhar » précédé d'un nombre = des jours** (« 5 nhar » → 5). « nhar » seul, ou « nhar wa7ed »,
  reste l'excursion d'une journée (1 jour, 0 nuit), comme le veut le README. Un test vérifie que ce
  cas n'a pas changé.
- **Le résultat officiel de l'étape 4 ne change pas** : les fichiers `docs/ia/resultats/nlu_*`
  correspondent au code du 10/11/2026. Après la correction, je n'ai mesuré que le jeu dev, sans
  rien enregistrer : les fichiers de résultats ont été restaurés. Le jeu test n'a pas été relancé,
  pour tenir l'engagement « dernière évaluation sur le test » de l'étape 4.
- Ces corrections viennent de demandes réelles de l'utilisateur, pas des erreurs du jeu test.

## 4. Vérification

```text
# Reproduction avant correction (règles seules)
« … ma femme et deux petites enfants avec 1200dt » → nb_voyageurs None, nb_enfants None
« … pour 4jrs avec 250 dt »                         → duree_jours None
# Après correction
→ Tunis + Hammamet, 4 jours, 1200 DT, 4 voyageurs (2 adultes, 2 enfants), famille
→ 4 jours, couple, 2 voyageurs, 250 DT

# services\ai : ..\..\.venv\Scripts\python -m pytest -q tests/test_nlu_*.py
129 passed, 5 warnings in 4.10s
# services\ai : ..\..\.venv\Scripts\python -m pytest -q
291 passed, 6 warnings in 8.81s
# services\ai : ..\..\.venv\Scripts\python scripts\evaluer_nlu.py --methode regles --jeu dev
F1 macro 0.997 · F1 micro 0.996 · F1 transport macro 1.000 · micro 1.000
```

## 5. Métriques

- Jeu dev (77 demandes), règles seules : F1 macro **0,997**, identique à la valeur d'avant (aucune
  régression). Le dev ne contient aucune de ces formulations, donc il ne mesure pas le gain.
- Jeu test : non relancé (voir §3).

## 6. Limites, dette technique, risques

- Il s'agit de deux corrections ponctuelles. D'autres variantes courantes sont sûrement mal
  comprises (fautes, abréviations, « mes gosses », « les petits »…). La vraie réponse reste le jeu
  de validation de 20 à 30 demandes prévu dans les pistes NLU.
- Avec Ollama sous 25 s, l'hybride aurait pu combler ces trous : le problème de fond reste la
  latence d'Ollama sur ce poste (prérequis de l'étape 9 : `keep_alive`, préchauffage).

## 7. À vérifier par moi

```powershell
cd services\ai
..\..\.venv\Scripts\python -m pytest -q tests/test_nlu_extraction.py
```

Sur le site (`.\scripts\dev.ps1` puis `cd frontend; npm run dev`), retaper la phrase de la démo. La
carte doit afficher « 4 personnes · 2 adultes · 2 enfants · Famille » et « 4 jours », sans poser de
question sur les voyageurs.

## Complément du 28/11/2026 : « avec un grand taxi »

- **Problème** : « … avec un grand taxi et jaime la plage » → aucun besoin de transport compris.
  Le catalogue n'a pas d'offre « grand taxi » ; sa seule offre avec chauffeur est le transfert.
- **Décision de l'utilisateur** : un grand taxi, ou un taxi privé ou collectif **demandé**, donne
  `transfert = oui` et `voiture = non`. « En taxi » seul (taxis en ville) reste `voiture = non`, sans
  transfert. « On vient en louage » reste un moyen de venir (`vol = non`). La règle est ajoutée au
  README du jeu (§3 Transport). Aucune demande du jeu ne contient « grand taxi » : les annotations
  existantes ne changent pas.
- **Code** : `_TAXI_CHAUFFEUR` dans `regles.py` (fr, darija, arabe, anglais) ; 4 cas ajoutés à
  `test_regles_cas`, dont 2 qui vérifient que « en taxi » et « en louage » n'ont pas changé.
- **Vérification** :
  - ai : 295 passed, 6 warnings ;
  - dev règles : F1 macro 0,997, transport 1,000 (inchangé) ;
  - `comprendre` sur la phrase complète : transfert `oui`, voiture `non`, `budget_inclut_transport`
    `true`, aucun champ manquant, aucune question ;
  - la carte de l'accueil affichera « Transfert · Sans voiture » (libellés déjà présents en fr / en / ar).

## 8. Étape suivante recommandée

Écrire le jeu de validation NLU (pistes NLU), puis reprendre l'étape 5 (recherche sémantique).
