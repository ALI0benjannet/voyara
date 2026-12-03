# Collecte · Lot 5 — Page admin « Sources & collectes »

> Date : 2026-12-03 · Branche : collecte/lot-5-admin-v2 · Module(s) : collecte des offres (catalog), admin Vite

## 1. Objectif

Plan de collecte, §3, lot 5 : une page admin pour gérer la collecte sans terminal.

- **Registre des sources :** ajout, autorisation, fréquence.
- **Historique des collectes.**
- **File des offres en attente :** valider ou rejeter.
- **Bouton « Lancer maintenant ».**

Critères de « fini » (§4) :

- chaque offre montre sa source et sa date de mise à jour ;
- aucun site sans preuve d'autorisation dans le registre de scraping ;
- textes en fr, en et ar.

**Historique.** Une première version datait du 28/11, sur la branche locale `collecte/lot-5-admin`, jamais poussée. Elle reposait sur mes propres modèles et routes « provisoires », écrits avant le contrat du lot 1. Ce lot **reporte les écrans sur le socle d'Ons**, maintenant dans `main`, et supprime tout le côté serveur provisoire.

## 2. Réalisé

| Fichier | Créé / modifié | Rôle (une ligne) |
|---|---|---|
| `frontend/apps/admin/src/features/collecte/api.ts` | créé | client des routes `/api/v1/collecte` du lot 1 ; règles `autorisation`, `peutActiver`, `estPlanifiable`, fréquences, configuration JSON |
| `frontend/apps/admin/src/features/collecte/hooks.ts` | créé | requêtes et mutations (TanStack Query), messages d'erreur du serveur |
| `frontend/apps/admin/src/features/collecte/ui.tsx` | créé | badges (canal, statut, état, autorisation), dates, fréquence, styles communs |
| `frontend/apps/admin/src/pages/SourcesPage.tsx` | créé | registre : fréquence, confiance, preuve d'autorisation et date, activation, création |
| `frontend/apps/admin/src/pages/CollectesPage.tsx` | créé | « Lancer maintenant », compte rendu (7 compteurs), historique filtrable |
| `frontend/apps/admin/src/pages/FileAttentePage.tsx` | créé | file par état (en attente, publiées, rejetées, doublons), valider, rejeter avec motif |
| `frontend/apps/admin/src/app/router.tsx`, `components/AdminLayout.tsx` | modifiés | 3 routes et 3 entrées de menu ; `min-w-0` pour que les tableaux larges défilent (arabe) |
| `frontend/apps/admin/vitest.config.ts`, `package.json`, `frontend/package.json` | créé / modifiés | tests de l'app admin (aucun jusqu'ici) ; `npm test` lance client puis admin |
| `frontend/apps/admin/src/features/collecte/api.test.ts` | créé | 11 tests des règles (autorisation, fréquences, JSON, durée) |
| `frontend/apps/admin/src/pages/collecte.test.tsx` | créé | 9 tests des pages, client HTTP simulé |
| `frontend/packages/i18n/src/locales/{fr,en,ar}/common.json` | modifiés | `admin.collecte.*` et 3 entrées de menu (pluriels arabes complets) |

## 3. Choix techniques

### Routes d'Ons telles quelles, sans couche serveur à moi

- **Retenu :** les écrans appellent directement les routes du lot 1.
- **Écarté : garder mes routes du 28/11.** Elles auraient fait deux tables `sources_donnees`. C'est exactement ce qui a fait échouer 22 tests sur mon poste lors de la relecture de la PR n° 14.
- **Conséquence :** les routes ne renvoient que `source_id`. Le nom de la source est retrouvé dans le registre, déjà chargé par la page.

### Une source de scraping ne s'active qu'avec un accord daté

- **Retenu :** l'activation exige une preuve **et** une date d'accord.
- **Écarté : se contenter d'une preuve non vide.** Le connecteur d'Ons ne vérifie que ça : c'est le point bloquant de ma relecture de la PR n° 14. Les 6 sources réelles contiennent « EN ATTENTE — … ». Le plan (§2) et le relevé d'Ons disent eux-mêmes que des CGU muettes ne valent pas un accord.
- **États affichés :** `accord`, `en_attente` (une mention sans date), `absente`, `non_requise` (partenaire, API).
- **Pour les sources concernées :** les désactiver reste toujours possible, et un bandeau rouge liste les sources actives sans accord daté.
- **Limite :** la règle n'est appliquée que par l'interface. Le serveur accepte encore `actif: true` sans date. Voir §6.

### Pas de fréquence pour les sources partenaires

- **Retenu :** l'interface n'affiche pas de fréquence pour une source partenaire, et ne propose pas de la « lancer ».
- **Pourquoi :** ces sources reçoivent leurs offres, par import ou par l'API du prestataire (lot 3).
- **Côté serveur :** le planificateur sera adapté au lot 3, comme validé dans le plan.

### Preuve d'autorisation sous forme de texte et de date

- **Retenu :** une référence en texte et une date d'accord, comme dans le modèle d'Ons.
- **Écarté : un fichier téléversé.** C'était ma version du 28/11, mais il n'y a ni route ni stockage pour un fichier dans le lot 1.

### Configuration de la source en JSON brut

- **Retenu :** un champ texte JSON, vérifié avant l'envoi (il faut un objet).
- **Écarté : un formulaire propre à chaque connecteur.** Trois connecteurs aux schémas différents (Duffel, API partenaire, scraping) : trop pour un lot M.
- **Secrets :** une clé saisie là est refusée par le serveur (422, `verifier_sans_secret`). L'erreur est affichée telle quelle.

### Fréquences

- **Retenu :** 1 h, 6 h, 12 h, 1 jour ou 7 jours, dans les bornes du serveur (15 min à 7 jours).
- **Valeur hors liste :** une fréquence saisie par script reste proposée.
- **Écarté : « à la demande ».** Le serveur ne l'accepte plus (`frequence_min` est obligatoire).

### Tests de l'app admin

- **Retenu :** vitest ajouté à l'app admin, avec la même configuration que le client et ses alias.
- **Pourquoi :** l'app admin n'avait aucun test jusqu'ici.

## 4. Vérification

Commandes exécutées dans `frontend` :

```
PS> npm run typecheck          # client puis admin
(aucune erreur)
PS> npm test
 Test Files  3 passed (3)
      Tests  24 passed (24)      # client
 Test Files  2 passed (2)
      Tests  20 passed (20)      # admin
```

Mutation : une preuve sans date compte comme un accord → 2 tests en échec (`Tests  2 failed | 18 passed`). Le code a été rétabli.

**Contrat réel avec les routes d'Ons.**

- Le service catalog a été lancé dans le processus, sur une base temporaire vierge `revue_lot5`, supprimée ensuite. L'authentification admin est remplacée comme dans `conftest.py`.
- J'ai envoyé exactement les corps de requête des formulaires :

```
POST source 201 champs = type TS : True
PATCH preuve 200 2026-12-06
POST avec secret 422
POST lancer 200 erreur champs = type TS : True | ConfigurationInvalide : « type_offre » doit valoir l'un de : activite,
GET collectes 200 1
GET offres-importees 200 []
```

**Ce que montre cet essai :**

- les champs renvoyés sont exactement ceux des types TypeScript des pages ;
- une clé dans la configuration est refusée ;
- une collecte en échec est journalisée, sans aucune requête réseau, puisque la configuration est vide.

## 5. Métriques

Non applicable : c'est une interface d'administration.

## 6. Limites, dette technique, risques

- **La règle « accord daté » est appliquée seulement par l'interface.** Le connecteur de scraping, `collecter()` du lot 1, se contente d'une preuve non vide. Les 6 sources réelles « EN ATTENTE » sont actives, et leurs 199 hébergements et 38 activités sont publiés. Il faudra corriger côté serveur (lot 1, Ons, ou petite PR de ma part) : exiger `autorisation_le`, sinon refuser l'activation.
- **« Lancer maintenant » est synchrone.** Un scraping de plusieurs pages, à 5 s d'écart, dépasse les 30 s du gateway, ce qui donne une erreur 504 dans la page. La collecte continue pourtant côté serveur, et apparaît dans l'historique au rafraîchissement.
- **Base de dev de mon poste :** la table `sources_donnees` de ma version du 28/11 y est encore (4 sources de démo, 8 collectes, 3 offres importées, 1 séjour). Son schéma ne correspond pas au lot 1, donc les pages échouent sur ce poste tant qu'elle n'est pas supprimée. Ça ne concerne que mon poste.
- **Captures d'écran :** aucune capture n'a été refaite. Les captures du 28/11 montrent l'ancienne version et ne sont pas reprises.

## 7. À vérifier par moi

1. Avoir une base catalog créée par le lot 1. Sur mon poste, il faut d'abord supprimer les tables de démo du 28/11 (voir §6).
2. Lancer `npm run dev` dans `frontend`, puis ouvrir `http://localhost:5174/admin/sources` avec un compte admin.
3. **Sources :**
   - les 6 sources de scraping d'Ons portent « Accord en attente » et le bandeau rouge les liste ;
   - décocher « Active » les désactive ;
   - les recocher est impossible tant qu'il n'y a pas de date d'accord ;
   - « Preuve d'autorisation » permet de saisir la référence et la date.
4. **Collectes :** choisir une source active, cliquer « Lancer maintenant », puis lire le compte rendu et l'historique.
5. **File d'attente :** valider une offre (elle apparaît sur le site), en rejeter une autre avec un motif.
6. Passer l'admin en arabe : les pages s'affichent de droite à gauche, et les tableaux défilent dans leur cadre.

## 8. Étape suivante recommandée

Lot 3, flux des partenaires : une source `partenaire` par prestataire, avec import CSV/JSON et API avec clé, en passant par le pipeline du lot 1. Ses offres arriveront dans cette file d'attente.
