"""Questions du dialogue guidé : champs, priorités, formats et choix proposés (étape 9).

Les textes affichés au voyageur sont traduits côté site (`@voyara/i18n`, fr / en / ar) à partir de
`champ`, `format` et `variante` ; le texte français renvoyé ici sert à Swagger, aux tests et à l'agent.
Les identifiants de choix sont stables : le site les traduit, le serveur les interprète.
"""

from scripts import jeu_nlu

# Ordre d'importance : on ne pose que les premières questions utiles (au plus `DIALOGUE_QUESTIONS_MAX`).
# La ville de départ et la date ne sont demandées que si un vol est voulu (sans elles, pas de recherche de vol).
# Les goûts du voyageur (activités, déplacement, cuisine) passent avant les voyageurs et le budget : ces
# deux-là ont une valeur par défaut sûre (2 adultes, budget libre), annoncée dans le récapitulatif.
PRIORITE = ("destination", "ville_depart", "date_debut", "duree", "activites", "deplacement", "cuisine",
            "voyageurs", "budget")
CHAMPS_VOL = ("ville_depart", "date_debut")

# Formats possibles par champ, dans l'ordre de préférence. Le moteur prend le premier format différent de
# celui de la question précédente : deux questions de suite n'ont jamais la même forme quand c'est possible.
FORMATS: dict[str, tuple[str, ...]] = {
    "destination": ("lieu",),
    "ville_depart": ("lieu",),
    "date_debut": ("date",),
    "duree": ("curseur", "choix_unique"),
    "voyageurs": ("compteurs", "choix_unique"),
    "activites": ("choix_multiple", "texte_libre"),
    "budget": ("curseur", "choix_unique"),
    "deplacement": ("choix_unique", "texte_libre"),  # quiz
    "cuisine": ("texte_libre", "choix_multiple"),
}

THEMES_ACTIVITES = tuple(t for t in jeu_nlu.THEMES if t != "gastronomie")

CHOIX: dict[tuple[str, str], tuple[str, ...]] = {
    ("duree", "choix_unique"): ("2", "3", "4", "5", "7"),
    ("voyageurs", "choix_unique"): ("1+0", "2+0", "2+1", "2+2", "4+0"),
    ("activites", "choix_multiple"): THEMES_ACTIVITES,
    ("budget", "choix_unique"): ("500", "1000", "2000", "4000", "sans_limite"),
    ("deplacement", "choix_unique"): ("a_pied", "voiture", "taxi", "peu_marcher"),
    ("cuisine", "choix_multiple"): ("tunisienne", "poisson", "vegetarienne", "street_food", "gastronomique", "aucune"),
}

BORNES: dict[tuple[str, str], dict[str, float | str]] = {
    ("duree", "curseur"): {"min": 1, "max": 14, "pas": 1, "defaut": 3, "unite": "jours"},
    ("budget", "curseur"): {"min": 100, "max": 10000, "pas": 50, "defaut": 800, "unite": "TND"},
    ("voyageurs", "compteurs"): {"adultes_min": 1, "adultes_max": 20, "enfants_min": 0, "enfants_max": 10},
}

# Deux tournures par champ (variante 0 / 1, alternées selon le numéro de la question).
TEXTES_FR: dict[str, tuple[str, str]] = {
    "destination": ("Où aimeriez-vous partir en Tunisie ?", "Quelle destination vous fait envie ?"),
    "ville_depart": ("De quelle ville partirait votre vol ?", "Votre vol décollerait d'où ?"),
    "date_debut": ("À quelle date souhaitez-vous partir ?", "Quel jour commence votre voyage ?"),
    "duree": ("Combien de jours dure votre séjour ?", "Vous partez pour combien de jours ?"),
    "voyageurs": ("Combien de personnes voyagent ?", "Qui part avec vous ?"),
    "activites": ("Qu'aimeriez-vous faire ? Choisissez une ou plusieurs envies.",
                  "Racontez-moi ce qui vous ferait plaisir sur place."),
    "budget": ("Quel budget total prévoyez-vous ?", "Jusqu'à combien souhaitez-vous dépenser en tout ?"),
    "deplacement": ("Petit quiz : comment préférez-vous vous déplacer sur place ?",
                    "Comment aimeriez-vous vous déplacer : à pied, en voiture, en taxi… ?"),
    "cuisine": ("Une envie côté cuisine ? (couscous, poisson grillé, végétarien…)",
                "Quelles cuisines aimeriez-vous goûter ?"),
}

# Ce que deviennent les choix de cuisine dans la demande (activités souhaitées, utilisées par la recherche).
CUISINES = {
    "tunisienne": "cuisine tunisienne",
    "poisson": "poisson et fruits de mer",
    "vegetarienne": "cuisine végétarienne",
    "street_food": "street food",
    "gastronomique": "restaurant gastronomique",
}

# Mots clés des réponses libres (comparés sans accents ni majuscules), fr / en / ar / darija.
MOTS_CUISINE: dict[str, tuple[str, ...]] = {
    "tunisienne": ("tunisien", "tunisienne", "couscous", "lablabi", "brik", "ojja", "tounsi", "traditionnel",
                   "local", "تونسي", "كسكسي"),
    "poisson": ("poisson", "fruits de mer", "fruit de mer", "seafood", "fish", "hout", "7out", "حوت", "سمك"),
    "vegetarienne": ("vegetarien", "vegetarienne", "vegan", "vegetarian", "نباتي"),
    "street_food": ("street", "sandwich", "fricasse", "mlawi", "chapati", "pas cher", "cheap", "rapide"),
    "gastronomique": ("gastronomique", "raffine", "fine dining", "chef", "etoile"),
    "aucune": ("rien", "peu importe", "aucune", "aucun", "pas de preference", "n'importe", "nimporte", "whatever",
               "no preference", "kif kif", "mouch mohem", "مهم"),
}
MOTS_DEPLACEMENT: dict[str, tuple[str, ...]] = {
    "peu_marcher": ("peu marcher", "moins marcher", "pas trop marcher", "sans marcher", "mobilite reduite",
                    "fauteuil", "less walking", "fatigue", "ma nemchich barcha"),
    "voiture": ("voiture", "car", "location", "louer", "karhba", "كرهبة", "سيارة", "conduire", "drive"),
    "taxi": ("taxi", "transfert", "transfer", "chauffeur", "navette", "تاكسي", "uber", "bolt"),
    "a_pied": ("pied", "marcher", "walk", "walking", "على الأقدام", "a pied", "bel sa9in"),
}
