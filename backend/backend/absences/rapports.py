"""
Export Excel pour la paie et statistiques d'absentéisme (RH).

Les jours sont comptés sur la période demandée (absence à cheval découpée),
dans l'unité du type pour la paie et en jours ouvrables (semaine paramétrée)
pour les statistiques, afin d'additionner des types d'unités différentes.
"""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO

from django.contrib.auth import get_user_model
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from api import organisation as org

from . import calendrier
from .models import ParametresAbsence, TypeAbsence

STATUTS_VALIDES = ('approuvee', 'en_attente_cloture', 'cloturee')
ZERO = Decimal('0')
MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre',
        'novembre', 'décembre']


def absences_periode(du, au, statuts=STATUTS_VALIDES, departement=None):
    """[(demande, absence, type)] des absences qui touchent la période."""
    from demandes.models import Demande
    types = {t.code: t for t in TypeAbsence.objects.all()}
    res = []
    for dem in Demande.objects.filter(type_demande__famille='absence', statut__in=statuts) \
            .select_related('demandeur', 'type_demande', 'departement').order_by('demandeur__nom', 'created_at'):
        a = (dem.donnees or {}).get('absence') or {}
        if not a.get('debut') or not a.get('fin') or a['fin'] < du.isoformat() or a['debut'] > au.isoformat():
            continue
        if departement and getattr(dem.departement, 'pk', None) != int(departement) and not (
                dem.departement and any(x.pk == int(departement) for x in dem.departement.ancetres())):
            continue
        res.append((dem, a, types.get(a.get('type_absence'))))
    return res


def _non_remuneres(jours, t):
    if t is None or t.remuneration == 'maintenue':
        return ZERO
    if t.remuneration == 'sans_solde':
        return jours
    taux = Decimal(str(t.taux_remuneration or 0))
    return (jours * (Decimal('100') - taux) / Decimal('100')).quantize(Decimal('0.01'))


def _entete(ws, colonnes, largeurs):
    ws.append(colonnes)
    for c in ws[1]:
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='1F3A5F')
    for i, l in enumerate(largeurs, start=1):
        ws.column_dimensions[get_column_letter(i)].width = l
    ws.freeze_panes = 'A2'


def export_paie(du, au, departement=None, avec_en_validation=False):
    statuts = STATUTS_VALIDES + (('en_validation',) if avec_en_validation else ())
    params = ParametresAbsence.charger()
    wb = Workbook()
    ws = wb.active
    ws.title = 'Absences'
    _entete(ws, ['Matricule', 'Nom', 'Prénom', 'Département', 'Référence', 'Catégorie', 'Code type', "Type d'absence",
                 'Début', 'Fin', 'Début (période)', 'Fin (période)', 'Jours sur la période', 'Unité', 'Rémunération',
                 '% maintenu', 'Jours non rémunérés', 'Compteur', 'Statut'],
            [12, 18, 18, 22, 18, 24, 18, 30, 11, 11, 13, 13, 12, 16, 20, 10, 12, 18, 14])
    synthese = defaultdict(lambda: {'jours': ZERO, 'non_remuneres': ZERO, 'nb': 0})
    for dem, a, t in absences_periode(du, au, statuts, departement):
        d1 = max(date.fromisoformat(a['debut']), du)
        d2 = min(date.fromisoformat(a['fin']), au)
        jours = calendrier.duree_sur_periode(a, du, au, params=params)
        nr = _non_remuneres(jours, t)
        u = dem.demandeur
        ws.append([u.username, u.nom, u.prenom, getattr(dem.departement, 'libelle_service', ''), dem.reference,
                   dem.type_demande.libelle, a.get('type_absence'), a.get('type_absence_libelle'),
                   date.fromisoformat(a['debut']), date.fromisoformat(a['fin']), d1, d2, float(jours),
                   a.get('unite_libelle', ''), a.get('remuneration_libelle', ''),
                   float(t.taux_remuneration) if t and t.taux_remuneration is not None else None,
                   float(nr), a.get('compteur_libelle', ''), dem.get_statut_display()])
        s = synthese[(u.username, u.nom, u.prenom)]
        s['jours'] += jours
        s['non_remuneres'] += nr
        s['nb'] += 1
    for row in ws.iter_rows(min_row=2, min_col=9, max_col=12):
        for c in row:
            c.number_format = 'DD/MM/YYYY'
    ws2 = wb.create_sheet('Synthèse par salarié')
    _entete(ws2, ['Matricule', 'Nom', 'Prénom', "Nombre d'absences", "Jours d'absence", 'Jours non rémunérés'],
            [12, 18, 18, 16, 16, 18])
    for (m, n, p), s in sorted(synthese.items(), key=lambda x: (x[0][1], x[0][2])):
        ws2.append([m, n, p, s['nb'], float(s['jours']), float(s['non_remuneres'])])
    ws3 = wb.create_sheet('Paramètres')
    ws3.append(['Période', f"du {du:%d/%m/%Y} au {au:%d/%m/%Y}"])
    ws3.append(['Statuts', 'validées' + (' et en cours de validation' if avec_en_validation else '')])
    sortie = BytesIO()
    wb.save(sortie)
    return sortie.getvalue()


def _jours_ouvrables(du, au, params):
    return calendrier.duree(du, au, 'ouvrable', params=params)


def statistiques(du, au, departement=None):
    params = ParametresAbsence.charger()
    actifs = list(get_user_model().objects.filter(is_active=True, is_superuser=False))
    if departement:
        def dans(u):
            dept = org.departement_de(u, au)
            return dept is not None and (dept.pk == int(departement) or any(x.pk == int(departement) for x in dept.ancetres()))
        actifs = [u for u in actifs if dans(u)]
    effectif = len(actifs)
    ouvrables = _jours_ouvrables(du, au, params)
    par_categorie, par_type, par_dept, par_salarie = (defaultdict(lambda: {'jours': ZERO, 'nb': 0}) for _ in range(4))
    # Mois de la période
    mois = []
    m = date(du.year, du.month, 1)
    while m <= au:
        fin_m = (date(m.year + (m.month == 12), m.month % 12 + 1, 1) - timedelta(days=1))
        mois.append((m, fin_m))
        m = fin_m + timedelta(days=1)
    par_mois = {m: ZERO for m, _ in mois}
    total = ZERO
    salaries = set()
    for dem, a, t in absences_periode(du, au, departement=departement):
        jours = calendrier.duree_sur_periode(a, du, au, 'ouvrable', params)
        if not jours:
            continue
        total += jours
        salaries.add(dem.demandeur_id)
        for cle, dico in ((dem.type_demande.libelle, par_categorie), (a.get('type_absence_libelle') or '—', par_type),
                          (getattr(dem.departement, 'libelle_service', '') or '—', par_dept),
                          (f"{dem.demandeur.prenom} {dem.demandeur.nom}".strip(), par_salarie)):
            dico[cle]['jours'] += jours
            dico[cle]['nb'] += 1
        for m, fin_m in mois:
            par_mois[m] += calendrier.duree_sur_periode(a, max(m, du), min(fin_m, au), 'ouvrable', params)

    def lignes(dico, limite=None):
        rangs = sorted(dico.items(), key=lambda x: -x[1]['jours'])
        rangs = rangs[:limite] if limite else rangs
        return [{'libelle': k, 'jours': str(v['jours']), 'nombre': v['nb'],
                 'part': str((v['jours'] * 100 / total).quantize(Decimal('0.1'))) if total else '0'} for k, v in rangs]

    theorique = ouvrables * effectif
    return {
        'du': du.isoformat(), 'au': au.isoformat(), 'unite': 'jours ouvrables',
        'effectif': effectif, 'jours_ouvrables': str(ouvrables), 'jours_absence': str(total),
        'salaries_absents': len(salaries),
        'taux_absenteisme': str((total * 100 / theorique).quantize(Decimal('0.01'))) if theorique else '0',
        'par_categorie': lignes(par_categorie), 'par_type': lignes(par_type), 'par_departement': lignes(par_dept),
        'par_salarie': lignes(par_salarie, 20),
        'par_mois': [{'libelle': f"{MOIS[m.month - 1]} {m.year}", 'jours': str(par_mois[m]),
                      'taux': str((par_mois[m] * 100 / (_jours_ouvrables(max(m, du), min(f, au), params) * effectif))
                                  .quantize(Decimal('0.01'))) if effectif and _jours_ouvrables(max(m, du), min(f, au), params) else '0'}
                     for m, f in mois],
    }
