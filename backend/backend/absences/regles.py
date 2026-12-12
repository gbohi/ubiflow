"""
Saisie d'une absence et contrôle des règles de son type (toutes paramétrées).

    absence = normaliser(categorie, saisie, complet)       # dates, durée, libellés
    resultat = controler(demandeur, absence, d, demande)   # erreurs bloquantes, signalements, solde
"""
from datetime import date, timedelta
from decimal import Decimal

from workflow.erreurs import ErreurMetier

from . import calendrier, compteurs
from .models import ParametresAbsence, TypeAbsence

STATUTS_ACTIFS = ('brouillon', 'en_validation', 'a_corriger', 'approuvee', 'en_attente_cloture', 'cloturee')


def _date(v):
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def _fmt(n):
    n = Decimal(str(n))
    return (f"{n:.1f}".rstrip('0').rstrip('.') if n != n.to_integral() else f"{n:.0f}").replace('.', ',')


def types_pour(categorie, mode_saisie='demande'):
    return TypeAbsence.objects.filter(categorie=categorie, actif=True, mode_saisie=mode_saisie)


def normaliser(categorie, saisie, complet=False, mode_saisie=None):
    """Contrôle de forme et calcul de la durée (aucune règle liée au salarié)."""
    saisie = dict(saisie or {})
    erreurs, a = {}, {}
    params = ParametresAbsence.charger()
    types = TypeAbsence.objects.select_related('compteur', 'type_piece').filter(
        code=saisie.get('type_absence'), categorie=categorie, actif=True)
    if mode_saisie:
        types = types.filter(mode_saisie=mode_saisie)
    t = types.first()
    if t is None:
        if saisie.get('type_absence') or complet:
            erreurs['type_absence'] = "Choisissez un type d'absence de cette catégorie."
        if erreurs:
            raise ErreurMetier({'absence': erreurs})
        return {}
    a.update(type_absence=t.code, type_absence_libelle=t.libelle, categorie_libelle=categorie.libelle,
             unite=t.unite, unite_libelle=t.get_unite_display(), mode_duree=t.mode_duree,
             compteur=t.compteur.code if t.compteur else '', compteur_libelle=t.compteur.libelle if t.compteur else '',
             remuneration=t.remuneration, remuneration_libelle=t.get_remuneration_display(),
             taux_remuneration=str(t.taux_remuneration) if t.taux_remuneration is not None else None,
             confidentiel=t.confidentiel, motif=(saisie.get('motif') or '').strip()[:2000],
             constat=t.mode_saisie == 'constat')
    # Régularisation d'une absence constatée (contrôlée à la soumission)
    if saisie.get('regularise'):
        try:
            a['regularise'] = int(saisie['regularise'])
        except (TypeError, ValueError):
            erreurs['regularise'] = 'Absence constatée invalide.'
    demi = params.demi_journees and t.demi_journee
    debut = _date(saisie.get('debut'))
    a['debut_moment'] = saisie.get('debut_moment') if demi and saisie.get('debut_moment') in calendrier.MOMENTS_DEBUT \
        else 'matin'
    if debut is None:
        if complet or saisie.get('debut'):
            erreurs['debut'] = 'La date de début est obligatoire.'
    else:
        a['debut'] = debut.isoformat()
    if t.mode_duree == 'fixe' and t.duree:
        # Durée accordée d'office : la fin se déduit du début
        if debut:
            fin, moment = calendrier.fin_pour(debut, t.duree, t.unite, a['debut_moment'], params)
            a['fin'], a['fin_moment'] = fin.isoformat(), moment
    else:
        fin = _date(saisie.get('fin'))
        a['fin_moment'] = saisie.get('fin_moment') if demi and saisie.get('fin_moment') in calendrier.MOMENTS_FIN \
            else 'soir'
        if fin is None:
            if complet or saisie.get('fin'):
                erreurs['fin'] = 'La date de fin est obligatoire.'
        elif debut and fin < debut:
            erreurs['fin'] = 'La fin ne peut pas précéder le début.'
        elif debut and fin == debut and a['debut_moment'] == 'apres_midi' and a['fin_moment'] == 'midi':
            erreurs['fin'] = "Une absence ne peut pas commencer l'après-midi et finir à midi le même jour."
        else:
            a['fin'] = fin.isoformat() if fin else None
    if a.get('debut') and a.get('fin'):
        a['duree'] = str(calendrier.duree(debut, _date(a['fin']), t.unite, a['debut_moment'], a['fin_moment'], params))
        if Decimal(a['duree']) <= 0:
            erreurs['fin'] = f"Aucun {t.get_unite_display().lower()} sur cette période."
        elif t.mode_duree == 'plafond' and t.duree and Decimal(a['duree']) > t.duree:
            erreurs['fin'] = f"{t.libelle} : {_fmt(t.duree)} {t.get_unite_display().lower()}(s) au maximum."
    if erreurs:
        raise ErreurMetier({'absence': erreurs})
    return a


def _chevauche(a1, a2):
    return a1['debut'] <= a2['fin'] and a2['debut'] <= a1['fin']


def controler(demandeur, absence, d, demande=None):
    """
    Règles liées au salarié et à la date de la demande. Renvoie
    {erreurs, signalements, solde} ; les erreurs bloquent la soumission.
    """
    erreurs, signalements = [], []
    t = TypeAbsence.objects.select_related('compteur', 'type_piece').filter(code=absence.get('type_absence')).first()
    if t is None or not absence.get('debut') or not absence.get('fin'):
        return {'erreurs': erreurs, 'signalements': signalements, 'solde': None}
    debut, fin = _date(absence['debut']), _date(absence['fin'])
    duree = Decimal(str(absence.get('duree') or 0))
    constat = t.mode_saisie == 'constat'
    regularisee = None
    if absence.get('regularise'):
        from . import constats
        regularisee, erreur = constats.regularisable(absence['regularise'], demandeur, d)
        if erreur:
            erreurs.append(erreur)

    # Public et ancienneté (sans objet pour une absence constatée)
    if not constat and t.public != 'tous' and getattr(demandeur, 'sexe', '') != t.public:
        erreurs.append(f"{t.libelle} : réservé aux {'femmes' if t.public == 'F' else 'hommes'}"
                       + (" (sexe non renseigné sur la fiche du salarié)." if not getattr(demandeur, 'sexe', '') else "."))
    if not constat and t.anciennete_min_mois:
        embauche = getattr(demandeur, 'date_embauche', None)
        if not embauche:
            erreurs.append(f"{t.libelle} : ancienneté de {t.anciennete_min_mois} mois requise, "
                           "date d'embauche non renseignée sur la fiche du salarié.")
        elif compteurs.mois_entre(embauche, debut) < t.anciennete_min_mois:
            erreurs.append(f"{t.libelle} : ancienneté de {t.anciennete_min_mois} mois requise à la date de début.")

    # Délais : prévenance, saisie a posteriori (une régularisation suit son propre délai)
    if constat or regularisee is not None:
        pass
    elif debut < d:
        if not t.a_posteriori:
            erreurs.append(f"{t.libelle} : la demande doit être faite avant le début de l'absence.")
        elif t.delai_a_posteriori_jours is not None and (d - fin).days > t.delai_a_posteriori_jours:
            erreurs.append(f"{t.libelle} : à déclarer au plus tard {t.delai_a_posteriori_jours} jour(s) après le retour.")
    elif (debut - d).days < t.delai_prevenance_jours:
        erreurs.append(f"{t.libelle} : à demander au moins {t.delai_prevenance_jours} jour(s) avant le début.")

    # Justificatif à fournir avec la demande
    if constat:
        pass
    elif t.justificatif == 'obligatoire' and t.moment_justificatif == 'avant' and demande is not None:
        docs = demande.documents.filter(retire=False)
        if t.type_piece_id:
            docs = docs.filter(type_piece_id=t.type_piece_id)
        if not docs.exists():
            erreurs.append(f"Joignez le justificatif : {t.type_piece.libelle if t.type_piece else 'pièce justificative'}.")
    elif t.justificatif == 'obligatoire' and t.moment_justificatif == 'retour':
        delai = f" dans les {t.delai_justificatif_jours} jour(s)" if t.delai_justificatif_jours is not None else ''
        signalements.append(f"Justificatif à fournir au retour{delai} : "
                            f"{t.type_piece.libelle if t.type_piece else 'pièce justificative'}.")

    # Chevauchements : autres absences (bloquant), missions (signalé)
    from demandes.models import Demande
    autres = Demande.objects.filter(demandeur=demandeur, statut__in=STATUTS_ACTIFS) \
        .exclude(pk=getattr(demande, 'pk', None)).exclude(statut='brouillon') \
        .exclude(pk=getattr(regularisee, 'pk', None))
    for o in autres.filter(type_demande__famille='absence'):
        oa = (o.donnees or {}).get('absence') or {}
        if oa.get('debut') and oa.get('fin') and _chevauche(absence, oa):
            erreurs.append(f"Chevauche l'absence {o.reference or ''} du {_date(oa['debut']):%d/%m/%Y} "
                           f"au {_date(oa['fin']):%d/%m/%Y}.")
    for o in autres.filter(type_demande__famille='mission'):
        m = (o.donnees or {}).get('mission') or {}
        if m.get('depart_le') and m.get('retour_le') and \
                str(m['depart_le'])[:10] <= absence['fin'] and absence['debut'] <= str(m['retour_le'])[:10]:
            signalements.append(f"Pendant la mission {o.reference} ({o.objet}).")

    # Compteur
    solde = None
    # Compteur inactif : soldes non gérés pour ce type (ni contrôle ni décompte)
    if t.compteur and t.compteur.actif and ParametresAbsence.soldes_en_service():
        solde = compteurs.situation(demandeur, t.compteur, d, sauf=getattr(demande, 'pk', None))
        if not solde['ouvert']:
            erreurs.append(f"{t.compteur.libelle} : aucun droit ouvert pour le moment.")
        elif Decimal(solde['disponible']) < duree:
            message = (f"{t.compteur.libelle} : solde disponible {_fmt(solde['disponible'])} jour(s), "
                       f"demandé {_fmt(duree)}.")
            (signalements if t.compteur.solde_negatif_autorise else erreurs).append(message)
    return {'erreurs': erreurs, 'signalements': signalements, 'solde': solde}
