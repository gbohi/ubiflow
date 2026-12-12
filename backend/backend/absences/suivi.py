"""
Suivi planifié des absences (commande `taches_planifiees`) :
  - droits des compteurs générés pour la journée ;
  - justificatif « au retour » : rappel au salarié `relance_justificatif_jours`
    avant l'échéance, puis, l'échéance passée, rappel au salarié et alerte aux RH
    (si `alerte_rh_justificatif`). Chaque message n'est envoyé qu'une fois.
"""
from datetime import date, timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone

from api import organisation as org
from notifications.models import Notification
from notifications.services import notifier

from . import compteurs
from .acces import ROLE_RH
from .models import ParametresAbsence, TypeAbsence

STATUTS = ('en_validation', 'approuvee', 'en_attente_cloture', 'cloturee')


def destinataires_rh(d=None):
    params = ParametresAbsence.charger()
    users = list(get_user_model().objects.filter(is_active=True, groups__name=ROLE_RH).distinct())
    for r in params.responsabilites_rh.all():
        users += org.titulaires(r, d)
    return users


def echeance_justificatif(demande, t=None):
    """(échéance, type) du justificatif à fournir au retour, ou (None, None)."""
    a = (demande.donnees or {}).get('absence') or {}
    t = t or TypeAbsence.objects.select_related('type_piece').filter(code=a.get('type_absence')).first()
    if t is None or t.justificatif != 'obligatoire' or t.moment_justificatif != 'retour' \
            or t.delai_justificatif_jours is None or not a.get('fin'):
        return None, None
    return date.fromisoformat(a['fin']) + timedelta(days=t.delai_justificatif_jours), t


def justificatif_fourni(demande, t):
    docs = demande.documents.filter(retire=False)
    if t.type_piece_id:
        docs = docs.filter(type_piece_id=t.type_piece_id)
    return docs.exists()


def relancer_justificatifs(d=None):
    from demandes.models import Demande
    d = d or timezone.localdate()
    params = ParametresAbsence.charger()
    if not params.module_actif:
        return 0
    types = {t.code: t for t in TypeAbsence.objects.select_related('type_piece')
             .filter(justificatif='obligatoire', moment_justificatif='retour', delai_justificatif_jours__isnull=False)}
    if not types:
        return 0
    n = 0
    rh = None
    for dem in Demande.objects.filter(type_demande__famille='absence', statut__in=STATUTS).select_related('demandeur'):
        a = (dem.donnees or {}).get('absence') or {}
        t = types.get(a.get('type_absence'))
        if t is None:
            continue
        echeance, _ = echeance_justificatif(dem, t)
        if echeance is None or d < echeance - timedelta(days=params.relance_justificatif_jours) \
                or justificatif_fourni(dem, t):
            continue
        piece = t.type_piece.libelle if t.type_piece else 'justificatif'
        envoyees = set(Notification.objects.filter(demande=dem, evenement__in=(
            'justificatif_rappel', 'justificatif_retard', 'justificatif_alerte_rh')).values_list('evenement', flat=True))
        if d <= echeance and 'justificatif_rappel' not in envoyees:
            notifier([dem.demandeur], 'justificatif_rappel', f"Justificatif à fournir : {dem.reference}",
                     f"Joignez « {piece} » à votre absence avant le {echeance:%d/%m/%Y}.", dem)
            n += 1
        elif d > echeance and 'justificatif_retard' not in envoyees:
            notifier([dem.demandeur], 'justificatif_retard', f"Justificatif en retard : {dem.reference}",
                     f"« {piece} » était attendu au plus tard le {echeance:%d/%m/%Y}. Joignez-le à votre absence.", dem)
            if params.alerte_rh_justificatif:
                rh = rh if rh is not None else destinataires_rh(d)
                notifier(rh, 'justificatif_alerte_rh', f"Justificatif manquant : {dem.reference}",
                         f"{dem.demandeur.prenom} {dem.demandeur.nom} n'a pas fourni « {piece} » "
                         f"(échéance du {echeance:%d/%m/%Y}).", dem)
            n += 1
    return n


def traiter(d=None):
    """Tâche planifiée : droits du jour et relances. Renvoie (comptes actualisés, relances)."""
    return compteurs.actualiser_tous(d), relancer_justificatifs(d)
