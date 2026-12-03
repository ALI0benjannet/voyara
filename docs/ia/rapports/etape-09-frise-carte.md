# Étape 09 — Frise complète et carte de l'itinéraire

> Date : 2026-12-03 · Branche : ia/etape-09-frise (depuis ia/etape-09-dialogue-guide) · Module(s) : 4 et 5
> (itinéraire), 6 (versions de l'agent), site client

## 1. Objectif

À partir de la demande produite par le dialogue guidé d'Ons, afficher l'itinéraire complet :

- une frise jour par jour, avec le nom de chaque étape (activités, vols, voiture, transferts) ;
- une carte des étapes (aéroport et trajets) ;
- le budget détaillé par poste.

Critère de « fini » :

- chaque étape affichée porte son vrai nom quand il est connu ;
- aucun nom ni aucune position n'est inventé ;
- la frise reste complète après une modification par l'agent ;
- les textes existent en fr, en et ar.

Hors de ce lot (autres morceaux de l'étape 9) : le chat de l'agent en flux sur la page, le partage et les retours du voyageur.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `services/ai/app/itineraire/modeles.py` | modifié | `Etape` : champs facultatifs `nom`, `latitude`, `longitude` (ajouts au contrat O1) |
| `services/ai/app/itineraire/lieux_etapes.py` | créé | `nommer_etapes` (noms et positions après la planification), `SourceAeroports` (POI `aeroport`) |
| `services/ai/app/itineraire/construction.py` | modifié | appel de `nommer_etapes` en fin de `construire` ; position de l'hébergement dans le résumé |
| `services/ai/app/itineraire/schemas.py` | modifié | `HebergementRetenu` : `latitude`, `longitude` |
| `services/ai/app/itineraire/routes.py`, `app/agent/outils_itineraire.py` | modifiés | passent les aéroports à `construire` |
| `services/ai/app/agent/modifications.py`, `outils_memoire.py` | modifiés | une version modifiée par l'agent est nommée elle aussi |
| `services/ai/app/main.py` | modifié | `app.state.aeroports = SourceAeroports(SessionLocal)` |
| `services/ai/tests/test_itineraire_lieux.py` | créé | 14 tests (22 cas avec les 3 planificateurs) |
| `services/ai/tests/test_agent_modifications.py` | modifié | une version « moins marcher » garde noms et positions |
| `services/ai/tests/test_itineraire_modeles.py`, `test_itineraire_reference.py` | modifiés | contrat : nouveaux champs |
| `frontend/apps/client/src/features/ai/frise.ts` | créé | calculs purs : repères par jour, regroupement d'un même lieu, trajets, durées |
| `frontend/apps/client/src/features/ai/planifier.ts` | modifié | types complets de la réponse (`nom`, positions, postes du budget, offres de transport) |
| `frontend/apps/client/src/components/planifier/FriseItineraire.tsx` | créé | frise, hébergement, budget par poste, avertissements ; sélection partagée avec la carte |
| `frontend/apps/client/src/components/planifier/CarteItineraire.tsx` (+ `Loader`) | créé | carte MapLibre : repères numérotés, trajets par jour, hébergement |
| `frontend/apps/client/src/components/map/libelles.ts` | créé | fond de carte et langue des libellés, partagés avec `ActivityMap` |
| `frontend/apps/client/src/components/map/map-theme.css` | modifié | style des repères (dont mouvement réduit) |
| `frontend/apps/client/src/components/home/GuidedConversation.tsx` | modifié | `FriseItineraire` remplace l'itinéraire compact |
| `frontend/packages/i18n/src/locales/{fr,en,ar}/common.json` | modifiés | 36 textes par langue (moments, durées, repas, carte, budget) |
| `frontend/apps/client/src/features/ai/frise.test.ts`, `components/planifier/FriseItineraire.test.tsx` | créés | 17 tests |

## 3. Choix techniques

### Noms et positions portés par l'étape elle-même

- **Retenu :** l'étape porte elle-même son nom et sa position. Elle est enregistrée telle quelle dans les versions de l'agent (lot A2) : après « je préfère moins marcher », la frise reste nommée.
- **Écarté : un dictionnaire `lieux` à part dans la réponse.** Il ne touchait pas au contrat O1, mais les versions de l'agent n'auraient plus eu de noms.
- **Écarté : des appels du site à catalog pour chaque étape.** Il aurait fallu N requêtes, et les POI (plages) ne sont pas dans catalog.
- **Validation :** choix validé par l'étudiant. Il est signalé à Ons, propriétaire du contrat O1.

### Remplissage après la planification

- **Retenu :** `nommer_etapes` complète l'itinéraire après la planification, à partir des faits déjà chargés (candidats, offres de transport).
- **Écarté : modifier le solveur et la simulation.** Il aurait fallu toucher deux planificateurs (lot O2), et le repli du solveur sur la simulation aurait pu perdre les noms.

### Position des aéroports : POI `aeroport` du service `ai`

- **Retenu :** les POI `aeroport` du service `ai` (étape 2-bis, OpenStreetMap).
- **Écarté : le référentiel `AEROPORTS_REFERENCE` de catalog.** Il n'a pas de coordonnées.
- **Fonctionnement :** les aéroports sont chargés une fois. Une liste vide est rechargée à la demande suivante, au cas où la base n'était pas encore remplie au démarrage.

### Quelle position pour un vol

- **Retenu :** l'aéroport côté destination, c'est-à-dire l'arrivée de l'aller et le départ du retour. Le voyageur regarde la carte de son séjour.
- **Écarté : un repère à Tunis.** Il aurait élargi la carte à tout le pays pour un seul point.

### Repas sans nom ni position

- **Retenu :** ni nom ni position pour les repas. Le site les nomme « déjeuner » ou « dîner » dans la langue du voyageur.
- **Pourquoi :** le planificateur n'en retient qu'un forfait (`source: "forfait"`), sans restaurant. Afficher un restaurant serait une invention.

### Un repère par lieu et par jour

- **Retenu :** un seul repère par lieu et par jour. Le vol, la prise de voiture et le transfert au même aéroport se superposaient.
- **Numérotation :** les numéros recommencent à 1 chaque jour, et chaque jour a sa couleur.
- **Écarté : une numérotation continue sur tout le voyage.** Elle est moins lisible.

### Couleurs des jours

- **Retenu :** des valeurs fixes, contrastées sur fond clair et sombre.
- **Pourquoi :** MapLibre ne lit pas les variables CSS dans `paint`.

### Fond de carte

- **Retenu :** le même fond que la carte du catalogue (OpenFreeMap, libellés dans la langue du site), extrait dans `map/libelles.ts`, sans recopie.

## 4. Vérification

Service `ai` (`services/ai`, conteneur `postgres-ai` démarré) :

```
PS> ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider tests/test_itineraire_lieux.py
......................                                                   [100%]
22 passed in 1.60s

PS> ..\..\.venv\Scripts\python -m pytest -q -p no:cacheprovider
772 passed, 1 skipped, 23 warnings in 30.61s
```

Avant la mise à jour des deux tests de contrat, la suite avait 2 échecs attendus :

- `test_contrat_champs_exacts` : liste exacte des champs d'`Etape` ;
- `test_endpoint_nom_de_l_hebergement_et_des_offres` : dictionnaire exact de l'hébergement.

Les deux tests ont été mis à jour, avec un commentaire qui marque les ajouts de l'étape 9.

Site client (`frontend/apps/client`) :

```
PS> npx vitest run
 Test Files  5 passed (5)
      Tests  41 passed (41)
PS> npx tsc --noEmit
(aucune erreur)
```

Mutations, pour vérifier que les tests du site détectent une régression :

- un repère cliqué choisit la 2ᵉ étape au lieu de la 1ʳᵉ : 1 test en échec ;
- plus aucun regroupement d'un même lieu : 3 tests en échec.

Le code a été rétabli après chaque mutation.

Essai réel de `POST /api/ai/itineraire`, dans le processus, avec :

- le service démarré (lifespan) et la base de dev ;
- les sources de démonstration de `tests/` ;
- le solveur CP-SAT ;
- les aéroports chargés au préalable par `scripts/collecter_pois.py --aeroports` (10 aéroports, OpenStreetMap).

Extrait de la sortie :

```
HTTP 200 planificateur PlanificateurCPSAT
2026-12-10 11:15 vol              Nouvelair BJ214 (TUN → DJE) 33.8749653 10.7740064
2026-12-10 12:45 location_voiture Djerba Cars 33.8749653 10.7740064
2026-12-10 14:30 activite         Synagogue de la Ghriba 33.814 10.859
2026-12-10 19:30 repas            None None None
2026-12-11 09:00 activite         Musée du patrimoine de Djerba 33.731 10.862
2026-12-12 14:30 activite         Après-midi plage à Sidi Mahrez 33.853 10.995
2026-12-13 14:00 vol              Nouvelair BJ215 (DJE → TUN) 33.8749653 10.7740064
```

Avant le chargement des aéroports, la table `pois` de la base de dev était vide. Les vols avaient alors leur nom, mais pas de position, comme prévu (aucune position inventée).

## 5. Métriques

Non applicable : affichage et enrichissement, sans modèle ni classement nouveau.

Jeu de l'essai réel :

- scénario n° 4 de l'agent (Tunis → Djerba, 4 jours, 1 200 DT à deux, avion et voiture) ;
- sources de démonstration de `tests/` ;
- 10 aéroports OpenStreetMap.

## 6. Limites, dette technique, risques

- **La position des aéroports dépend des POI.** Sur un poste où `collecter_pois.py --aeroports` n'a jamais tourné, les vols, les transferts et la voiture n'apparaissent pas sur la carte. Ils restent dans la frise.
- **Les transferts n'ont pas d'adresse d'hôtel.** Ils sont placés à l'aéroport. Le trajet aéroport → hôtel n'est pas tracé, faute d'adresse dans l'offre.
- **Les trajets sont des segments droits** entre les repères, en pointillés, et non un itinéraire routier. C'est assumé : aucun service de calcul d'itinéraire n'est branché.
- **Contrat O1 étendu.** Le JSON d'une étape a 3 champs de plus que le §5 de `plan-optimisation-agent.pdf`. C'est à reporter dans le document d'équipe.
- **Non vérifié dans un navigateur réel.** La carte, MapLibre dans jsdom, est testée par une doublure. Je n'ai pas observé le rendu des tuiles, des repères ni de la mise en page de droite à gauche (RTL) dans un navigateur. Voir §7.

## 7. À vérifier par moi

1. Démarrer `postgres-ai`, puis lancer une fois `..\..\.venv\Scripts\python scripts\collecter_pois.py --aeroports` (dans `services\ai`).
2. Démarrer catalog, ai et le gateway, puis le site (`npm run dev` dans `frontend`).
3. Sur l'accueil, faire le dialogue (par exemple Djerba, 4 jours, en couple, avion et voiture), puis cliquer « Construire l'itinéraire ». Vérifier :
   - les noms des activités et des vols dans la frise ;
   - les repères numérotés de chaque jour sur la carte ;
   - un seul repère à l'aéroport le jour de l'arrivée.
4. Cliquer une étape : son repère grossit et la carte se centre dessus. Cliquer un repère : l'étape est surlignée dans la frise.
5. Passer le site en arabe : la frise s'affiche de droite à gauche, et les libellés de la carte sont en arabe quand OpenStreetMap les connaît.

## 8. Étape suivante recommandée

Il reste trois morceaux de l'étape 9 :

- le chat de l'agent en flux sur la même page, avec `POST /api/ai/agent/messages` (lot A3). Un événement `itineraire_mis_a_jour` pourra alimenter directement `FriseItineraire`, puisque les versions portent maintenant les noms ;
- le partage de l'itinéraire ;
- les retours du voyageur.
