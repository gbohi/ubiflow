"""
Reprise des moyens de transport et rubriques de frais jusque-là figés dans le code
(mêmes codes : les demandes existantes restent lisibles), plus la location de
véhicule, le déplacement en ville et le péage avec leurs rattachements.
"""
from django.db import migrations

RUBRIQUES = [
    # code, libellé, mode, missions, classement note de frais, ordre
    ('visa', 'Frais de visa', 'saisi', 'hors_pays', 'divers', 10),
    ('aerien', 'Transport aérien', 'saisi', 'hors_pays', 'divers', 20),
    ('hebergement', 'Hébergement', 'saisi', 'toutes', 'hotel', 30),
    ('deplacement_ville', 'Déplacement en ville', 'saisi', 'toutes', 'transport', 40),
    ('peage', 'Péage', 'saisi', 'locale', 'transport', 50),
    ('autres', 'Autres frais', 'saisi', 'toutes', 'divers', 90),
]
MOYENS = [
    # code, libellé, mode de calcul, missions, infos véhicule, rubriques rattachées, ordre
    ('vehicule_personnel', 'Véhicule personnel', 'kilometrique', 'locale', False, ['deplacement_ville', 'peage'], 10),
    ('vehicule_service', 'Véhicule de service', 'aucun', 'toutes', False, [], 20),
    ('transport_commun', 'Transport en commun', 'tarif_ville', 'toutes', False, ['deplacement_ville'], 30),
    ('location_vehicule', 'Location de véhicule', 'saisi', 'toutes', True, ['deplacement_ville', 'peage'], 40),
    ('avion', 'Avion', 'tarif_ville', 'toutes', False, [], 50),
    ('autre', 'Autre', 'tarif_ville', 'toutes', False, [], 90),
]


def creer(apps, schema_editor):
    Rubrique = apps.get_model('missions', 'RubriqueFrais')
    Moyen = apps.get_model('missions', 'MoyenTransport')
    rubriques = {}
    for code, libelle, mode, missions, classement, ordre in RUBRIQUES:
        rubriques[code], _ = Rubrique.objects.get_or_create(code=code, defaults=dict(
            libelle=libelle, mode_montant=mode, missions=missions, classement_note=classement, ordre=ordre))
    for code, libelle, mode, missions, vehicule, rattachees, ordre in MOYENS:
        moyen, cree = Moyen.objects.get_or_create(code=code, defaults=dict(
            libelle=libelle, mode_calcul=mode, missions=missions, infos_vehicule=vehicule, ordre=ordre))
        if cree:
            moyen.rattachees.set([rubriques[c] for c in rattachees])


class Migration(migrations.Migration):
    dependencies = [('missions', '0007_moyens_rubriques')]
    operations = [migrations.RunPython(creer, migrations.RunPython.noop)]
