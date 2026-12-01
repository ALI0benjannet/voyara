"""Module 3 : reformulation facultative des raisons par le LLM (simulé), délai et garde-fous."""

import asyncio

import pytest

from app.llm.base import LLMIndisponible, ReponseLLM
from app.recommandation.reformulation import nombres, reformuler, verifier

PHRASES = ["20 DT par personne, dans votre budget (environ 31,5 DT par activité).", "À 1,3 km du centre de Djerba."]


class FauxLLM:
    def __init__(self, phrases=None, attente=0.0, erreur=None):
        self.phrases, self.attente, self.erreur, self.appels = phrases, attente, erreur, 0

    async def generer(self, messages, **kwargs):
        self.appels += 1
        assert kwargs["usage"] == "reco_reformulation" and kwargs["schema_sortie"]["required"] == ["phrases"]
        if self.attente:
            await asyncio.sleep(self.attente)
        if self.erreur:
            raise self.erreur
        return ReponseLLM(texte="", provider="ollama", modele="qwen2.5:3b", donnees={"phrases": self.phrases})


def test_nombres_normalises():
    assert nombres("31,5 DT et ٢٠ km à 09:00") == nombres("31.5 DT, 20 km, 09:00")


@pytest.mark.anyio
async def test_reformulation_acceptee_si_memes_faits():
    llm = FauxLLM(["Pour 20 DT par personne, c'est dans votre budget (environ 31.5 DT par activité).",
                   "Situé à 1,3 km seulement du centre de Djerba."])
    r = await reformuler(llm, "fr", PHRASES, delai_s=5)
    assert r["repli"] is False and r["provider"] == "ollama" and r["phrases"][1].startswith("Situé")


@pytest.mark.anyio
@pytest.mark.parametrize("proposition, motif", [
    (["Pour 25 DT par personne.", "À 1,3 km du centre."], "un nombre a changé"),
    (["Une seule phrase avec 20 et 31,5 et 1,3."], "nombre de phrases différent"),
    (None, "sortie sans liste de phrases"),
    (["20 31,5", "   "], "phrase vide"),
])
async def test_reformulation_rejetee_garde_les_phrases_d_origine(proposition, motif):
    r = await reformuler(FauxLLM(proposition), "fr", PHRASES, delai_s=5)
    assert r["repli"] is True and r["motif"] == motif and r["phrases"] == PHRASES


@pytest.mark.anyio
async def test_delai_depasse_et_llm_indisponible():
    r = await reformuler(FauxLLM(PHRASES, attente=1.0), "fr", PHRASES, delai_s=0.05)
    assert r["repli"] is True and "délai" in r["motif"]
    r = await reformuler(FauxLLM(erreur=LLMIndisponible("panne", "ollama")), "ar", PHRASES, delai_s=5)
    assert r["repli"] is True and "indisponible" in r["motif"]
    r = await reformuler(None, "en", PHRASES, delai_s=5)
    assert r["repli"] is True


def test_verifier_phrase_trop_longue():
    assert verifier(["20 DT."], ["20 DT. " + "x" * 200]) == "phrase trop longue"
