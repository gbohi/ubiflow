"""Demande initiée pour autrui : bénéficiaires, groupe, frais communs, étape de l'initiateur."""
from missions import tests as base
from workflow.models import Action, Tache

from .models import Demande


class PourAutruiTests(base.MissionBase):
    URL = '/api/api/demandes/pour-autrui/'

    def setUp(self):
        super().setUp()
        from api.models import Categoriesalarie, UserCategoriesalarie
        from workflow.tests import J0, h
        UserCategoriesalarie.objects.create(user=self.autre, categoriesalarie=self.cadre, date_debut=h(J0),
                                            statut=self.actif)

    def beneficiaires(self, user):
        self.en(user)
        return {c['matricule'] for c in self.client.get('/api/api/demandes/beneficiaires/').data['collaborateurs']}

    def test_beneficiaires(self):
        self.assertEqual(self.beneficiaires(self.chef), {'agent', 'autre', 'cpt'})   # son département
        self.assertEqual(self.beneficiaires(self.agent), set())
        self.assertTrue({'agent', 'autre', 'chef', 'daf'} <= self.beneficiaires(self.dg))   # DG : tout le monde

    def creer_groupe(self, attendu=201, **autres):
        mission = self.mission(moyen_transport='location_vehicule', montant_transport_manuel='90000',
                               justification_transport='Location 4 jours',
                               frais=[{'rubrique': 'hebergement', 'montant': '60000', 'devise': 'XOF'},
                                      {'rubrique': 'peage', 'montant': '8000', 'devise': 'XOF', 'commun': True}])
        r = self.client.post(self.URL, {'type_demande': self.mlo.pk, 'objet': 'Inventaire Bouaké', 'mission': mission,
                                        'beneficiaires': [self.agent.pk, self.autre.pk], 'porteur_frais': self.agent.pk,
                                        **autres}, format='json')
        self.assertEqual(r.status_code, attendu, r.data)
        return r.data

    def test_groupe_frais_communs_et_etape_initiateur(self):
        self.en(self.chef)
        r = self.creer_groupe(soumettre=True)
        self.assertEqual(len(r['demandes']), 2)
        self.assertTrue(r['groupe'].startswith('G-'))
        self.assertTrue(all(x['erreur'] is None for x in r['demandes']), r['demandes'])
        porteur = Demande.objects.get(demandeur=self.agent, groupe=r['groupe'])
        autre = Demande.objects.get(demandeur=self.autre, groupe=r['groupe'])
        self.assertEqual((porteur.cree_par, autre.cree_par), (self.chef, self.chef))
        lignes = lambda d: {l['rubrique']: l['montant_ref'] for l in d.version_courante.calcul['lignes']}
        self.assertEqual(lignes(porteur)['transport'], '90000.00')
        self.assertEqual(lignes(porteur)['peage'], '8000.00')
        self.assertEqual(lignes(autre)['transport'], '0.00')            # véhicule porté par l'agent
        self.assertNotIn('peage', lignes(autre))
        self.assertEqual(lignes(autre)['hebergement'], '60000.00')      # frais personnels conservés
        self.assertIn('AGENT', autre.donnees['mission']['frais_communs_portes_par'])
        # Étape du N+1 (l'initiateur) validée à l'initiation
        t = Tache.objects.get(etape_instance__instance__demande=autre, valideur=self.chef)
        self.assertEqual(t.decision, 'approuvee')
        self.assertTrue(Action.objects.filter(demande=autre, type='auto_approbation',
                                              motif__startswith="Validée à l'initiation").exists())
        # Fiche : les autres demandes du groupe
        self.en(self.autre)
        d = self.client.get(f'/api/api/demandes/{autre.pk}/').data
        self.assertEqual([x['id'] for x in d['groupe_demandes']], [porteur.pk])

    def test_droits(self):
        self.en(self.agent)
        r = self.client.post(self.URL, {'type_demande': self.mlo.pk, 'objet': 'x', 'mission': self.mission(),
                                        'beneficiaires': [self.autre.pk]}, format='json')
        self.assertEqual(r.status_code, 403)
        self.en(self.chef)
        self.creer_groupe(attendu=400, porteur_frais=None)                # porteur obligatoire pour un groupe

    def test_initiateur_corrige_cloture_au_collaborateur(self):
        self.en(self.chef)
        r = self.client.post(self.URL, {'type_demande': self.mlo.pk, 'objet': 'Mission', 'mission': self.mission(),
                                        'beneficiaires': [self.agent.pk]}, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        pk = r.data['demandes'][0]['id']
        self.assertEqual(r.data['groupe'], '')
        r = self.client.patch(f'/api/api/demandes/{pk}/', {'objet': 'Mission corrigée'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(r.data['actions']['soumettre'])
        self.en(self.agent)
        self.assertTrue(self.client.get(f'/api/api/demandes/{pk}/').data['actions']['modifier'])
        self.en(self.autre)
        self.assertEqual(self.client.patch(f'/api/api/demandes/{pk}/', {'objet': 'x'}, format='json').status_code, 403)
