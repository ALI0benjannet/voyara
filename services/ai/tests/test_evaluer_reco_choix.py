"""Règle de choix du MMR (sous-tâche ia/etape-06-mmr), écrite et testée AVANT la mesure sur la validation."""

from app.recommandation.parametres import lire_parametres, parametres_par_defaut
from scripts.evaluer_reco import (CONFIGS_MMR, PARAMETRES_ETAPE06, SEUIL_EGALITE, choisir_configuration,
                                  parametres_config)


def r(nom, p5, div):
    return {"configuration": nom, "p_at_5": p5, "diversite": div}


def test_seuil_et_configurations_fixes():
    assert SEUIL_EGALITE == 0.04 and list(CONFIGS_MMR) == ["lambda_0.7", "lambda_0.9", "sans_mmr"]


def test_meilleure_precision_nettement_devant():
    assert choisir_configuration([r("lambda_0.7", 0.50, 0.90), r("lambda_0.9", 0.60, 0.70),
                                  r("sans_mmr", 0.70, 0.55)])[0] == "sans_mmr"


def test_egalite_a_0_04_pres_la_plus_diversifiee():
    # 0,66 et 0,70 sont à 0,04 près : λ = 0,9 (plus diversifié) l'emporte sur « sans MMR ».
    assert choisir_configuration([r("lambda_0.7", 0.50, 0.90), r("lambda_0.9", 0.66, 0.70),
                                  r("sans_mmr", 0.70, 0.55)])[0] == "lambda_0.9"


def test_ecart_de_0_06_hors_seuil():
    assert choisir_configuration([r("lambda_0.7", 0.50, 0.90), r("lambda_0.9", 0.64, 0.70),
                                  r("sans_mmr", 0.70, 0.55)])[0] == "sans_mmr"


def test_egalite_complete_garde_la_configuration_actuelle():
    assert choisir_configuration([r("lambda_0.7", 0.60, 0.70), r("lambda_0.9", 0.60, 0.70),
                                  r("sans_mmr", 0.58, 0.50)])[0] == "lambda_0.7"


def test_parametres_par_configuration():
    p = lire_parametres(PARAMETRES_ETAPE06)
    p9, mmr9 = parametres_config(p, "lambda_0.9")
    assert mmr9 is True and p9.mmr.lambda_ == 0.9 and p.mmr.lambda_ == 0.7
    assert parametres_config(p, "sans_mmr")[1] is False


def test_copie_figee_etape06_ne_differe_que_par_lambda_et_version():
    service, etape06 = parametres_par_defaut(), lire_parametres(PARAMETRES_ETAPE06)
    assert service.mmr.lambda_ == 0.9 and etape06.mmr.lambda_ == 0.7
    assert (service.model_dump(exclude={"version", "mmr"}) == etape06.model_dump(exclude={"version", "mmr"}))
    assert service.mmr.model_dump(exclude={"lambda_"}) == etape06.mmr.model_dump(exclude={"lambda_"})
