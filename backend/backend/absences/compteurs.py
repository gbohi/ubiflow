"""
Compteurs d'absence : le solde d'une période est la somme de ses mouvements.

Les mouvements automatiques (dotation de la période, acquisition de chaque mois
de présence révolu, majoration d'ancienneté, report ou expiration du reliquat)
sont générés à la demande par `actualiser`, à partir de la date de début du
compteur ; chacun porte une clé unique, ils ne sont donc jamais créés deux fois.
Les absences approuvées sont décomptées de la période en cours au moment de
l'approbation ; leur annulation recrédite le compteur.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from .models import MouvementCompteur, ParametresAbsence

ZERO = Decimal('0')


def _ajouter_mois(d, n):
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    jours = [31, 29 if (y % 4 == 0 and y % 100 != 0) or y % 400 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    return date(y, m, min(d.day, jours[m - 1]))


def mois_entre(debut, fin):
    """Mois révolus entre deux dates."""
    if not debut or fin < debut:
        return 0
    n = (fin.year - debut.year) * 12 + fin.month - debut.month
    return n - 1 if fin.day < debut.day else n


def periode_de(compteur, user, d):
    """Début de la période de droits contenant d."""
    if compteur.periode == 'mois':
        m = compteur.mois_debut or 1
        return date(d.year if d.month >= m else d.year - 1, m, 1)
    if compteur.periode == 'anniversaire' and getattr(user, 'date_embauche', None):
        e = user.date_embauche
        n = (d.year - e.year) - (1 if (d.month, d.day) < (e.month, e.day) else 0)
        return _ajouter_mois(e, 12 * max(n, 0)) if d >= e else e
    return date(d.year, 1, 1)


def fin_de(debut_periode):
    return _ajouter_mois(debut_periode, 12) - timedelta(days=1)


def majoration(compteur, user, d):
    """Jours de majoration d'ancienneté à la date d (le palier le plus élevé atteint)."""
    if not getattr(user, 'date_embauche', None):
        return ZERO
    annees = mois_entre(user.date_embauche, d) // 12
    jours = [m.jours for m in compteur.majorations.all() if annees >= m.anciennete_annees]
    return max(jours) if jours else ZERO


def ouverture_droits(compteur, user):
    """Date à partir de laquelle le salarié a des droits sur ce compteur (None : jamais / inconnue)."""
    embauche = getattr(user, 'date_embauche', None)
    if compteur.anciennete_min_mois and not embauche:
        return None
    debut = compteur.date_debut or (embauche or date.today())
    if embauche:
        debut = max(debut, _ajouter_mois(embauche, compteur.anciennete_min_mois))
    return debut


def _creer(user, compteur, periode, d, nature, jours, cle, motif, existantes=None):
    if not jours or (existantes is not None and cle in existantes):
        return
    try:
        with transaction.atomic():
            MouvementCompteur.objects.create(user=user, compteur=compteur, periode=periode, date=d, nature=nature,
                                             jours=jours, cle=cle, motif=motif[:255])
    except IntegrityError:
        pass   # déjà généré (clé unique)


def total(user, compteur, periode, jusqua=None):
    """Solde de la période (au plus tard à la date jusqua si elle est donnée)."""
    qs = MouvementCompteur.objects.filter(user=user, compteur=compteur, periode=periode)
    if jusqua:
        qs = qs.filter(date__lte=jusqua)
    return qs.aggregate(t=Sum('jours'))['t'] or ZERO


def actualiser(user, compteur, d=None):
    """Génère les mouvements automatiques jusqu'à la date d (idempotent)."""
    d = d or timezone.localdate()
    ouverture = ouverture_droits(compteur, user)
    if not compteur.actif or ouverture is None or ouverture > d:
        return
    existantes = set(MouvementCompteur.objects.filter(user=user, compteur=compteur).exclude(cle='')
                     .values_list('cle', flat=True))
    p = periode_de(compteur, user, ouverture)
    precedente = None
    while p <= d:
        if precedente is not None and not {f'report:{p}', f'expiration:{precedente}'} <= existantes:
            reliquat = total(user, compteur, precedente)
            if reliquat:
                reporte = reliquat
                if reliquat > 0:
                    reporte = min(reliquat, compteur.report_max) if compteur.report_autorise and \
                        compteur.report_max is not None else (reliquat if compteur.report_autorise else ZERO)
                _creer(user, compteur, p, p, 'report', reporte, f'report:{p}', f"Report de la période du {precedente:%d/%m/%Y}", existantes=existantes)
                _creer(user, compteur, precedente, fin_de(precedente), 'expiration', -reliquat, f'expiration:{precedente}',
                       'Clôture de la période' + (' (reliquat non reporté)' if reporte != reliquat else ''),
                       existantes=existantes)
        debut_droits = max(p, ouverture)
        if compteur.mode == 'dotation':
            _creer(user, compteur, p, debut_droits, 'dotation', compteur.droit, f'dotation:{p}',
                   f"Dotation de la période du {p:%d/%m/%Y}", existantes=existantes)
        else:
            m = date(debut_droits.year, debut_droits.month, 1)
            fin_p = fin_de(p)
            while m <= fin_p:
                fin_mois = _ajouter_mois(m, 1) - timedelta(days=1)
                if fin_mois > d:
                    break
                if fin_mois >= debut_droits:
                    _creer(user, compteur, p, fin_mois, 'acquisition', compteur.droit, f'acquisition:{m:%Y-%m}',
                           f"Acquisition de {m:%m/%Y}", existantes=existantes)
                m = _ajouter_mois(m, 1)
        _creer(user, compteur, p, debut_droits, 'majoration', majoration(compteur, user, p), f'majoration:{p}',
               "Majoration d'ancienneté", existantes=existantes)
        precedente, p = p, _ajouter_mois(p, 12)


def en_attente(user, compteur, sauf=None):
    """Jours demandés sur ce compteur et encore en cours de validation."""
    from demandes.models import Demande, StatutDemande
    qs = Demande.objects.filter(demandeur=user, type_demande__famille='absence', statut=StatutDemande.EN_VALIDATION)
    if sauf is not None:
        qs = qs.exclude(pk=sauf)
    jours = ZERO
    for dem in qs:
        a = (dem.donnees or {}).get('absence') or {}
        if a.get('compteur') == compteur.code:
            jours += Decimal(str(a.get('duree') or 0))
    return jours


def situation(user, compteur, d=None, sauf=None):
    """Solde de la période en cours, jours en attente de validation et disponible."""
    d = d or timezone.localdate()
    actualiser(user, compteur, d)
    p = periode_de(compteur, user, d)
    solde = total(user, compteur, p)
    attente = en_attente(user, compteur, sauf)
    return {'compteur': compteur.code, 'libelle': compteur.libelle, 'unite': compteur.unite,
            'unite_libelle': compteur.get_unite_display(), 'periode_debut': p.isoformat(),
            'periode_fin': fin_de(p).isoformat(), 'solde': str(solde), 'en_attente': str(attente),
            'disponible': str(solde - attente), 'ouvert': ouverture_droits(compteur, user) is not None
            and ouverture_droits(compteur, user) <= d}


def decompter(demande, auteur=None):
    """Absence approuvée : prise sur le compteur de son type (période en cours)."""
    a = (demande.donnees or {}).get('absence') or {}
    compteur = _compteur(a)
    if compteur is None or not compteur.actif or not ParametresAbsence.soldes_en_service() \
            or MouvementCompteur.objects.filter(demande=demande, nature='prise').exists():
        return
    d = timezone.localdate()
    actualiser(demande.demandeur, compteur, d)
    MouvementCompteur.objects.create(
        user=demande.demandeur, compteur=compteur, periode=periode_de(compteur, demande.demandeur, d), date=d,
        nature='prise', jours=-Decimal(str(a.get('duree') or 0)), demande=demande, auteur=auteur,
        motif=f"{demande.reference} — {a.get('type_absence_libelle', '')}"[:255])


def recrediter(demande, auteur=None, motif=''):
    """Absence annulée après approbation : la prise est recréditée (une seule fois)."""
    prises = MouvementCompteur.objects.filter(demande=demande, nature='prise')
    if not prises.exists() or MouvementCompteur.objects.filter(demande=demande, nature='annulation').exists():
        return
    for m in prises:
        MouvementCompteur.objects.create(user=m.user, compteur=m.compteur, periode=m.periode,
                                         date=timezone.localdate(), nature='annulation', jours=-m.jours,
                                         demande=demande, auteur=auteur,
                                         motif=(motif or f"Annulation de {demande.reference}")[:255])


def _compteur(absence):
    from .models import CompteurAbsence
    code = absence.get('compteur')
    return CompteurAbsence.objects.filter(code=code).first() if code else None


def ajuster(user, compteur, jours, motif, auteur, d=None, nature='ajustement'):
    """Ajustement manuel (RH) de la période en cours : +/- jours, motif obligatoire."""
    from workflow.erreurs import ErreurMetier
    motif = (motif or '').strip()
    if not motif:
        raise ErreurMetier({'motif': "Le motif de l'ajustement est obligatoire."})
    jours = Decimal(str(jours))
    if not jours:
        raise ErreurMetier({'jours': 'Indiquez un nombre de jours différent de zéro.'})
    d = d or timezone.localdate()
    actualiser(user, compteur, d)
    return MouvementCompteur.objects.create(user=user, compteur=compteur, periode=periode_de(compteur, user, d),
                                            date=d, nature=nature, jours=jours, auteur=auteur, motif=motif[:255])


def reprendre(user, compteur, solde, d, auteur, motif=''):
    """
    Reprise d'un solde connu à la date d (ex. solde issu de l'ancien système) :
    un mouvement « reprise » amène le solde de la période, à cette date, à cette
    valeur. Les mouvements postérieurs (droits acquis, absences décomptées
    dans l'application) s'y ajoutent : une reprise tardive ne les efface pas.
    """
    actualiser(user, compteur, d)
    p = periode_de(compteur, user, d)
    ecart = Decimal(str(solde)) - total(user, compteur, p, jusqua=d)
    if not ecart:
        return None
    return MouvementCompteur.objects.create(user=user, compteur=compteur, periode=p, date=d, nature='reprise',
                                            jours=ecart, auteur=auteur,
                                            motif=(motif or f"Reprise du solde : {solde} au {d:%d/%m/%Y}")[:255])


def actualiser_tous(d=None):
    """Génère les droits du jour pour tous les salariés actifs (tâche planifiée)."""
    from django.contrib.auth import get_user_model
    from .models import CompteurAbsence
    if not ParametresAbsence.soldes_en_service():
        return 0
    d = d or timezone.localdate()
    compteurs = list(CompteurAbsence.objects.filter(actif=True).prefetch_related('majorations'))
    n = 0
    for u in get_user_model().objects.filter(is_active=True, is_superuser=False):
        for c in compteurs:
            actualiser(u, c, d)
            n += 1
    return n
