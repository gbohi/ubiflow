"""
Calendrier des absences : chacun voit les absences des personnes que lui
ouvre le paramètre `calendrier_visibilite` (son équipe par défaut : son N+1,
ses collègues de même N+1 et ses collaborateurs) ; les RH voient tout.
Une absence confidentielle n'affiche que sa catégorie ; un type exclu du
calendrier n'est visible que du salarié, de son N+1 et des RH.
"""
from datetime import date

from django.contrib.auth import get_user_model

from api import organisation as org
from api.models import JourFerie

from .acces import est_rh, voit_detail
from .models import ParametresAbsence, TypeAbsence

STATUTS_VALIDES = ('approuvee', 'en_attente_cloture', 'cloturee')


def _actifs():
    return get_user_model().objects.filter(is_active=True, is_superuser=False).order_by('nom', 'prenom')


def personnes_visibles(user, d=None, departement=None):
    """(personnes, rh) : collaborateurs dont `user` voit les absences."""
    params = ParametresAbsence.charger()
    rh = est_rh(user, d)
    actifs = list(_actifs())
    if rh or params.calendrier_visibilite == 'tous':
        personnes = actifs
    elif params.calendrier_visibilite == 'departement':
        dept = org.departement_de(user, d)
        personnes = [u for u in actifs if u.pk == user.pk or (dept and org.departement_de(u, d) == dept)]
    elif params.calendrier_visibilite == 'equipe':
        n1 = {u.pk: getattr(org.n_plus_1(u, d).responsable, 'pk', None) for u in actifs}
        mon_n1 = n1.get(user.pk)
        personnes = [u for u in actifs if u.pk in (user.pk, mon_n1)
                     or n1.get(u.pk) == user.pk or (mon_n1 and n1.get(u.pk) == mon_n1)]
    else:
        personnes = [u for u in actifs if u.pk == user.pk]
    if departement:
        # Le département choisi et ses sous-départements
        def dans(u):
            dept = org.departement_de(u, d)
            return dept is not None and (dept.pk == int(departement)
                                         or any(x.pk == int(departement) for x in dept.ancetres()))
        personnes = [u for u in personnes if dans(u)]
    return personnes, rh


def calendrier(user, du, au, departement=None):
    from demandes.models import Demande
    params = ParametresAbsence.charger()
    personnes, rh = personnes_visibles(user, du, departement)
    ids = {u.pk for u in personnes}
    statuts = STATUTS_VALIDES + (('en_validation',) if params.calendrier_en_attente else ())
    types = {t.code: t for t in TypeAbsence.objects.all()}
    absences = []
    qs = Demande.objects.filter(type_demande__famille='absence', demandeur_id__in=ids, statut__in=statuts) \
        .select_related('type_demande', 'demandeur')
    for dem in qs:
        a = (dem.donnees or {}).get('absence') or {}
        if not a.get('debut') or not a.get('fin') or a['fin'] < du.isoformat() or a['debut'] > au.isoformat():
            continue
        t = types.get(a.get('type_absence'))
        soi = dem.demandeur_id == user.pk
        if t is not None and not t.visible_calendrier and not (soi or rh or getattr(
                org.n_plus_1(dem.demandeur, du).responsable, 'pk', None) == user.pk):
            continue
        detail = voit_detail(dem, user)
        absences.append({
            'id': dem.pk if (soi or rh or dem.cree_par_id == user.pk) else None,
            'reference': dem.reference if (soi or rh) else '',
            'user': dem.demandeur_id, 'debut': a['debut'], 'fin': a['fin'],
            'debut_moment': a.get('debut_moment', 'matin'), 'fin_moment': a.get('fin_moment', 'soir'),
            'categorie': dem.type_demande_id, 'categorie_libelle': dem.type_demande.libelle,
            'couleur': (dem.type_demande.parametres or {}).get('couleur', ''),
            'icone': dem.type_demande.icone,
            'libelle': a.get('type_absence_libelle') if detail else dem.type_demande.libelle,
            'duree': a.get('duree'), 'unite_libelle': a.get('unite_libelle', ''),
            'statut': dem.statut, 'statut_libelle': dem.get_statut_display(),
        })
    depts = {u.pk: org.departement_de(u, du) for u in personnes}
    return {
        'du': du.isoformat(), 'au': au.isoformat(), 'rh': rh,
        'personnes': [{'id': u.pk, 'nom': f"{u.prenom} {u.nom}".strip(), 'matricule': u.username,
                       'departement': getattr(depts[u.pk], 'libelle_service', ''), 'moi': u.pk == user.pk}
                      for u in personnes],
        'absences': sorted(absences, key=lambda x: (x['debut'], x['user'])),
        'feries': [{'date': j.date.isoformat(), 'libelle': j.libelle}
                   for j in JourFerie.objects.filter(date__gte=du, date__lte=au)],
        'jours_ouvrables': params.jours_ouvrables,
        'visibilite': params.get_calendrier_visibilite_display(),
    }
