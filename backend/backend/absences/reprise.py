"""
Reprise des soldes par fichier Excel (ex. soldes de l'ancien système) :
Matricule | Compteur (code) | Solde | Date (facultative, défaut : aujourd'hui) | Motif (facultatif).
Le fichier est d'abord contrôlé ; rien n'est enregistré s'il contient une erreur.
"""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from workflow.erreurs import ErreurMetier

from . import compteurs
from .models import CompteurAbsence

COLONNES = ['Matricule', 'Compteur', 'Solde', 'Date', 'Motif']


def modele():
    wb = Workbook()
    ws = wb.active
    ws.title = 'Soldes'
    ws.append(COLONNES)
    for c in ws[1]:
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='1F3A5F')
    exemple = CompteurAbsence.objects.filter(actif=True).first()
    ws.append(['M001', exemple.code if exemple else 'conges', 12.5, timezone.localdate().strftime('%d/%m/%Y'),
               'Solde au changement de système'])
    for i, l in enumerate([14, 16, 10, 14, 40], start=1):
        ws.column_dimensions[chr(64 + i)].width = l
    ref = wb.create_sheet('Compteurs')
    ref.append(['Code', 'Compteur'])
    for c in CompteurAbsence.objects.filter(actif=True):
        ref.append([c.code, c.libelle])
    sortie = BytesIO()
    wb.save(sortie)
    return sortie.getvalue()


def _date(v):
    if v in (None, ''):
        return timezone.localdate()
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    for fmt in ('%d/%m/%Y', '%Y-%m-%d', '%d-%m-%Y'):
        try:
            return datetime.strptime(str(v).strip(), fmt).date()
        except ValueError:
            pass
    raise ValueError


def importer(fichier, auteur, enregistrer=True):
    """Renvoie {lignes: [...], erreurs: n, enregistre: bool}."""
    try:
        ws = load_workbook(fichier, read_only=True, data_only=True).worksheets[0]
    except Exception:
        raise ErreurMetier("Fichier illisible : utilisez le modèle Excel (.xlsx).")
    rangees = list(ws.iter_rows(values_only=True))
    if not rangees:
        raise ErreurMetier('Le fichier est vide.')
    entetes = [str(x or '').strip().lower() for x in rangees[0]]
    try:
        idx = {c: entetes.index(c.lower()) for c in COLONNES[:3]}
    except ValueError:
        raise ErreurMetier(f"Colonnes attendues : {', '.join(COLONNES)}.")
    i_date = entetes.index('date') if 'date' in entetes else None
    i_motif = entetes.index('motif') if 'motif' in entetes else None
    User = get_user_model()
    comptes = {c.code.lower(): c for c in CompteurAbsence.objects.all()}
    lignes, vus = [], set()
    for n, r in enumerate(rangees[1:], start=2):
        if not any(v not in (None, '') for v in r):
            continue
        val = lambda i: r[i] if i is not None and i < len(r) else None
        matricule = str(val(idx['Matricule']) or '').strip()
        code = str(val(idx['Compteur']) or '').strip().lower()
        ligne = {'ligne': n, 'matricule': matricule, 'compteur': code, 'erreurs': []}
        user = User.objects.filter(username__iexact=matricule).first() if matricule else None
        if user is None:
            ligne['erreurs'].append('Matricule inconnu.')
        else:
            ligne['nom'] = f"{user.prenom} {user.nom}".strip()
        compteur = comptes.get(code)
        if compteur is None:
            ligne['erreurs'].append('Compteur inconnu (voir l\'onglet « Compteurs » du modèle).')
        try:
            solde = Decimal(str(val(idx['Solde'])).replace(',', '.').strip())
            ligne['solde'] = str(solde)
        except (InvalidOperation, TypeError, ValueError):
            solde = None
            ligne['erreurs'].append('Solde invalide.')
        try:
            d = _date(val(i_date))
            ligne['date'] = d.isoformat()
            if d > timezone.localdate():
                ligne['erreurs'].append('La date ne peut pas être dans le futur.')
        except ValueError:
            d = None
            ligne['erreurs'].append('Date invalide (jj/mm/aaaa).')
        cle = (matricule.lower(), code)
        if cle in vus:
            ligne['erreurs'].append('Ligne en double (même matricule et compteur).')
        vus.add(cle)
        ligne['_obj'] = (user, compteur, solde, d, str(val(i_motif) or '').strip())
        lignes.append(ligne)
    erreurs = sum(1 for l in lignes if l['erreurs'])
    fait = False
    if enregistrer and not erreurs and lignes:
        with transaction.atomic():
            for l in lignes:
                user, compteur, solde, d, motif = l['_obj']
                compteurs.reprendre(user, compteur, solde, d, auteur, motif)
        fait = True
    for l in lignes:
        l.pop('_obj')
    return {'lignes': lignes, 'erreurs': erreurs, 'enregistre': fait}
