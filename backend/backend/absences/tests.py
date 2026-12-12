"""
Module absences : calendrier, règles des types, compteurs, circuit par
catégorie (N+1 puis gestionnaire RH) et confidentialité.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from api.models import AffectationResponsabilite, Responsabilite
from demandes.models import Demande, TypeDemande
from tresorerie.services import annuler_definitivement
from workflow.tests import J0, Base

from . import calendrier, compteurs
from .models import CompteurAbsence, MouvementCompteur, ParametresAbsence, TypeAbsence

D = Decimal


def lundi_prochain(semaines=2):
    d = timezone.localdate() + timedelta(weeks=semaines)
    return d - timedelta(days=d.weekday())


class CalendrierTests(TestCase):
    def test_durees_selon_unite_et_parametres(self):
        lun = date(2026, 12, 14)
        sam = lun + timedelta(days=5)
        self.assertEqual(calendrier.duree(lun, sam, 'ouvrable'), D(6))     # lundi → samedi
        self.assertEqual(calendrier.duree(lun, sam, 'ouvre'), D(5))
        self.assertEqual(calendrier.duree(lun, sam + timedelta(days=1), 'calendaire'), D(7))
        self.assertEqual(calendrier.duree(lun, lun + timedelta(days=4), 'ouvre', 'apres_midi', 'midi'), D('4'))
        # semaine paramétrable : lundi → vendredi ouvrables
        p = ParametresAbsence.charger()
        p.jours_ouvrables = [0, 1, 2, 3, 4]
        p.save()
        self.assertEqual(calendrier.duree(lun, sam, 'ouvrable'), D(5))

    def test_fin_pour_une_duree_fixe(self):
        ven = date(2026, 12, 18)
        self.assertEqual(calendrier.fin_pour(ven, D(4), 'ouvrable'), (date(2026, 12, 22), 'soir'))


class AbsenceBase(Base):
    def setUp(self):
        super().setUp()
        self.rh = self.user('rh', self.direction)
        AffectationResponsabilite.objects.create(
            user=self.rh, responsabilite=Responsabilite.objects.get(code='GESTIONNAIRE_RH'), date_debut=J0)
        self.agent.sexe, self.agent.date_embauche = 'M', date(2020, 1, 1)
        self.agent.save()
        self.abs01 = TypeDemande.objects.get(code='ABS01')
        self.abs02 = TypeDemande.objects.get(code='ABS02')
        self.abs03 = TypeDemande.objects.get(code='ABS03')

    def creer_absence(self, categorie, attendu=201, **absence):
        self.en(self.agent)
        r = self.client.post('/api/api/demandes/', {'type_demande': categorie.pk, 'objet': 'Absence',
                                                    'absence': absence}, format='json')
        self.assertEqual(r.status_code, attendu, r.data)
        return r.data.get('id')

    def ajuster(self, user, code, jours):
        c = CompteurAbsence.objects.get(code=code)
        compteurs.actualiser(user, c)
        p = compteurs.periode_de(c, user, timezone.localdate())
        MouvementCompteur.objects.create(user=user, compteur=c, periode=p, date=timezone.localdate(),
                                         nature='ajustement', jours=D(jours), motif='test')


class CircuitAbsenceTests(AbsenceBase):
    def test_conge_paye_n1_puis_rh_decompte_et_recredit(self):
        self.ajuster(self.agent, 'conges', 30)
        debut = lundi_prochain()
        pk = self.creer_absence(self.abs01, type_absence='conge_paye', debut=str(debut),
                                fin=str(debut + timedelta(days=5)))
        dem = Demande.objects.get(pk=pk)
        attendu = calendrier.duree(debut, debut + timedelta(days=5), 'ouvrable')   # fériés exclus
        self.assertEqual(D(dem.donnees['absence']['duree']), attendu)
        self.soumettre(pk)
        c = CompteurAbsence.objects.get(code='conges')
        avant = D(compteurs.situation(self.agent, c)['solde'])
        self.assertEqual(D(compteurs.situation(self.agent, c)['en_attente']), attendu)
        self.agir(pk, self.chef)              # N+1
        self.agir(pk, self.rh)                # gestionnaire RH
        self.assertIn(self.statut(pk), ('approuvee', 'cloturee'))
        self.assertEqual(D(compteurs.situation(self.agent, c)['solde']), avant - attendu)
        annuler_definitivement(Demande.objects.get(pk=pk), 'test', 'par le test')
        self.assertEqual(D(compteurs.situation(self.agent, c)['solde']), avant)

    def test_solde_insuffisant_bloque(self):
        debut = lundi_prochain()
        CompteurAbsence.objects.filter(code='conges').update(date_debut=timezone.localdate())
        pk = self.creer_absence(self.abs01, type_absence='conge_paye', debut=str(debut),
                                fin=str(debut + timedelta(days=5)))
        r = self.soumettre(pk, attendu=400)
        self.assertIn('solde disponible', str(r))

    def test_evenement_familial_duree_fixe_et_anciennete(self):
        debut = lundi_prochain()
        pk = self.creer_absence(self.abs03, type_absence='mariage_salarie', debut=str(debut))
        a = Demande.objects.get(pk=pk).donnees['absence']
        self.assertEqual((a['duree'], a['fin']), ('4', str(debut + timedelta(days=3))))
        self.agent.date_embauche = timezone.localdate() - timedelta(days=30)
        self.agent.save()
        r = self.soumettre(pk, attendu=400)
        self.assertIn('ancienneté', str(r))

    def test_public_reserve(self):
        debut = lundi_prochain()
        self.creer_absence(TypeDemande.objects.get(code='ABS04'), attendu=201, type_absence='allaitement',
                           debut=str(debut), fin=str(debut))
        pk = Demande.objects.filter(demandeur=self.agent).latest('pk').pk
        self.assertIn('réservé aux femmes', str(self.soumettre(pk, attendu=400)))

    def test_chevauchement_refuse(self):
        self.ajuster(self.agent, 'conges', 30)
        debut = lundi_prochain()
        pk = self.creer_absence(self.abs01, type_absence='conge_paye', debut=str(debut), fin=str(debut))
        self.soumettre(pk)
        pk2 = self.creer_absence(self.abs01, type_absence='conge_paye', debut=str(debut),
                                 fin=str(debut + timedelta(days=1)))
        self.assertIn('Chevauche', str(self.soumettre(pk2, attendu=400)))

    def test_circuit_parametrable_par_type(self):
        """Type sans validation RH : seule l'étape N+1 subsiste."""
        TypeAbsence.objects.filter(code='autorisation_personnelle').update(validation_rh=False)
        debut = lundi_prochain()
        pk = self.creer_absence(TypeDemande.objects.get(code='ABS05'), type_absence='autorisation_personnelle',
                                debut=str(debut), fin=str(debut))
        self.soumettre(pk)
        self.agir(pk, self.chef)
        self.assertIn(self.statut(pk), ('approuvee', 'cloturee'))

    def test_plafond(self):
        TypeAbsence.objects.filter(code='autorisation_personnelle').update(mode_duree='plafond', duree=1)
        debut = lundi_prochain()
        self.creer_absence(TypeDemande.objects.get(code='ABS05'), attendu=400, type_absence='autorisation_personnelle',
                           debut=str(debut), fin=str(debut + timedelta(days=2)))


class ConfidentialiteTests(AbsenceBase):
    def test_type_medical_masque_au_n1(self):
        debut = timezone.localdate() - timedelta(days=1)
        pk = self.creer_absence(self.abs02, type_absence='maladie', debut=str(debut), fin=str(debut),
                                motif='Paludisme')
        self.soumettre(pk)
        self.en(self.chef)
        r = self.client.get(f'/api/api/demandes/{pk}/')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('Paludisme', str(r.data))
        self.assertEqual(r.data['absence']['type_absence_libelle'], self.abs02.libelle)
        self.agir(pk, self.chef)
        self.en(self.rh)
        r = self.client.get(f'/api/api/demandes/{pk}/')
        self.assertEqual(r.data['absence']['motif'], 'Paludisme')
        self.en(self.agent)
        self.assertEqual(self.client.get(f'/api/api/demandes/{pk}/').data['absence']['motif'], 'Paludisme')


class CompteurTests(AbsenceBase):
    def test_acquisition_mensuelle_idempotente(self):
        c = CompteurAbsence.objects.get(code='conges')
        c.date_debut = date(2026, 1, 1)
        c.save()
        d = date(2026, 4, 15)
        compteurs.actualiser(self.agent, c, d)
        compteurs.actualiser(self.agent, c, d)
        self.assertEqual(compteurs.total(self.agent, c, date(2026, 1, 1)), D('6.6'))   # 3 mois × 2,2

    def test_report_plafonne(self):
        c = CompteurAbsence.objects.get(code='conges')
        c.date_debut, c.report_autorise, c.report_max = date(2025, 1, 1), True, D(5)
        c.save()
        compteurs.actualiser(self.agent, c, date(2026, 1, 10))
        self.assertEqual(compteurs.total(self.agent, c, date(2026, 1, 1)), D(5))
        self.assertEqual(compteurs.total(self.agent, c, date(2025, 1, 1)), D(0))

    def test_dotation_apres_anciennete(self):
        c = CompteurAbsence.objects.get(code='permissions')
        self.agent.date_embauche = date(2026, 3, 1)
        self.agent.save()
        self.assertFalse(compteurs.situation(self.agent, c, date(2026, 5, 1))['ouvert'])
        s = compteurs.situation(self.agent, c, date(2026, 10, 1))
        self.assertTrue(s['ouvert'])
        self.assertEqual(D(s['solde']), c.droit)

    def test_api_parametres_reserves_aux_rh(self):
        self.en(self.agent)
        self.assertEqual(self.client.put('/api/api/absences/parametres/', {}, format='json').status_code, 403)
        self.assertEqual(self.client.get('/api/api/types-absence/?categorie=%d' % self.abs03.pk).status_code, 200)
        r = self.client.get('/api/api/absences/soldes/')
        self.assertEqual(r.status_code, 200)
        r = self.client.get('/api/api/absences/referentiel/')
        self.assertEqual((r.status_code, r.data['peut_parametrer']), (200, False))
        self.assertIn('fixe', [c['code'] for c in r.data['modes_duree']])
