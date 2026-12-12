"""
Durée d'une absence selon l'unité du type : jours ouvrables, ouvrés ou
calendaires (paramètres du module), jours fériés exclus sauf en calendaire,
demi-journées au début (« après-midi ») et à la fin (« midi »).
"""
from datetime import timedelta
from decimal import Decimal

from api.models import JourFerie

from .models import ParametresAbsence

MOMENTS_DEBUT = {'matin': 'le matin', 'apres_midi': "l'après-midi"}
MOMENTS_FIN = {'soir': 'le soir', 'midi': 'à midi'}


def jours_semaine(unite, params=None):
    params = params or ParametresAbsence.charger()
    if unite == 'calendaire':
        return set(range(7))
    return set(params.jours_ouvrables if unite == 'ouvrable' else params.jours_ouvres)


def jour_compte(d, unite, semaine, feries):
    return d.weekday() in semaine and (unite == 'calendaire' or d not in feries)


def _feries(debut, fin):
    return set(JourFerie.objects.filter(date__range=(debut, fin)).values_list('date', flat=True))


def duree(debut, fin, unite, debut_moment='matin', fin_moment='soir', params=None):
    """Nombre de jours (Decimal, demi-journées comprises) entre deux dates incluses."""
    if fin < debut:
        return Decimal('0')
    semaine, feries = jours_semaine(unite, params), _feries(debut, fin)
    total, d = Decimal('0'), debut
    while d <= fin:
        if jour_compte(d, unite, semaine, feries):
            part = Decimal('1')
            if d == debut and debut_moment == 'apres_midi':
                part -= Decimal('0.5')
            if d == fin and fin_moment == 'midi':
                part -= Decimal('0.5')
            total += max(part, Decimal('0'))
        d += timedelta(days=1)
    return total


def fin_pour(debut, jours, unite, debut_moment='matin', params=None):
    """
    Date (et moment) de fin d'une absence de `jours` jours à partir de `debut`
    (durée fixe accordée d'office). Renvoie (fin, fin_moment).
    """
    reste = Decimal(str(jours))
    if reste <= 0:
        return debut, 'soir'
    semaine = jours_semaine(unite, params)
    feries = _feries(debut, debut + timedelta(days=int(reste) * 3 + 30))
    d, premier = debut, True
    while True:
        if jour_compte(d, unite, semaine, feries):
            part = Decimal('0.5') if premier and debut_moment == 'apres_midi' else Decimal('1')
            if reste <= part:
                # Se termine ce jour-là : à midi s'il ne reste qu'une demi-journée d'une journée entière
                return d, ('midi' if part == Decimal('1') and reste == Decimal('0.5') else 'soir')
            reste -= part
            premier = False
        d += timedelta(days=1)


def duree_sur_periode(absence, du, au, unite=None, params=None):
    """Jours d'une absence (dict `donnees['absence']`) compris entre du et au inclus."""
    from datetime import date
    debut, fin = date.fromisoformat(absence['debut']), date.fromisoformat(absence['fin'])
    d1, d2 = max(debut, du), min(fin, au)
    if d2 < d1:
        return Decimal('0')
    return duree(d1, d2, unite or absence.get('unite') or 'ouvrable',
                 absence.get('debut_moment', 'matin') if d1 == debut else 'matin',
                 absence.get('fin_moment', 'soir') if d2 == fin else 'soir', params)
