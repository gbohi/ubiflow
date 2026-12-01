"""
Demande initiée pour autrui (web) :
  - le N+1 initie pour toute son équipe, en cascade (collaborateurs dont il est
    le N+1, le N+2, … en remontant la chaîne hiérarchique) ;
  - les titulaires des responsabilités DG et DAF initient pour tout le monde ;
  - plusieurs collaborateurs à la fois : une demande par personne, liées par une
    référence de groupe ; les frais communs (véhicule, péage…) sont portés par un
    seul collaborateur désigné ;
  - l'étape de l'initiateur dans le circuit est validée automatiquement (moteur) ;
  - l'initiateur et le collaborateur corrigent ; clôture et rapport restent au collaborateur.
"""
import secrets

from django.contrib.auth import get_user_model
from django.utils import timezone

from api import organisation as org
from notifications.services import notifier
from workflow import moteur
from workflow.erreurs import ErreurMetier, Interdit

from . import services

RESPONSABILITES_GLOBALES = ('DG', 'DAF')
PROFONDEUR_MAX = 12


def initie_pour_tous(user, d=None):
    return any(a.responsabilite.code in RESPONSABILITES_GLOBALES for a in org.responsabilites_de(user, d))


def _actifs():
    # Comptes techniques (super-utilisateurs) exclus
    return get_user_model().objects.filter(is_active=True, is_superuser=False).order_by('nom', 'prenom')


def equipe(user, d=None):
    """Collaborateurs dont `user` est le N+1, le N+2… (chaîne hiérarchique en cascade)."""
    d = org.normaliser_date(d)
    cache, resultat = {}, []

    def superieur(u):
        if u.pk not in cache:
            cache[u.pk] = org.n_plus_1(u, d).responsable
        return cache[u.pk]

    for u in _actifs().exclude(pk=user.pk):
        courant, vus = u, set()
        for _ in range(PROFONDEUR_MAX):
            courant = superieur(courant)
            if courant is None or courant.pk in vus:
                break
            if courant.pk == user.pk:
                resultat.append(u)
                break
            vus.add(courant.pk)
    return resultat


def beneficiaires_possibles(user, d=None):
    """Collaborateurs pour lesquels `user` peut initier une demande (lui-même exclu)."""
    if initie_pour_tous(user, d):
        return list(_actifs().exclude(pk=user.pk))
    return equipe(user, d)


def _groupe():
    return f"G-{timezone.localdate():%y%m%d}-{secrets.token_hex(2).upper()}"


def creer(initiateur, type_demande, beneficiaires, porteur=None, objet='', montant_demande=None, devise='',
          donnees=None, soumettre=False, infos=None):
    """
    Crée une demande par bénéficiaire (et la soumet si demandé). Renvoie
    (groupe, [{demande, erreur}]) : une soumission refusée laisse le brouillon.
    """
    if type_demande.parametres and type_demande.parametres.get('parent'):
        raise ErreurMetier("Ce type de demande se rattache à une demande existante : il ne s'initie pas pour autrui.")
    ids = list(dict.fromkeys(int(b) for b in beneficiaires or []))
    if not ids:
        raise ErreurMetier({'beneficiaires': 'Choisissez au moins un collaborateur.'})
    autorises = {u.pk: u for u in beneficiaires_possibles(initiateur)}
    autorises[initiateur.pk] = initiateur      # il peut s'inclure dans le groupe
    refuses = [i for i in ids if i not in autorises]
    if refuses:
        raise Interdit("Vous ne pouvez pas initier de demande pour certains des collaborateurs choisis.")
    groupe = _groupe() if len(ids) > 1 else ''
    mission = (donnees or {}).get('mission')
    porteur_id = None
    if groupe and mission is not None:
        porteur_id = int(porteur) if porteur else None
        if porteur_id not in ids:
            raise ErreurMetier({'porteur_frais': 'Désignez le collaborateur qui porte les frais communs.'})
    nom_porteur = moteur.nom(autorises[porteur_id]) if porteur_id else ''
    resultats = []
    for i in ids:
        contenu = dict(donnees or {})
        if mission is not None and porteur_id and i != porteur_id:
            contenu['mission'] = {**mission, 'frais_communs_portes_par': nom_porteur,
                                  'frais': [f for f in mission.get('frais') or [] if not f.get('commun')]}
        elif mission is not None:
            contenu['mission'] = {**mission, 'frais_communs_portes_par': ''}
        beneficiaire = autorises[i]
        demande = services.creer_brouillon(initiateur, type_demande, objet, montant_demande, devise, contenu, infos,
                                           demandeur=beneficiaire, groupe=groupe,
                                           porte_frais_communs=(i == porteur_id))
        if beneficiaire.pk != initiateur.pk:
            notifier([beneficiaire], 'demande_initiee', f"Demande initiée pour vous : {type_demande.libelle}",
                     f"{moteur.nom(initiateur)} a initié la demande « {demande.objet} » pour vous.", demande)
        erreur = None
        if soumettre:
            try:
                demande = services.soumettre(demande, initiateur, infos=infos)
            except (ErreurMetier, Interdit) as e:
                erreur = e.detail
        resultats.append({'demande': demande, 'erreur': erreur})
    return groupe, resultats


def portee_frais_communs(demande):
    """Nom du collaborateur qui porte les frais communs, si ce n'est pas le demandeur (sinon '')."""
    if not demande.groupe or demande.porte_frais_communs:
        return ''
    porteur = type(demande).objects.filter(groupe=demande.groupe, porte_frais_communs=True) \
        .select_related('demandeur').first()
    return moteur.nom(porteur.demandeur) if porteur else ''
