"""
Le trajet vers l'aéroport devient une rubrique de frais paramétrable (forfait
ajustable, missions locales et hors pays) rattachée au moyen « Avion », au lieu
d'un forfait imposé à toutes les missions hors pays.

Reprise sans perte :
  - les montants du barème « Forfait hors pays » (avec leurs dates d'effet) sont
    copiés dans le barème de la rubrique ;
  - « Transport aérien » est ouvert aux missions locales ; l'avion ne verse plus
    d'indemnité de transport (billet et trajet vers l'aéroport sont des lignes à part) ;
  - les demandes hors pays en cours reçoivent la ligne « Trajet vers l'aéroport »
    (avec le montant ajusté et sa justification le cas échéant) et leur copie figée
    des barèmes garde le montant du forfait qui leur était appliqué.
Les demandes rejetées, clôturées ou annulées ne sont pas touchées.
"""
from django.db import migrations, models

CODE = 'trajet_aeroport'
LIBELLE = "Trajet vers l'aéroport"
FINAUX = ('rejetee', 'cloturee', 'annulee')


def reprendre(apps, schema_editor):
    Rubrique = apps.get_model('missions', 'RubriqueFrais')
    Moyen = apps.get_model('missions', 'MoyenTransport')
    Forfait = apps.get_model('baremes', 'ForfaitTransportHorsPays')
    TarifRubrique = apps.get_model('baremes', 'TarifRubrique')
    Demande = apps.get_model('demandes', 'Demande')

    trajet, _ = Rubrique.objects.get_or_create(code=CODE, defaults=dict(
        libelle=LIBELLE, mode_montant='forfait', missions='toutes', classement_note='transport',
        ajustable=True, ordre=25))
    if not TarifRubrique.objects.filter(rubrique=trajet).exists():
        for f in Forfait.objects.order_by('date_effet', 'id'):
            TarifRubrique.objects.create(rubrique=trajet, montant=f.montant, devise=f.devise, date_effet=f.date_effet,
                                         motif=f"Reprise du forfait hors pays{' : ' + f.motif if f.motif else ''}"[:255],
                                         modifie_par_id=f.modifie_par_id)

    aerien = Rubrique.objects.filter(code='aerien').first()
    if aerien and aerien.missions == 'hors_pays':
        aerien.missions = 'toutes'
        aerien.save(update_fields=['missions'])

    avion = Moyen.objects.filter(code='avion').first()
    if avion:
        avion.mode_calcul = 'aucun'
        avion.save(update_fields=['mode_calcul'])
        avion.rattachees.add(*[r for r in (trajet, aerien) if r])

    TypeDemande = apps.get_model('demandes', 'TypeDemande')
    for td in TypeDemande.objects.filter(description__contains='forfait de transport'):
        td.description = td.description.replace('forfait de transport', "trajet vers l'aéroport")
        td.save(update_fields=['description'])

    for d in Demande.objects.exclude(statut__in=FINAUX).select_related('type_demande'):
        if (d.type_demande.parametres or {}).get('type_mission') != 'hors_pays':
            continue
        m = (d.donnees or {}).get('mission')
        if not isinstance(m, dict):
            continue
        if not m.get('moyen_transport') and avion:
            m['moyen_transport'], m['moyen_transport_libelle'] = avion.code, avion.libelle
        frais = list(m.get('frais') or [])
        ajuste = m.pop('forfait_transport', None)
        justification = m.pop('justification_forfait', '')
        if not any(f.get('rubrique') == CODE for f in frais if isinstance(f, dict)):
            ligne = {'rubrique': CODE, 'libelle': trajet.libelle, 'mode': 'forfait', 'description': '',
                     'auto': False, 'origine': 'reprise', 'commun': False, 'montant': None, 'devise': ''}
            if ajuste not in (None, ''):
                ligne['montant'], ligne['justification'] = str(ajuste), justification or ''
            frais.append(ligne)
        m['frais'] = frais

        fig = (d.parametres_figes or {}).get('missions')
        if isinstance(fig, dict) and 'forfait' in fig:
            forfait = fig.pop('forfait')
            if forfait:
                fig.setdefault('rubriques', {})[CODE] = {
                    'libelle': trajet.libelle, 'mode': 'forfait', 'classement': 'transport', 'ajustable': True,
                    'tarif': {**forfait, 'libelle': trajet.libelle}}
            fig.setdefault('tarif_km', None)
            fig.setdefault('tarif_ville', None)
            if avion and m.get('moyen_transport') == avion.code:
                fig['moyen'] = {'code': avion.code, 'libelle': avion.libelle, 'mode_calcul': 'aucun'}
            if isinstance(fig.get('determinants'), dict):
                fig['determinants']['moyen_transport'] = m.get('moyen_transport')
        d.save(update_fields=['donnees', 'parametres_figes'])


class Migration(migrations.Migration):

    dependencies = [
        ('missions', '0009_visa_rapport'),
        ('baremes', '0002_tarifkilometrique_moyen_tarifrubrique'),
        ('demandes', '0008_demande_groupe'),
    ]

    operations = [
        migrations.AddField(
            model_name='rubriquefrais',
            name='ajustable',
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(reprendre, migrations.RunPython.noop),
    ]
