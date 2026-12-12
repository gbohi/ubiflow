"""Droits propres aux absences : RH (paramétrables), paramétrage du module."""
from api import organisation as org
from api.permissions import get_roles, is_admin

ROLE_RH = 'gestionnaire_rh'


def est_rh(user, d=None):
    """Administrateurs, rôle « Gestionnaire RH » ou titulaires des responsabilités RH paramétrées."""
    if not user or not user.is_authenticated:
        return False
    if is_admin(user) or ROLE_RH in get_roles(user):
        return True
    from .models import ParametresAbsence
    for resp in ParametresAbsence.charger().responsabilites_rh.all():
        if any(u.pk == user.pk for u in org.titulaires(resp, d)):
            return True
    return False


def peut_parametrer(user):
    return bool(user and user.is_authenticated and (is_admin(user) or ROLE_RH in get_roles(user)))


def voit_detail(demande, user):
    """Type et pièces d'une absence confidentielle : le salarié, l'initiateur, les RH."""
    a = (demande.donnees or {}).get('absence') or {}
    if not a.get('confidentiel'):
        return True
    return user.pk in (demande.demandeur_id, demande.cree_par_id) or est_rh(user)
