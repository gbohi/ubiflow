"""
Récapitulatif des absences par salarié : total de jours sur une période et,
pour un salarié, la liste de ses absences.

Portée :
  - RH : tous les salariés ;
  - N+1 : lui-même et son équipe en cascade (N+1, N+2…) ;
  - salarié : lui-même.
Une absence confidentielle n'apparaît, pour qui n'en voit pas le détail, que
sous sa catégorie (et ne ressort pas d'un filtre par type ou rémunération).
Les jours non rémunérés (donnée de paie) ne sont donnés qu'aux RH et au salarié.

Jours comptés sur la période en jours ouvrables (comme les statistiques), pour
additionner des types d'unités différentes ; l'absence à cheval est découpée.
"""
from collections import defaultdict
from decimal import Decimal

from django.contrib.auth import get_user_model

from api import organisation as org
from demandes.pour_autrui import equipe
from workflow.erreurs import Interdit

from . import calendrier
from .acces import est_rh, voit_detail
from .models import ParametresAbsence
from .rapports import STATUTS_VALIDES, ZERO, _non_remuneres, absences_periode


def perimetre(user, d):
    """(salariés visibles, portée)."""
    if est_rh(user, d):
        return list(get_user_model().objects.filter(is_active=True, is_superuser=False).order_by('nom', 'prenom')), 'rh'
    collaborateurs = equipe(user, d)
    if collaborateurs:
        return [user] + sorted(collaborateurs, key=lambda u: (u.nom or '', u.prenom or '')), 'equipe'
    return [user], 'soi'


def _dans(dept, departement):
    return dept is not None and (dept.pk == int(departement) or any(x.pk == int(departement) for x in dept.ancetres()))


def _absences(user, ids, du, au, f, params):
    """[(demande, absence, type, détail visible, jours sur la période)] retenues par les filtres."""
    statuts = STATUTS_VALIDES + (('en_validation',) if f.get('en_validation') else ())
    res = []
    for dem, a, t in absences_periode(du, au, statuts):
        if dem.demandeur_id not in ids:
            continue
        if f.get('categorie') and dem.type_demande_id != int(f['categorie']):
            continue
        detail = voit_detail(dem, user)
        if f.get('type_absence') and not (detail and a.get('type_absence') == f['type_absence']):
            continue
        if f.get('remuneration') and not (detail and t is not None and t.remuneration == f['remuneration']):
            continue
        jours = calendrier.duree_sur_periode(a, du, au, 'ouvrable', params)
        if jours:
            res.append((dem, a, t, detail, jours))
    return res


def recapitulatif(user, du, au, f):
    params = ParametresAbsence.charger()
    personnes, portee = perimetre(user, au)
    depts = {u.pk: org.departement_de(u, au) for u in personnes}
    if f.get('departement'):
        personnes = [u for u in personnes if _dans(depts[u.pk], f['departement'])]
    terme = (f.get('search') or '').strip().lower()
    if terme:
        personnes = [u for u in personnes if terme in f"{u.username} {u.prenom} {u.nom}".lower()]
    paie = portee == 'rh'
    cumul = defaultdict(lambda: {'nombre': 0, 'jours': ZERO, 'non_remuneres': ZERO, 'en_validation': ZERO})
    for dem, a, t, detail, jours in _absences(user, {u.pk for u in personnes}, du, au, f, params):
        c = cumul[dem.demandeur_id]
        c['nombre'] += 1
        c['jours'] += jours
        c['non_remuneres'] += _non_remuneres(jours, t)
        if dem.statut == 'en_validation':
            c['en_validation'] += jours
    lignes = []
    for u in personnes:
        c = cumul.get(u.pk)
        if c is None and not f.get('tous'):
            continue
        c = c or cumul.default_factory()
        lignes.append({'id': u.pk, 'matricule': u.username, 'nom': f"{u.prenom} {u.nom}".strip(),
                       'departement': getattr(depts[u.pk], 'libelle_service', ''), 'moi': u.pk == user.pk,
                       'nombre': c['nombre'], 'jours': str(c['jours']), 'en_validation': str(c['en_validation']),
                       'non_remuneres': str(c['non_remuneres']) if (paie or u.pk == user.pk) else None})
    lignes.sort(key=lambda x: (-Decimal(x['jours']), x['nom']))
    return {'du': du.isoformat(), 'au': au.isoformat(), 'unite': 'jours ouvrables', 'portee': portee,
            'paie': paie, 'lignes': lignes,
            'total': {'salaries': sum(1 for x in lignes if x['nombre']), 'nombre': sum(x['nombre'] for x in lignes),
                      'jours': str(sum((Decimal(x['jours']) for x in lignes), ZERO))}}


def detail(user, salarie_id, du, au, f):
    params = ParametresAbsence.charger()
    personnes, portee = perimetre(user, au)
    salarie = next((u for u in personnes if u.pk == int(salarie_id)), None)
    if salarie is None:
        raise Interdit("Collaborateur hors de votre périmètre.")
    paie = portee == 'rh' or salarie.pk == user.pk
    absences = []
    for dem, a, t, voit, jours in _absences(user, {salarie.pk}, du, au, f, params):
        absences.append({
            'id': dem.pk, 'reference': dem.reference, 'categorie': dem.type_demande.libelle,
            'libelle': (a.get('type_absence_libelle') or dem.type_demande.libelle) if voit else dem.type_demande.libelle,
            'confidentiel': bool(a.get('confidentiel')) and not voit,
            'debut': a['debut'], 'fin': a['fin'], 'debut_moment': a.get('debut_moment', 'matin'),
            'fin_moment': a.get('fin_moment', 'soir'), 'duree': a.get('duree'), 'unite_libelle': a.get('unite_libelle', ''),
            'jours_periode': str(jours),
            'remuneration': (a.get('remuneration_libelle') or '') if (voit and paie) else '',
            'non_remuneres': str(_non_remuneres(jours, t)) if paie else None,
            'constat': bool(a.get('constat')), 'statut': dem.statut, 'statut_libelle': dem.get_statut_display(),
        })
    absences.sort(key=lambda x: x['debut'])
    return {'salarie': {'id': salarie.pk, 'matricule': salarie.username, 'nom': f"{salarie.prenom} {salarie.nom}".strip(),
                        'departement': getattr(org.departement_de(salarie, au), 'libelle_service', '')},
            'du': du.isoformat(), 'au': au.isoformat(), 'paie': paie, 'absences': absences,
            'total': str(sum((Decimal(x['jours_periode']) for x in absences), ZERO))}
