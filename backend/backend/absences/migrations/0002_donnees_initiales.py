"""
Données initiales des absences, toutes modifiables dans Paramètres › Absences
(et le circuit de chaque catégorie dans Workflows) :

  - rôle et responsabilité « Gestionnaire RH » ;
  - 10 catégories (ABS01 à ABS10), chacune avec son circuit : N+1 si le type
    demande une validation hiérarchique, puis Gestionnaire RH si le type demande
    une validation RH ;
  - compteurs « Congés annuels » (acquisition mensuelle) et « Permissions
    exceptionnelles » (10 jours ouvrables par an, 6 mois d'ancienneté) ;
  - types d'absence de la classification fournie. Durées, délais et taux sont
    des VALEURS PAR DÉFAUT À VALIDER PAR LES RH.
"""
from decimal import Decimal

from django.db import migrations
from django.utils import timezone

TOUTES = ['approuver', 'rejeter', 'retourner']

CATEGORIES = [
    # code, libellé, icône, couleur, description
    ('ABS01', 'Congés annuels', 'ri-sun-line', '#2e7d32', 'Congé payé annuel, décompté du compteur de congés.'),
    ('ABS02', 'Absences médicales', 'ri-heart-pulse-line', '#c62828', 'Maladie, hospitalisation, consultation, examens.'),
    ('ABS03', 'Événements familiaux', 'ri-parent-line', '#6a1b9a', 'Permissions exceptionnelles : mariage, décès, naissance…'),
    ('ABS04', 'Maternité et parentalité', 'ri-user-heart-line', '#ad1457', 'Maternité, allaitement, disponibilité pour enfant.'),
    ('ABS05', 'Absences personnelles', 'ri-user-line', '#1565c0', 'Démarches, examen ou concours, motif religieux, urgence familiale.'),
    ('ABS06', 'Formation', 'ri-graduation-cap-line', '#00838f', 'Formation professionnelle ou syndicale, séminaire.'),
    ('ABS07', 'Absences sans solde', 'ri-forbid-line', '#5d4037', 'Autorisation d\'absence sans solde, mise en disponibilité.'),
    ('ABS08', 'Accidents professionnels', 'ri-first-aid-kit-line', '#ef6c00', 'Accident du travail, maladie professionnelle.'),
    ('ABS09', 'Obligations légales', 'ri-scales-3-line', '#455a64', 'Convocation administrative ou judiciaire, obligations militaires.'),
    ('ABS10', 'Absences injustifiées', 'ri-error-warning-line', '#b71c1c', 'Absence sans autorisation ni justificatif, constatée par le N+1 ou les RH.'),
]

PIECES = [
    ('certificat_medical', 'Certificat médical'),
    ('bulletin_hospitalisation', "Bulletin d'hospitalisation"),
    ('attestation_presence', 'Attestation de présence'),
    ('convocation', 'Convocation'),
    ('justificatif_evenement', "Justificatif d'événement familial (acte, faire-part…)"),
    ('declaration_accident', "Déclaration d'accident du travail"),
    ('justificatif_absence', "Justificatif d'absence"),
]

# Valeurs par défaut communes, surchargées type par type
DEFAUT = dict(mode_duree='libre', duree=None, unite='ouvrable', demi_journee=True, compteur=None,
              remuneration='maintenue', anciennete_min_mois=0, public='tous', justificatif='aucun', type_piece=None,
              moment_justificatif='avant', delai_justificatif_jours=None, delai_prevenance_jours=0,
              a_posteriori=False, delai_a_posteriori_jours=None, validation_hierarchique=True, validation_rh=True,
              confidentiel=False, mode_saisie='demande', regularisable=False, delai_regularisation_jours=None)
CODE = 'Code du travail ivoirien'
MEDICAL = dict(unite='calendaire', demi_journee=False, justificatif='obligatoire', moment_justificatif='retour',
               delai_justificatif_jours=2, a_posteriori=True, delai_a_posteriori_jours=3, confidentiel=True)
FAMILLE = dict(mode_duree='fixe', compteur='permissions', anciennete_min_mois=6, demi_journee=False,
               justificatif='obligatoire', type_piece='justificatif_evenement', moment_justificatif='retour',
               delai_justificatif_jours=15, a_posteriori=True, delai_a_posteriori_jours=2,
               reference_reglementaire=f'{CODE} — permissions exceptionnelles')

TYPES = [
    # catégorie, code, libellé, règles
    ('ABS01', 'conge_paye', 'Congé payé annuel', dict(compteur='conges', reference_reglementaire=CODE)),
    ('ABS02', 'maladie', 'Maladie ordinaire', dict(MEDICAL, type_piece='certificat_medical')),
    ('ABS02', 'maladie_longue', 'Maladie de longue durée', dict(MEDICAL, type_piece='certificat_medical')),
    ('ABS02', 'hospitalisation', 'Hospitalisation', dict(MEDICAL, type_piece='bulletin_hospitalisation')),
    ('ABS02', 'consultation', 'Consultation médicale',
     dict(MEDICAL, unite='ouvrable', demi_journee=True, type_piece='attestation_presence')),
    ('ABS02', 'examens_medicaux', 'Examens médicaux',
     dict(MEDICAL, unite='ouvrable', demi_journee=True, type_piece='convocation')),
    ('ABS03', 'mariage_salarie', 'Mariage du salarié', dict(FAMILLE, duree=Decimal(4))),
    ('ABS03', 'mariage_enfant', "Mariage d'un enfant", dict(FAMILLE, duree=Decimal(2))),
    ('ABS03', 'mariage_frere_soeur', "Mariage d'un frère ou d'une sœur", dict(FAMILLE, duree=Decimal(2))),
    ('ABS03', 'deces_conjoint', 'Décès du conjoint', dict(FAMILLE, duree=Decimal(5))),
    ('ABS03', 'deces_enfant', "Décès d'un enfant", dict(FAMILLE, duree=Decimal(5))),
    ('ABS03', 'deces_parent', 'Décès du père ou de la mère', dict(FAMILLE, duree=Decimal(5))),
    ('ABS03', 'deces_frere_soeur', "Décès d'un frère ou d'une sœur", dict(FAMILLE, duree=Decimal(2))),
    ('ABS03', 'deces_beaux_parents', "Décès d'un beau-père ou d'une belle-mère", dict(FAMILLE, duree=Decimal(2))),
    ('ABS03', 'naissance', "Naissance d'un enfant", dict(FAMILLE, duree=Decimal(2))),
    ('ABS03', 'bapteme', "Baptême d'un enfant", dict(FAMILLE, duree=Decimal(1))),
    ('ABS03', 'communion', "Première communion d'un enfant", dict(FAMILLE, duree=Decimal(1))),
    ('ABS03', 'demenagement', 'Déménagement', dict(FAMILLE, duree=Decimal(1))),
    ('ABS04', 'conge_maternite', 'Congé de maternité',
     dict(public='F', unite='calendaire', demi_journee=False, mode_duree='plafond', duree=Decimal(98),
          justificatif='obligatoire', type_piece='certificat_medical', confidentiel=True,
          reference_reglementaire=f'{CODE} — durée à valider')),
    ('ABS04', 'repos_accouchement', 'Repos après accouchement',
     dict(public='F', unite='calendaire', demi_journee=False, justificatif='obligatoire',
          type_piece='certificat_medical', confidentiel=True)),
    ('ABS04', 'allaitement', "Congé lié à l'allaitement", dict(public='F', confidentiel=True)),
    ('ABS04', 'obligations_familiales', 'Autorisation pour obligations familiales', dict()),
    ('ABS04', 'disponibilite_enfant', 'Mise en disponibilité pour élever un enfant',
     dict(remuneration='sans_solde', unite='calendaire', demi_journee=False)),
    ('ABS04', 'disponibilite_handicap', 'Mise en disponibilité pour un enfant en situation de handicap',
     dict(remuneration='sans_solde', unite='calendaire', demi_journee=False, confidentiel=True)),
    ('ABS05', 'autorisation_personnelle', "Autorisation d'absence personnelle", dict()),
    ('ABS05', 'demarches_administratives', 'Démarches administratives', dict()),
    ('ABS05', 'examen_concours', 'Examen ou concours', dict(justificatif='facultatif', type_piece='convocation')),
    ('ABS05', 'motif_religieux', 'Motif religieux', dict()),
    ('ABS05', 'urgence_familiale', 'Urgence familiale', dict(a_posteriori=True, delai_a_posteriori_jours=2)),
    ('ABS06', 'formation_professionnelle', 'Formation professionnelle', dict(justificatif='facultatif',
                                                                            type_piece='convocation')),
    ('ABS06', 'formation_syndicale', 'Formation syndicale', dict(justificatif='facultatif', type_piece='convocation')),
    ('ABS06', 'seminaire', 'Participation à un séminaire', dict()),
    ('ABS07', 'sans_solde', "Autorisation d'absence sans solde", dict(remuneration='sans_solde')),
    ('ABS07', 'mise_disponibilite', 'Mise en disponibilité',
     dict(remuneration='sans_solde', unite='calendaire', demi_journee=False)),
    ('ABS08', 'accident_travail', 'Accident du travail',
     dict(MEDICAL, type_piece='declaration_accident', reference_reglementaire=CODE)),
    ('ABS08', 'maladie_professionnelle', 'Maladie professionnelle',
     dict(MEDICAL, type_piece='certificat_medical', reference_reglementaire=CODE)),
    ('ABS09', 'convocation_administrative', 'Convocation administrative ou judiciaire',
     dict(justificatif='obligatoire', type_piece='convocation')),
    ('ABS09', 'obligations_militaires', 'Obligations militaires',
     dict(justificatif='obligatoire', type_piece='convocation', unite='calendaire', demi_journee=False)),
    ('ABS09', 'detention', 'Détention préventive ou garde à vue',
     dict(remuneration='sans_solde', unite='calendaire', demi_journee=False, a_posteriori=True, confidentiel=True,
          reference_reglementaire=f'{CODE} — dans les conditions prévues')),
    ('ABS10', 'absence_injustifiee', 'Absence injustifiée',
     dict(mode_saisie='constat', remuneration='sans_solde', validation_hierarchique=False, regularisable=True,
          delai_regularisation_jours=2)),
]


def creer(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    Responsabilite = apps.get_model('api', 'Responsabilite')
    TypeDemande = apps.get_model('demandes', 'TypeDemande')
    TypePiece = apps.get_model('demandes', 'TypePiece')
    VersionWorkflow = apps.get_model('workflow', 'VersionWorkflow')
    Etape = apps.get_model('workflow', 'Etape')
    RegleDesignation = apps.get_model('workflow', 'RegleDesignation')
    Parametres = apps.get_model('absences', 'ParametresAbsence')
    Compteur = apps.get_model('absences', 'CompteurAbsence')
    TypeAbsence = apps.get_model('absences', 'TypeAbsence')

    Group.objects.get_or_create(name='gestionnaire_rh')
    rh, _ = Responsabilite.objects.get_or_create(code='GESTIONNAIRE_RH', defaults={
        'libelle': 'Gestionnaire RH', 'portee': 'globale', 'multiple': True})
    params = Parametres.objects.first() or Parametres.objects.create(
        jours_ouvrables=[0, 1, 2, 3, 4, 5], jours_ouvres=[0, 1, 2, 3, 4], demi_journees=True)
    params.responsabilites_rh.add(rh)
    params.responsabilites_constat.add(rh)

    pieces = {}
    for code, libelle in PIECES:
        pieces[code], _ = TypePiece.objects.get_or_create(code=code, defaults={'libelle': libelle})

    debut = timezone.localdate().replace(month=1, day=1)
    compteurs = {}
    compteurs['conges'], _ = Compteur.objects.get_or_create(code='conges', defaults=dict(
        libelle='Congés annuels', mode='acquisition', droit=Decimal('2.2'), unite='ouvrable', periode='civile',
        report_autorise=True, date_debut=debut, ordre=10))
    compteurs['permissions'], _ = Compteur.objects.get_or_create(code='permissions', defaults=dict(
        libelle='Permissions exceptionnelles', mode='dotation', droit=Decimal(10), unite='ouvrable', periode='civile',
        anciennete_min_mois=6, date_debut=debut, ordre=20))

    categories = {}
    for ordre, (code, libelle, icone, couleur, description) in enumerate(CATEGORIES, start=1):
        td, cree = TypeDemande.objects.get_or_create(code=code, defaults=dict(
            libelle=libelle, famille='absence', prefixe_reference=code, icone=icone, ordre=100 + ordre,
            description=description, avec_montant=False, paiement_fractionne_autorise=False,
            mode_cloture='automatique', annulation_demandeur=['en_validation', 'a_corriger'],
            parametres={'couleur': couleur}))
        categories[code] = td
        if not cree:
            continue
        v = VersionWorkflow.objects.create(
            type_demande=td, numero=1, etat='publiee', publiee_le=timezone.now(),
            commentaire_version='Circuit initial : N+1 puis Gestionnaire RH, selon les règles du type.')
        n1 = Etape.objects.create(
            version=v, ordre=1, code='n_plus_1', libelle='Validation du N+1', actions_autorisees=TOUTES,
            valideur_introuvable='sauter',
            condition={'champ': 'absence.validation_hierarchique', 'op': '=', 'valeur': 'oui'})
        RegleDesignation.objects.create(etape=n1, mode='relation', relation='n_plus_1')
        e = Etape.objects.create(
            version=v, ordre=2, code='rh', libelle='Validation RH', actions_autorisees=TOUTES,
            auto_validation_demandeur='remonter',
            condition={'champ': 'absence.validation_rh', 'op': '=', 'valeur': 'oui'})
        RegleDesignation.objects.create(etape=e, mode='responsabilite', responsabilite=rh)

    for ordre, (categorie, code, libelle, regles) in enumerate(TYPES, start=1):
        valeurs = {**DEFAUT, **regles}
        valeurs['compteur'] = compteurs.get(valeurs['compteur'])
        valeurs['type_piece'] = pieces.get(valeurs['type_piece']) if valeurs['justificatif'] != 'aucun' else None
        TypeAbsence.objects.get_or_create(code=code, defaults=dict(
            valeurs, libelle=libelle, categorie=categories[categorie], ordre=ordre * 10))


class Migration(migrations.Migration):

    dependencies = [
        ('absences', '0001_initial'),
        ('api', '0011_user_date_embauche_user_sexe'),
        ('demandes', '0009_alter_typedemande_famille'),
        ('workflow', '0005_action_vehicule'),
        ('auth', '0012_alter_user_first_name_max_length'),
    ]

    operations = [
        migrations.RunPython(creer, migrations.RunPython.noop),
    ]
