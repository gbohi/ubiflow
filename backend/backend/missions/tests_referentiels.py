"""Moyens de transport et rubriques de frais paramétrables, tarifs km par moyen, véhicule de location."""
from baremes.models import TarifKilometrique, TarifRubrique
from demandes.models import Demande
from workflow.tests import J0

from .models import Distance, MoyenTransport, RubriqueFrais
from . import tests as base


class ReferentielsTests(base.CalculTests):
    def test_rubrique_forfait_et_par_jour(self):
        peage = RubriqueFrais.objects.get(code='peage')
        peage.mode_montant = 'forfait'
        peage.save()
        TarifRubrique.objects.create(rubrique=peage, montant=5000, devise='XOF', date_effet=J0, motif='x')
        repas = RubriqueFrais.objects.create(code='repas', libelle='Repas', mode_montant='par_jour', missions='toutes',
                                             classement_note='divers')
        TarifRubrique.objects.create(rubrique=repas, montant=2000, devise='XOF', date_effet=J0, motif='x')
        r = self.calculer(frais=[{'rubrique': 'peage', 'auto': True, 'origine': 'transport_commun'},
                                 {'rubrique': 'repas'}])
        self.assertEqual(r['erreurs'], [])
        par = {l['rubrique']: l['montant_ref'] for l in r['lignes']}
        self.assertEqual(par['peage'], '5000.00')
        self.assertEqual(par['repas'], '8000.00')        # 4 jours × 2 000

    def test_rubrique_saisie_montant_obligatoire(self):
        with self.assertRaises(Exception):
            self.calculer(frais=[{'rubrique': 'hebergement'}])

    def test_moyen_inactif_refuse(self):
        MoyenTransport.objects.filter(code='transport_commun').update(actif=False)
        with self.assertRaises(Exception):
            self.calculer()

    def test_tarif_km_par_moyen(self):
        Distance.objects.create(ville_a=self.bouake, ville_b=self.abidjan, km=350)
        TarifKilometrique.objects.create(montant=100, devise='XOF', date_effet=J0, motif='x')
        moto = MoyenTransport.objects.create(code='moto', libelle='Moto personnelle', mode_calcul='kilometrique',
                                             missions='locale')
        TarifKilometrique.objects.create(moyen=moto, montant=40, devise='XOF', date_effet=J0, motif='x')
        r = self.calculer(possede_vehicule=True, moyen_transport='moto')
        self.assertEqual(r['lignes'][1]['montant_ref'], '28000.00')     # 700 km × 40
        r = self.calculer(possede_vehicule=True, moyen_transport='vehicule_personnel')
        self.assertEqual(r['lignes'][1]['montant_ref'], '70000.00')     # tarif commun

    def test_location_montant_saisi(self):
        r = self.calculer(moyen_transport='location_vehicule', montant_transport_manuel='90000',
                          justification_transport='Location 4 jours', vehicule_immatriculation='ab 123 cd')
        self.assertEqual(r['erreurs'], [])
        self.assertEqual(r['lignes'][1]['montant_ref'], '90000.00')


class ReferentielsApiTests(base.MissionBase):
    def test_droits_et_rattachements(self):
        self.en(self.agent)
        r = self.client.get('/api/api/moyens-transport/?actifs=1&type_mission=locale')
        self.assertEqual(r.status_code, 200)
        codes = [m['code'] for m in r.data]
        self.assertIn('vehicule_personnel', codes)
        self.assertNotIn('vehicule_personnel', [m['code'] for m in self.client.get(
            '/api/api/moyens-transport/?actifs=1&type_mission=hors_pays').data])
        self.assertEqual(self.client.post('/api/api/rubriques-frais/', {'libelle': 'Repas'}, format='json').status_code,
                         403)
        fin = self.user('fin', groupes=('admin_finances',))
        self.en(fin)
        r = self.client.post('/api/api/rubriques-frais/', {'libelle': 'Frais de repas', 'mode_montant': 'par_jour',
                                                            'missions': 'toutes', 'classement_note': 'divers'},
                             format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data['code'], 'frais_de_repas')
        rid = r.data['id']
        # Une rubrique ne peut pas être rattachée à elle-même
        r = self.client.patch(f'/api/api/rubriques-frais/{rid}/', {'rattachees': [rid]}, format='json')
        self.assertEqual(r.status_code, 400)
        heb = RubriqueFrais.objects.get(code='hebergement')
        r = self.client.patch(f'/api/api/rubriques-frais/{rid}/', {'rattachees': [heb.pk]}, format='json')
        self.assertEqual(r.status_code, 200, r.data)

    def test_suppression_protegee_et_vehicule(self):
        did = self.creer_mission(moyen_transport='location_vehicule', montant_transport_manuel='90000',
                                 justification_transport='Location')
        m = Demande.objects.get(pk=did).donnees['mission']
        self.assertTrue(m['infos_vehicule'])
        admin = self.user('adm', groupes=('admin',))
        self.en(admin)
        loc = MoyenTransport.objects.get(code='location_vehicule')
        self.assertEqual(self.client.delete(f'/api/api/moyens-transport/{loc.pk}/').status_code, 400)
        # Le demandeur complète le véhicule plus tard
        autre = self.user('tiers')
        self.en(autre)
        url = f'/api/api/demandes/{did}/vehicule/'
        self.assertIn(self.client.patch(url, {'vehicule_immatriculation': 'x'}, format='json').status_code, (403, 404))
        self.en(self.agent)
        r = self.client.patch(url, {'vehicule_immatriculation': 'ab 123 cd', 'vehicule_description': 'Toyota Hilux'},
                              format='json')
        self.assertEqual(r.status_code, 200, r.data)
        m = Demande.objects.get(pk=did).donnees['mission']
        self.assertEqual((m['vehicule_immatriculation'], m['vehicule_description']), ('AB 123 CD', 'Toyota Hilux'))
