"""Essai manuel du connecteur Duffel (lot 2) : une vraie recherche en mode test, résumé des offres normalisées.

    cd services\\catalog
    ..\\..\\.venv\\Scripts\\python scripts\\essai_connecteur_duffel.py --taux-date 2026-12-01 --taux EUR=… GBP=… USD=…
    ... --confirmer                                              # lance réellement la recherche
    ... --confirmer --enregistrer tests\\donnees\\duffel\\reelle_tun_dje.json   # + enregistre la réponse

- **Aucun appel réseau sans `--confirmer`** : le script affiche seulement ce qu'il ferait.
- Le jeton est lu dans `services/catalog/.env` (`DUFFEL_TOKEN`) et n'est jamais affiché ni enregistré ; un jeton
  sans préfixe `duffel_test_` est refusé.
- Les taux de change sont ceux de la BCT à la date donnée, fournis par l'équipe (aucune valeur par défaut).
- `--enregistrer` : la première réponse, limitée à `--max-offres` offres (5 par défaut), sans `client_key`,
  avec un champ `_origine` qui dit d'où elle vient. Elle peut ensuite servir de réponse enregistrée aux tests.
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.collecte import SourceDonneesSimple
from app.collecte.connecteurs.duffel import ConnecteurDuffel
from app.collecte.erreurs import ErreurCollecte


def lire_taux(valeurs: list[str]) -> dict[str, float]:
    taux = {}
    for valeur in valeurs:
        devise, _, nombre = valeur.partition("=")
        if not devise or not nombre:
            raise SystemExit(f"taux illisible : {valeur!r} (attendu DEVISE=valeur, ex. EUR=3.4)")
        taux[devise.strip().upper()] = float(nombre.replace(",", "."))
    return taux


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ligne", nargs=2, default=["TUN", "DJE"], metavar=("ORIGINE", "DESTINATION"))
    parser.add_argument("--jours", type=int, default=7, help="date de départ : aujourd'hui + n jours")
    parser.add_argument("--classe", choices=["economy", "business"], default="economy")
    parser.add_argument("--taux-date", type=date.fromisoformat, required=True)
    parser.add_argument("--taux", nargs="+", required=True, help="taux BCT : EUR=… GBP=… (1 unité = x DT)")
    parser.add_argument("--taux-source", default="BCT")
    parser.add_argument("--confirmer", action="store_true", help="lance réellement la recherche Duffel")
    parser.add_argument("--enregistrer", type=Path)
    parser.add_argument("--max-offres", type=int, default=5)
    args = parser.parse_args()

    configuration = {
        "cle_env": "DUFFEL_TOKEN", "lignes": [args.ligne], "jours": [args.jours], "classes": [args.classe],
        "max_requetes": 1,
        "taux_change": {"date": args.taux_date.isoformat(), "source": args.taux_source, "taux": lire_taux(args.taux)},
    }
    print(f"Recherche prévue : {args.ligne[0]} → {args.ligne[1]}, aujourd'hui + {args.jours} j, {args.classe}, "
          f"1 adulte ; taux {args.taux_source} du {args.taux_date:%d/%m/%Y} : {configuration['taux_change']['taux']}")
    if not args.confirmer:
        print("Aucun appel lancé : ajoutez --confirmer pour interroger Duffel (mode test).")
        return 2

    reponses: list[dict] = []
    source = SourceDonneesSimple(id=1, nom="Duffel (essai manuel)", canal="api", configuration=configuration)
    try:
        resultat = ConnecteurDuffel(observer_reponse=reponses.append).collecter_detaille(source)
    except ErreurCollecte as exc:
        print(f"ÉCHEC ({type(exc).__name__}) : {exc}", file=sys.stderr)
        return 1

    print(f"{resultat.requetes} requête(s), {len(resultat.offres)} vol(s) retenu(s), {resultat.nb_rejets} rejet(s)")
    for offre in sorted(resultat.offres, key=lambda o: o.prix_dt):
        d = offre.details
        print(f"  {offre.titre} : {offre.prix_dt:.3f} DT ({d['montant_origine']} {d['devise_origine']}) "
              f"· escales {d['escales']} · expire Duffel {d['offre_expire_le']} · ref {offre.ref_externe}")
    for rejet in resultat.rejets[:10]:
        print(f"  rejet n° {rejet.indice} ({rejet.ref_externe}) : {rejet.motif}")

    if args.enregistrer and reponses:
        brute = reponses[0]
        donnees = brute.get("data", {})
        offres = donnees.get("offers", [])
        donnees.pop("client_key", None)
        donnees["offers"] = offres[: args.max_offres]
        brute = {"_origine": (f"Vraie réponse Duffel (mode test), enregistrée le {date.today():%d/%m/%Y} par "
                              f"scripts/essai_connecteur_duffel.py ; {len(donnees['offers'])} offre(s) gardée(s) "
                              f"sur {len(offres)} ; client_key retiré")} | brute
        args.enregistrer.parent.mkdir(parents=True, exist_ok=True)
        args.enregistrer.write_text(json.dumps(brute, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Réponse enregistrée : {args.enregistrer}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
