"""Mémoire de l'agent (lot A2) : conversations, messages, versions — base `voyara_ai` réelle,
transaction annulée à la fin de chaque test (conftest)."""

import asyncio
import uuid

import pytest

from app.agent import memoire as m
from app.models import ItineraireVersion
from tests.agent_donnees import contexte_initial, demande_famille, planificateur


def _itineraire(demande=None):
    demande = demande or demande_famille()
    contexte = contexte_initial(demande, transport=False)
    return asyncio.run(planificateur().planifier(demande, contexte)), contexte


def test_conversation_messages_dans_l_ordre_et_historique_limite(db):
    conv = m.creer_conversation(db, langue="ar")
    assert isinstance(conv.id, uuid.UUID) and conv.langue == "ar" and conv.utilisateur_id is None
    for i in range(5):
        m.ajouter_message(db, conv.id, "utilisateur" if i % 2 == 0 else "assistant", f"message {i}")
    m.ajouter_message(db, conv.id, "outil", "résumé", outil_nom="rechercher", donnees={"nb": 3})

    tout = m.historique(db, conv.id)
    assert [x.contenu for x in tout] == [f"message {i}" for i in range(5)] + ["résumé"]
    assert tout[-1].outil_nom == "rechercher" and tout[-1].donnees == {"nb": 3}
    # Les plus récents seulement, toujours du plus ancien au plus récent.
    assert [x.contenu for x in m.historique(db, conv.id, limite=2)] == ["message 4", "résumé"]


def test_langue_inconnue_ramenee_au_francais_et_role_invalide_refuse(db):
    conv = m.creer_conversation(db, langue="darija")
    assert conv.langue == "fr"
    with pytest.raises(ValueError):
        m.ajouter_message(db, conv.id, "systeme", "interdit")


def test_conversation_d_un_compte_invisible_pour_les_autres(db):
    a_moi = m.creer_conversation(db, utilisateur_id=7)
    anonyme = m.creer_conversation(db)
    assert m.obtenir_conversation(db, a_moi.id, utilisateur_id=7).id == a_moi.id
    for intrus in (None, 8):
        with pytest.raises(m.ConversationIntrouvable):
            m.obtenir_conversation(db, a_moi.id, utilisateur_id=intrus)
    assert m.obtenir_conversation(db, str(anonyme.id)).id == anonyme.id  # UUID en texte accepté
    for faux in (uuid.uuid4(), "pas-un-uuid"):
        with pytest.raises(m.ConversationIntrouvable):
            m.obtenir_conversation(db, faux)


def test_reprendre_ou_creer(db):
    nouvelle = m.reprendre_ou_creer(db, None, langue="en", utilisateur_id=3)
    assert nouvelle.langue == "en" and nouvelle.utilisateur_id == 3
    assert m.reprendre_ou_creer(db, nouvelle.id, utilisateur_id=3).id == nouvelle.id


def test_versions_numerotees_et_anciennes_inchangees(db):
    conv = m.creer_conversation(db)
    assert m.derniere_version(db, conv.id) is None
    itin, ctx = _itineraire()
    v1 = m.enregistrer_version(db, conv.id, itin, ctx, "construction")
    autre = demande_famille(duree_jours=2)
    itin2, ctx2 = _itineraire(autre)
    v2 = m.enregistrer_version(db, conv.id, itin2, ctx2, "modification", consigne="plus court",
                               changements={"etapes": []}, base_numero=1)

    assert (v1.numero, v2.numero) == (1, 2)
    assert m.derniere_version(db, conv.id).numero == 2
    relue = m.version(db, conv.id, 1)
    assert relue.itineraire == itin and relue.contexte == ctx and relue.origine == "construction"
    assert m.version(db, conv.id, 2).itineraire.demande.duree_jours == 2
    assert m.version(db, conv.id, 3) is None
    assert [(v["numero"], v["origine"], v["consigne"]) for v in m.lister_versions(db, conv.id)] == [
        (1, "construction", None), (2, "modification", "plus court")]


def test_version_de_base_perimee_refusee_sans_rien_ecrire(db):
    conv = m.creer_conversation(db)
    itin, ctx = _itineraire()
    m.enregistrer_version(db, conv.id, itin, ctx, "construction")
    m.enregistrer_version(db, conv.id, itin, ctx, "modification", base_numero=1)
    with pytest.raises(m.VersionPerimee) as exc:
        m.enregistrer_version(db, conv.id, itin, ctx, "modification", base_numero=1)
    assert (exc.value.attendue, exc.value.derniere) == (1, 2)
    assert db.query(ItineraireVersion).filter_by(conversation_id=conv.id).count() == 2


def test_version_pour_une_conversation_inexistante(db):
    itin, ctx = _itineraire()
    with pytest.raises(m.ConversationIntrouvable):
        m.enregistrer_version(db, uuid.uuid4(), itin, ctx, "construction")
