"""
Calcul des frais de mission (§7) : fonctions pures, sans écriture.

    donnees = normaliser(type_mission, donnees_saisies, complet=True)
    baremes = figer_baremes(type_mission, categorie, donnees, possede_vehicule, d)
    resultat = calculer(type_mission, donnees, baremes)

`baremes` est la copie figée des barèmes (stockée dans la demande à la
soumission) : le calcul d'une demande soumise ne dépend plus des barèmes
modifiés ensuite.
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.utils import timezone

from baremes import services as baremes
from workflow.erreurs import ErreurMetier

from .models import Distance, MoyenTransport, RubriqueFrais, Ville

TRAJETS = {'aller_retour': 'Aller-retour', 'aller_simple': 'Aller simple'}
# Les moyens de transport et les rubriques de frais sont paramétrables (MoyenTransport,
# RubriqueFrais). Ces libellés et règles ne servent qu'aux demandes anciennes, figées
# avant le paramétrage (copie figée sans « moyen » ni « rubriques »).
MOYENS_HISTORIQUES = {'vehicule_personnel': ('Véhicule personnel', 'kilometrique'),
                      'vehicule_service': ('Véhicule de service', 'aucun'),
                      'transport_commun': ('Transport en commun', 'tarif_ville'), 'avion': ('Avion', 'tarif_ville'),
                      'autre': ('Autre', 'tarif_ville')}
RUBRIQUES_HISTORIQUES = {'visa': 'Frais de visa', 'aerien': 'Transport aérien', 'hebergement': 'Hébergement',
                         'autres': 'Autres frais'}
# Une modification de ces champs, après un retour pour correction, fait recalculer avec les barèmes du jour
DETERMINANTS = ('type_mission', 'depart_le', 'retour_le', 'ville_destination', 'pays_destination', 'moyen_transport')
# … et ceux-ci (avec les déterminants) font reprendre le circuit au début
SENSIBLES = DETERMINANTS + ('ville_depart', 'moyen_transport', 'trajet', 'distance_km', 'montant_transport_manuel',
                            'forfait_transport', 'frais')


def libelle_moyen(code):
    m = MoyenTransport.objects.filter(code=code).values_list('libelle', flat=True).first() if code else None
    return m or MOYENS_HISTORIQUES.get(code, (code or '—',))[0]


def libelle_rubrique(code):
    if code == 'per_diem':
        return 'Indemnités journalières'
    if code == 'transport':
        return 'Transport'
    r = RubriqueFrais.objects.filter(code=code).values_list('libelle', flat=True).first() if code else None
    return r or RUBRIQUES_HISTORIQUES.get(code, code or '—')


def classement_note(fig, code):
    """Ligne de la note de frais (hotel, transport, divers) d'une ligne de calcul hors indemnités."""
    if code == 'transport':
        return 'transport'
    info = ((fig or {}).get('rubriques') or {}).get(code) or {}
    if info.get('classement'):
        return info['classement']
    return 'hotel' if code == 'hebergement' else 'divers'


def _decimal(v, nom):
    try:
        d = Decimal(str(v).replace(' ', '').replace(',', '.'))
    except (InvalidOperation, ValueError):
        raise ValueError(f"{nom} : montant invalide.")
    if d < 0:
        raise ValueError(f"{nom} : montant négatif.")
    return d.quantize(Decimal('0.01'))


def _date_heure(v):
    d = datetime.fromisoformat(str(v).replace('Z', '+00:00'))
    if timezone.is_naive(d):
        d = timezone.make_aware(d)
    return d


def nombre_jours(depart, retour):
    """retour − départ + 1, en jours calendaires (aucune demi-journée)."""
    return (timezone.localtime(retour).date() - timezone.localtime(depart).date()).days + 1


# ═══════════════════════════════════════════════════════════════
# SAISIE
# ═══════════════════════════════════════════════════════════════

def normaliser(type_mission, donnees, complet=False):
    """
    Contrôle et normalise la saisie d'une mission ; ajoute les champs calculés
    (nombre de jours, libellés, distance du référentiel). complet=True : soumission.
    """
    donnees = dict(donnees or {})
    erreurs, m = {}, {'type_mission': type_mission}

    def exiger(cle, message):
        if complet and donnees.get(cle) in (None, '', []):
            erreurs[cle] = message

    texte = (donnees.get('motif') or '').strip()
    m['motif'] = texte[:5000]
    exiger('motif', 'Le motif et la justification sont obligatoires.')

    for cle, libelle in (('ville_depart', 'La ville de départ'), ('ville_destination', 'La destination')):
        valeur = donnees.get(cle)
        if valeur in (None, ''):
            exiger(cle, f"{libelle} est obligatoire.")
            continue
        ville = Ville.objects.select_related('pays').filter(pk=valeur, actif=True).first()
        if ville is None:
            erreurs[cle] = f"{libelle} est inconnue."
            continue
        m[cle], m[f'{cle}_libelle'] = ville.pk, ville.libelle
        if cle == 'ville_destination':
            m['pays_destination'], m['pays_destination_libelle'] = ville.pays_id, ville.pays.libelle

    depart = retour = None
    for cle, libelle in (('depart_le', 'La date de départ'), ('retour_le', 'La date de retour')):
        valeur = donnees.get(cle)
        if valeur in (None, ''):
            exiger(cle, f"{libelle} est obligatoire.")
            continue
        try:
            d = _date_heure(valeur)
        except (ValueError, TypeError):
            erreurs[cle] = f"{libelle} est invalide."
            continue
        m[cle] = d.isoformat()
        depart, retour = (d, retour) if cle == 'depart_le' else (depart, d)
    if depart and retour:
        if retour < depart:
            erreurs['retour_le'] = 'Le retour ne peut pas précéder le départ.'
        else:
            m['nombre_jours'] = nombre_jours(depart, retour)

    code_moyen = donnees.get('moyen_transport') or ''
    moyen = MoyenTransport.objects.filter(code=code_moyen).first() if code_moyen else None
    if code_moyen and (moyen is None or not moyen.actif or not moyen.pour(type_mission)):
        erreurs['moyen_transport'] = 'Moyen de transport inconnu ou indisponible pour ce type de mission.'
    elif moyen:
        m['moyen_transport'], m['moyen_transport_libelle'] = moyen.code, moyen.libelle
        if moyen.infos_vehicule:
            # Facultatives à la soumission, complétables ensuite (reprises sur l'ordre de mission)
            m['infos_vehicule'] = True
            m['vehicule_immatriculation'] = (donnees.get('vehicule_immatriculation') or '').strip().upper()[:20]
            m['vehicule_description'] = (donnees.get('vehicule_description') or '').strip()[:255]
    else:
        exiger('moyen_transport', 'Le moyen de transport est obligatoire.')
    trajet = donnees.get('trajet') or 'aller_retour'
    if trajet not in TRAJETS:
        erreurs['trajet'] = 'Trajet inconnu.'
    m['trajet'] = trajet

    try:
        if donnees.get('distance_km') not in (None, ''):
            km = int(Decimal(str(donnees['distance_km'])))
            if km < 0:
                raise ValueError
            m['distance_km'] = km
    except (ValueError, InvalidOperation):
        erreurs['distance_km'] = 'Distance invalide.'
    for cle, nom in (('montant_transport_manuel', 'Transport'), ('forfait_transport', 'Forfait de transport')):
        if donnees.get(cle) not in (None, ''):
            try:
                m[cle] = str(_decimal(donnees[cle], nom))
            except ValueError as e:
                erreurs[cle] = str(e)
    for cle in ('justification_distance', 'justification_transport', 'justification_forfait'):
        m[cle] = (donnees.get(cle) or '').strip()[:1000]

    # Demande de groupe : frais communs (véhicule, péage…) portés par un autre collaborateur
    m['frais_communs_portes_par'] = str(donnees.get('frais_communs_portes_par') or '')[:150]

    if m.get('ville_depart') and m.get('ville_destination'):
        distance = Distance.entre(m['ville_depart'], m['ville_destination'])
        m['distance_referentiel_km'] = distance.km if distance else None

    frais, erreurs_frais = [], []
    autorisees = {r.code: r for r in RubriqueFrais.objects.filter(actif=True) if r.pour(type_mission)}
    for i, f in enumerate(donnees.get('frais') or [], start=1):
        if not isinstance(f, dict) or not f.get('rubrique'):
            continue
        r = autorisees.get(f.get('rubrique'))
        if r is None:
            erreurs_frais.append(f"Ligne {i} : rubrique non prévue pour ce type de mission.")
            continue
        ligne = {'rubrique': r.code, 'libelle': r.libelle, 'mode': r.mode_montant,
                 'description': (f.get('description') or '').strip()[:255],
                 # Ajoutée automatiquement avec un moyen de transport ou une autre rubrique (supprimable)
                 'auto': bool(f.get('auto')), 'origine': str(f.get('origine') or '')[:30],
                 'commun': bool(f.get('commun')),   # frais commun d'un groupe (porté par un seul collaborateur)
                 'montant': None, 'devise': ''}
        if r.mode_montant == 'saisi':
            if f.get('montant') in (None, ''):
                if complet:
                    erreurs_frais.append(f"{r.libelle} : saisissez le montant (ou supprimez la ligne).")
            else:
                try:
                    ligne['montant'] = str(_decimal(f.get('montant'), r.libelle))
                except ValueError as e:
                    erreurs_frais.append(f"Ligne {i} : {e}")
                    continue
                ligne['devise'] = (f.get('devise') or baremes.devise_reference()).upper()[:3]
        elif r.ajustable and f.get('montant') not in (None, ''):
            # Forfait ajustable : montant proposé à la place du barème, justification obligatoire
            try:
                ligne['montant'] = str(_decimal(f.get('montant'), r.libelle))
            except ValueError as e:
                erreurs_frais.append(f"Ligne {i} : {e}")
                continue
            ligne['justification'] = (f.get('justification') or '').strip()[:1000]
        frais.append(ligne)
    if erreurs_frais:
        erreurs['frais'] = ' '.join(erreurs_frais)
    m['frais'] = frais

    if erreurs:
        raise ErreurMetier({'mission': erreurs})
    return m


# ═══════════════════════════════════════════════════════════════
# BARÈMES FIGÉS
# ═══════════════════════════════════════════════════════════════

def figer_baremes(type_mission, categorie, donnees, possede_vehicule, d):
    """Copie des barèmes applicables à la date d pour cette mission."""
    fig = {'date': d.isoformat(), 'type_mission': type_mission, 'devise_reference': baremes.devise_reference(),
           'categorie': getattr(categorie, 'pk', None), 'categorie_libelle': getattr(categorie, 'libelle', None),
           'possede_vehicule': possede_vehicule, 'taux': {}}
    fig['per_diem'] = baremes.per_diem(type_mission, categorie, d) if categorie else None
    moyen = MoyenTransport.objects.filter(code=donnees.get('moyen_transport')).first() \
        if donnees.get('moyen_transport') else None
    fig['moyen'] = {'code': moyen.code, 'libelle': moyen.libelle, 'mode_calcul': moyen.mode_calcul} if moyen else None
    # Même règle en local et hors pays : c'est le moyen de transport qui décide (le trajet
    # vers l'aéroport est une rubrique de frais rattachée au moyen « Avion »)
    fig['tarif_km'] = baremes.tarif_km(type_mission, categorie, d, moyen)
    fig['tarif_ville'] = baremes.tarif_ville(donnees.get('ville_destination'), d)
    fig['rubriques'] = {}
    return completer_taux(fig, donnees, d)


def completer_rubriques(fig, donnees, d):
    """Copie figée des rubriques de frais utilisées (mode, classement, forfait) qui manquent encore."""
    rubriques = fig.setdefault('rubriques', {})
    for f in donnees.get('frais', []):
        code = f.get('rubrique')
        if not code or code in rubriques:
            continue
        r = RubriqueFrais.objects.filter(code=code).first()
        if r is None:
            continue
        rubriques[code] = {'libelle': r.libelle, 'mode': r.mode_montant, 'classement': r.classement_note,
                           'ajustable': r.ajustable, 'tarif': baremes.tarif_rubrique(r, d) if r.mode_montant != 'saisi' else None}
    return fig


def completer_taux(fig, donnees, d):
    """Ajoute les taux des devises utilisées qui manquent encore (nouvelle devise saisie, forfait de rubrique…)."""
    completer_rubriques(fig, donnees, d)
    devises = {fig['devise_reference']}
    for cle in ('per_diem', 'tarif_km', 'tarif_ville', 'forfait'):
        if fig.get(cle):
            devises.add(fig[cle]['devise'])
    devises |= {f['devise'] for f in donnees.get('frais', []) if f.get('devise')}
    devises |= {r['tarif']['devise'] for r in (fig.get('rubriques') or {}).values() if r.get('tarif')}
    for devise in devises:
        if devise not in fig['taux']:
            fig['taux'][devise] = baremes.taux(devise, d, fig['devise_reference'])
    return fig


# ═══════════════════════════════════════════════════════════════
# CALCUL
# ═══════════════════════════════════════════════════════════════

def _fmt(n):
    return f"{n:,.0f}".replace(',', ' ') if n == n.to_integral() else f"{n:,.2f}".replace(',', ' ')


def calculer(type_mission, donnees, fig):
    """
    Récapitulatif détaillé : lignes, total en devise de référence, erreurs
    bloquantes (barème manquant…) et signalements à l'attention des valideurs.
    """
    ref = fig['devise_reference']
    lignes, erreurs, signalements = [], [], []

    def ajouter(rubrique, libelle, montant, devise, base=None, unite='', tarif=None, source=None, signalement=''):
        t = fig['taux'].get(devise)
        if t is None:
            erreurs.append(f"Aucun taux de change défini pour la devise {devise}.")
            montant_ref = None
        else:
            montant_ref = baremes.convertir(montant, t)
        nom = {'per_diem': 'Indemnités journalières', 'transport': 'Transport'}.get(rubrique) or \
            ((fig.get('rubriques') or {}).get(rubrique) or {}).get('libelle') or RUBRIQUES_HISTORIQUES.get(rubrique, rubrique)
        lignes.append({'rubrique': rubrique, 'rubrique_libelle': nom, 'libelle': libelle, 'base': str(base) if base is not None else None,
                       'unite': unite, 'tarif': str(tarif) if tarif is not None else None, 'devise': devise,
                       'taux': t['taux'] if t else None, 'montant': str(Decimal(montant).quantize(Decimal('0.01'))),
                       'montant_ref': str(montant_ref) if montant_ref is not None else None,
                       'source': source, 'signalement': signalement})
        if signalement:
            signalements.append(signalement)

    jours = donnees.get('nombre_jours')
    type_libelle = 'mission locale' if type_mission == 'locale' else 'mission hors pays'

    # Tant que la destination n'est pas choisie, pas de « tarif introuvable » prématuré :
    # le champ obligatoire est signalé par la validation de la saisie
    destination_choisie = bool(donnees.get('ville_destination'))

    # ── Indemnités journalières ──
    pd = fig.get('per_diem')
    if not fig.get('categorie'):
        erreurs.append("Votre catégorie de salarié n'est pas renseignée : demandez à l'administrateur de la compléter.")
    elif pd is None and type_mission == 'hors_pays' and not destination_choisie:
        pass  # le per diem hors pays dépend du pays de destination
    elif pd is None:
        erreurs.append(f"Aucun per diem n'est défini pour la catégorie « {fig['categorie_libelle']} » en {type_libelle}.")
    elif jours:
        tarif = Decimal(pd['montant'])
        ajouter('per_diem', f"{jours} jour(s) × {_fmt(tarif)} {pd['devise']} ({fig['categorie_libelle']}, {type_libelle}, "
                f"barème du {_date_fr(pd['date_effet'])})", tarif * jours, pd['devise'], jours, 'jour(s)', tarif, pd)

    # ── Transport ──
    if type_mission == 'hors_pays' and 'forfait' in fig:
        # Demandes figées avant le paramétrage : forfait aéroport imposé quel que soit le moyen
        forfait = fig.get('forfait')
        if forfait is None:
            erreurs.append("Le forfait de transport des missions hors pays n'est pas défini.")
        else:
            bareme = Decimal(forfait['montant'])
            saisi = donnees.get('forfait_transport')
            montant, signalement = bareme, ''
            if saisi not in (None, '') and Decimal(saisi) != bareme:
                if not donnees.get('justification_forfait'):
                    erreurs.append("Justifiez l'ajustement du forfait de transport.")
                montant = Decimal(saisi)
                signalement = (f"Forfait de transport ajusté : {_fmt(montant)} {forfait['devise']} au lieu de "
                               f"{_fmt(bareme)} ({donnees.get('justification_forfait', '')}).")
            ajouter('transport', "Forfait de transport (trajet vers l'aéroport)", montant, forfait['devise'],
                    tarif=bareme, source=forfait, signalement=signalement)
    else:
        code = donnees.get('moyen_transport')
        historique = MOYENS_HISTORIQUES.get(code, (code, 'tarif_ville'))
        mi = fig.get('moyen') or ({'code': code, 'libelle': historique[0], 'mode_calcul': historique[1]} if code else None)
        mode = mi['mode_calcul'] if mi else None
        depart, destination = donnees.get('ville_depart_libelle', '?'), donnees.get('ville_destination_libelle', '?')
        porteur = donnees.get('frais_communs_portes_par')
        if porteur and mode in ('kilometrique', 'saisi'):
            # Un seul véhicule pour le groupe : le transport figure sur la demande du porteur
            ajouter('transport', f"{mi['libelle']} : pris en charge sur la demande de {porteur}", Decimal('0'), ref)
        elif mode == 'kilometrique':
            km_ref, km_saisi = donnees.get('distance_referentiel_km'), donnees.get('distance_km')
            if not fig.get('possede_vehicule'):
                erreurs.append("Aucun véhicule personnel n'est déclaré pour vous : choisissez un autre moyen de transport.")
            elif km_ref is None and km_saisi is None:
                erreurs.append(f"Distance inconnue entre {depart} et {destination} : saisissez-la avec une justification.")
            elif fig.get('tarif_km') is None:
                erreurs.append("Aucun tarif kilométrique n'est défini.")
            else:
                km, signalement = km_ref, ''
                if km_saisi is not None and km_saisi != km_ref:
                    if not donnees.get('justification_distance'):
                        erreurs.append("Justifiez la distance saisie (différente du référentiel ou hors référentiel).")
                    km = km_saisi
                    signalement = (f"Distance saisie : {km_saisi} km au lieu de {km_ref} km (référentiel)" if km_ref is not None
                                   else f"Distance hors référentiel saisie : {km_saisi} km") + \
                        f" — {donnees.get('justification_distance', '')}"
                aller_retour = donnees.get('trajet') == 'aller_retour'
                base = km * (2 if aller_retour else 1)
                tarif = Decimal(fig['tarif_km']['montant'])
                ajouter('transport', f"{depart} → {destination}{' aller-retour' if aller_retour else ''} : "
                        f"{base} km × {_fmt(tarif)} {fig['tarif_km']['devise']}", tarif * base, fig['tarif_km']['devise'],
                        base, 'km', tarif, fig['tarif_km'], signalement)
        elif mode == 'aucun':
            ajouter('transport', f"{mi['libelle']} : pas d'indemnité de transport", Decimal('0'), ref)
        elif mode == 'saisi':
            if donnees.get('montant_transport_manuel') not in (None, ''):
                if not donnees.get('justification_transport'):
                    erreurs.append(f"{mi['libelle']} : justifiez le montant du transport saisi.")
                montant = Decimal(donnees['montant_transport_manuel'])
                ajouter('transport', f"{mi['libelle']} {depart} → {destination} (montant saisi)", montant, ref,
                        signalement=f"{mi['libelle']} : montant saisi par le demandeur ({_fmt(montant)} {ref}) — "
                                    f"{donnees.get('justification_transport', '')}")
            elif destination_choisie:
                erreurs.append(f"{mi['libelle']} : saisissez le montant du transport avec une justification.")
        elif mode:
            tv = fig.get('tarif_ville')
            if tv is not None:
                ajouter('transport', f"Transport {depart} → {destination}, tarif de la ville (aller-retour inclus)",
                        Decimal(tv['montant']), tv['devise'], tarif=Decimal(tv['montant']), source=tv)
            elif donnees.get('montant_transport_manuel') not in (None, ''):
                if not donnees.get('justification_transport'):
                    erreurs.append(f"Aucun tarif de transport pour {destination} : justifiez le montant saisi.")
                montant = Decimal(donnees['montant_transport_manuel'])
                ajouter('transport', f"Transport {depart} → {destination} (montant saisi, ville sans tarif)", montant, ref,
                        signalement=f"Ville sans tarif de transport : montant saisi par le demandeur "
                                    f"({_fmt(montant)} {ref}) — {donnees.get('justification_transport', '')}")
            elif destination_choisie:
                erreurs.append(f"Aucun tarif de transport n'est défini pour {destination} : "
                               "saisissez le montant avec une justification.")

    # ── Autres frais (rubriques paramétrables : montant saisi, forfait fixe ou par jour) ──
    for f in donnees.get('frais', []):
        if f.get('commun') and donnees.get('frais_communs_portes_par'):
            continue   # porté par un autre collaborateur du groupe
        code = f['rubrique']
        info = (fig.get('rubriques') or {}).get(code) or {
            'libelle': f.get('libelle') or RUBRIQUES_HISTORIQUES.get(code, code), 'mode': f.get('mode') or 'saisi'}
        libelle = info['libelle'] + (f" — {f['description']}" if f.get('description') else '')
        if info['mode'] == 'saisi':
            if f.get('montant') in (None, ''):
                erreurs.append(f"{info['libelle']} : saisissez le montant (ou supprimez la ligne).")
                continue
            ajouter(code, libelle, Decimal(f['montant']), f['devise'])
            continue
        t = info.get('tarif')
        if not t:
            erreurs.append(f"Aucun barème n'est défini pour la rubrique « {info['libelle']} ».")
            continue
        bareme = tarif = Decimal(t['montant'])
        signalement, mention = '', f"barème du {_date_fr(t['date_effet'])}"
        if info.get('ajustable') and f.get('montant') not in (None, '') and Decimal(f['montant']) != bareme:
            # Forfait ajusté par le demandeur : justification obligatoire, écart signalé aux valideurs
            if not f.get('justification'):
                erreurs.append(f"{info['libelle']} : justifiez l'ajustement du forfait.")
            tarif = Decimal(f['montant'])
            mention = f"ajusté, barème {_fmt(bareme)} {t['devise']}"
            signalement = (f"{info['libelle']} ajusté : {_fmt(tarif)} {t['devise']} au lieu de {_fmt(bareme)}"
                           + (f" ({f['justification']})." if f.get('justification') else "."))
        if info['mode'] == 'forfait':
            ajouter(code, f"{libelle} (forfait, {mention})", tarif, t['devise'],
                    tarif=tarif, source=t, signalement=signalement)
        elif jours:
            ajouter(code, f"{libelle} : {jours} jour(s) × {_fmt(tarif)} {t['devise']} ({mention})",
                    tarif * jours, t['devise'], jours, 'jour(s)', tarif, t, signalement)

    total = sum((Decimal(l['montant_ref']) for l in lignes if l['montant_ref'] is not None), Decimal('0'))
    return {'lignes': lignes, 'total_ref': str(total.quantize(Decimal('0.01'))), 'devise_reference': ref,
            'nombre_jours': jours, 'erreurs': erreurs, 'signalements': signalements,
            'date_baremes': fig['date'], 'categorie': fig.get('categorie_libelle')}


def _date_fr(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}" if iso else '—'
