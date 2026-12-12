"""
Absences constatées et régularisation (tout est paramétré) :

  - qui constate : les RH, le N+1 du salarié (si `constat_par_n_plus_1`) et les
    titulaires des responsabilités de `responsabilites_constat` ;
  - le constat est une demande d'un type « constaté », créée pour le salarié
    (demandeur) par le constatant (initiateur) et soumise aussitôt à son circuit ;
  - si le type est régularisable, le salarié dispose de `delai_regularisation_jours`
    (jours calendaires après le constat) pour déposer une demande d'absence
    justifiée sur la même période ; son approbation annule le constat.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from api import organisation as org
from demandes import services
from notifications.services import notifier
from workflow import moteur
from workflow.erreurs import ErreurMetier, Interdit

from . import regles
from .acces import est_rh
from .models import ParametresAbsence, TypeAbsence

STATUTS_CLOS = ('annulee', 'rejetee')


def _par_responsabilite(user, d=None):
    resps = ParametresAbsence.charger().responsabilites_constat.all()
    return any(any(u.pk == user.pk for u in org.titulaires(r, d)) for r in resps)


def constatables(user, d=None):
    """Salariés dont `user` peut constater l'absence."""
    actifs = get_user_model().objects.filter(is_active=True, is_superuser=False).exclude(pk=user.pk) \
        .order_by('nom', 'prenom')
    if est_rh(user, d) or _par_responsabilite(user, d):
        return list(actifs)
    if not ParametresAbsence.charger().constat_par_n_plus_1:
        return []
    return [u for u in actifs if getattr(org.n_plus_1(u, d).responsable, 'pk', None) == user.pk]


def peut_constater(user, salarie, d=None):
    if salarie.pk == user.pk:
        return False
    if est_rh(user, d) or _par_responsabilite(user, d):
        return True
    return ParametresAbsence.charger().constat_par_n_plus_1 and \
        getattr(org.n_plus_1(salarie, d).responsable, 'pk', None) == user.pk


def constater(user, salarie_id, saisie, infos=None):
    """Crée et soumet le constat. Renvoie la demande."""
    if not ParametresAbsence.module_en_service():
        raise Interdit("Le module Absences est désactivé.")
    salarie = get_object_or_404(get_user_model(), pk=salarie_id, is_active=True)
    if not peut_constater(user, salarie):
        raise Interdit("Vous ne pouvez pas constater l'absence de ce collaborateur.")
    t = TypeAbsence.objects.select_related('categorie').filter(
        code=(saisie or {}).get('type_absence'), mode_saisie='constat', actif=True).first()
    if t is None:
        raise ErreurMetier({'absence': {'type_absence': "Choisissez un type d'absence constatée."}})
    absence = regles.normaliser(t.categorie, saisie, complet=True, mode_saisie='constat')
    with transaction.atomic():
        demande = services.creer_brouillon(user, t.categorie, f"{t.libelle} constatée", None, '',
                                           {'absence': absence}, infos, demandeur=salarie)
        demande = services.soumettre(demande, user, infos=infos)
        delai = delai_regularisation(demande)
        texte = (f"{moteur.nom(user)} a constaté une absence du {regles._date(absence['debut']):%d/%m/%Y} "
                 f"au {regles._date(absence['fin']):%d/%m/%Y} ({t.libelle}).")
        if delai:
            texte += f" Vous pouvez la régulariser jusqu'au {delai:%d/%m/%Y} avec une demande d'absence justifiée."
        notifier([salarie], 'absence_constatee', f"Absence constatée : {demande.reference}", texte, demande)
    return demande


def delai_regularisation(constat):
    """Date limite de régularisation (None : non régularisable)."""
    a = (constat.donnees or {}).get('absence') or {}
    t = TypeAbsence.objects.filter(code=a.get('type_absence'), mode_saisie='constat').first()
    if t is None or not t.regularisable:
        return None
    depart = timezone.localdate(constat.soumise_le) if constat.soumise_le else timezone.localdate()
    return depart + timedelta(days=t.delai_regularisation_jours or 0)


def regularisable(constat_id, demandeur, d):
    """(constat, erreur) : le constat que la demande régularise, ou la raison du refus."""
    from demandes.models import Demande
    constat = Demande.objects.filter(pk=constat_id, demandeur=demandeur, type_demande__famille='absence').first()
    a = (constat.donnees or {}).get('absence') or {} if constat else {}
    if constat is None or not a.get('constat'):
        return None, "L'absence à régulariser est introuvable."
    if constat.statut in STATUTS_CLOS:
        return None, f"L'absence constatée {constat.reference} est déjà {constat.get_statut_display().lower()}."
    limite = delai_regularisation(constat)
    if limite is None:
        return None, "Cette absence constatée n'est pas régularisable."
    if d > limite:
        return None, f"Le délai de régularisation a expiré le {limite:%d/%m/%Y}."
    return constat, None


def apres_regularisation(demande, infos=None):
    """Régularisation approuvée : le constat est annulé (et son décompte éventuel recrédité)."""
    from demandes.models import Demande
    from tresorerie.services import annuler_definitivement
    a = (demande.donnees or {}).get('absence') or {}
    if not a.get('regularise'):
        return
    constat = Demande.objects.filter(pk=a['regularise']).first()
    if constat is None or constat.statut in STATUTS_CLOS:
        return
    annuler_definitivement(constat, f"Régularisée par la demande {demande.reference}",
                           f"par la régularisation {demande.reference}", infos=infos)


def a_regulariser(user, d=None):
    """Constats du salarié encore régularisables (accueil, fiche)."""
    from demandes.models import Demande
    d = d or timezone.localdate()
    res = []
    for c in Demande.objects.filter(demandeur=user, type_demande__famille='absence') \
            .exclude(statut__in=STATUTS_CLOS + ('brouillon',)).order_by('-soumise_le'):
        a = (c.donnees or {}).get('absence') or {}
        if not a.get('constat'):
            continue
        limite = delai_regularisation(c)
        if limite and d <= limite and not Demande.objects.filter(
                demandeur=user, donnees__absence__regularise=c.pk).exclude(statut__in=STATUTS_CLOS).exists():
            res.append({'id': c.pk, 'reference': c.reference, 'debut': a.get('debut'), 'fin': a.get('fin'),
                        'type_absence_libelle': a.get('type_absence_libelle'), 'limite': limite.isoformat()})
    return res
