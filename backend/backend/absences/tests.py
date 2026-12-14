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
from notifications.models import Notification
from tresorerie.services import annuler_definitivement
from workflow.tests import J0, Base

from . import calendrier, compteurs
from .models import CompteurAbsence, MouvementCompteur, ParametresAbsence, TypeAbsence

D = Decimal


def jour_ouvrable_passe():
    """Dernier jour ouvrable avant aujourd'hui (ni dimanche ni férié) : les tests ne dépendent pas du jour où ils tournent."""
    j = timezone.localdate() - timedelta(days=1)
    while not calendrier.duree(j, j, 'ouvrable'):
        j -= timedelta(days=1)
    return j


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
        debut = jour_ouvrable_passe()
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


class SoldesEtRepriseTests(AbsenceBase):
    def test_ajustement_reserve_aux_rh_et_motif(self):
        c = CompteurAbsence.objects.get(code='conges')
        avant = D(compteurs.situation(self.agent, c)['solde'])
        self.en(self.agent)
        r = self.client.post('/api/api/absences/ajustements/', {'user': self.agent.pk, 'compteur': 'conges',
                                                                 'jours': 3, 'motif': 'x'}, format='json')
        self.assertEqual(r.status_code, 403)
        self.en(self.rh)
        r = self.client.post('/api/api/absences/ajustements/', {'user': self.agent.pk, 'compteur': 'conges',
                                                                 'jours': '2,5', 'motif': ''}, format='json')
        self.assertEqual(r.status_code, 400)
        r = self.client.post('/api/api/absences/ajustements/', {'user': self.agent.pk, 'compteur': 'conges',
                                                                 'jours': '2,5', 'motif': 'Erreur de saisie'},
                             format='json')
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(D(r.data['solde']), avant + D('2.5'))
        r = self.client.get(f'/api/api/absences/mouvements/?user={self.agent.pk}&compteur=conges')
        self.assertEqual(r.data[0]['nature'], 'ajustement')
        r = self.client.get('/api/api/absences/soldes-salaries/?search=agent')
        self.assertEqual(r.data['salaries'][0]['soldes']['conges']['solde'], str(avant + D('2.5')))

    def test_reprise_excel(self):
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.append(['Matricule', 'Compteur', 'Solde', 'Date', 'Motif'])
        ws.append(['AGENT', 'conges', 12.5, timezone.localdate().strftime('%d/%m/%Y'), 'Ancien système'])
        ws.append(['inconnu', 'conges', 3, None, ''])
        flux = BytesIO()
        wb.save(flux)
        fichier = lambda: SimpleUploadedFile('soldes.xlsx', flux.getvalue())
        self.en(self.rh)
        self.assertEqual(self.client.get('/api/api/absences/reprise/').status_code, 200)
        r = self.client.post('/api/api/absences/reprise/', {'fichier': fichier(), 'enregistrer': '1'})
        self.assertEqual((r.data['erreurs'], r.data['enregistre']), (1, False))
        ws.delete_rows(3)
        flux = BytesIO()
        wb.save(flux)
        r = self.client.post('/api/api/absences/reprise/', {'fichier': fichier(), 'enregistrer': '1'})
        self.assertTrue(r.data['enregistre'], r.data)
        c = CompteurAbsence.objects.get(code='conges')
        self.assertEqual(D(compteurs.situation(self.agent, c)['solde']), D('12.5'))

    def test_reprise_tardive_conserve_les_mouvements_posterieurs(self):
        # Reprise saisie aujourd'hui pour un solde connu à une date passée : une absence décomptée
        # dans l'application après cette date reste déduite du solde repris
        c = CompteurAbsence.objects.get(code='conges')
        auj = timezone.localdate()
        veille = auj - timedelta(days=1)
        if compteurs.periode_de(c, self.agent, veille) != compteurs.periode_de(c, self.agent, auj):
            self.skipTest('changement de période')
        compteurs.actualiser(self.agent, c, auj)
        MouvementCompteur.objects.create(user=self.agent, compteur=c, periode=compteurs.periode_de(c, self.agent, auj),
                                         date=auj, nature='ajustement', jours=D('-3'), motif='Congé pris')
        compteurs.reprendre(self.agent, c, D('20'), veille, self.rh, 'Ancien système')
        apres = sum((m.jours for m in MouvementCompteur.objects.filter(user=self.agent, compteur=c, date__gt=veille)), D('0'))
        self.assertLessEqual(apres, D('-3') + D('5'))    # le congé de 3 jours est bien postérieur
        self.assertEqual(D(compteurs.situation(self.agent, c, auj)['solde']), D('20') + apres)

    def test_compteur_desactive_ni_controle_ni_decompte(self):
        c = CompteurAbsence.objects.get(code='conges')
        c.actif = False
        c.save()
        TypeAbsence.objects.filter(compteur=c).update(validation_hierarchique=False, validation_rh=False)
        t = TypeAbsence.objects.filter(compteur=c, actif=True, mode_saisie='demande').first()
        debut = timezone.localdate() + timedelta(days=60)
        # Durée bien au-delà de tout solde : acceptée puisque les soldes ne sont pas gérés
        pk = self.creer_absence(t.categorie, type_absence=t.code, debut=str(debut), fin=str(debut + timedelta(days=45)))
        self.soumettre(pk)
        self.assertFalse(MouvementCompteur.objects.filter(demande_id=pk).exists())
        self.en(self.agent)
        self.assertNotIn('conges', [s['compteur'] for s in self.client.get('/api/api/absences/soldes/').data])

    def test_actualisation_planifiee(self):
        from . import suivi
        n, _ = suivi.traiter()
        self.assertGreater(n, 0)
        self.assertTrue(MouvementCompteur.objects.filter(user=self.agent).exists())


class ConstatTests(AbsenceBase):
    def setUp(self):
        super().setUp()
        self.abs10 = TypeDemande.objects.get(code='ABS10')

    def constater(self, user, attendu=201, **absence):
        self.en(user)
        hier = jour_ouvrable_passe()
        r = self.client.post('/api/api/absences/constats/', {'salarie': self.agent.pk, 'absence': {
            'type_absence': 'absence_injustifiee', 'debut': str(hier), 'fin': str(hier), **absence}}, format='json')
        self.assertEqual(r.status_code, attendu, r.data)
        return r.data

    def test_constat_par_n1_puis_regularisation(self):
        self.assertEqual(self.constater(self.autre, attendu=403).get('id'), None)
        c = self.constater(self.chef)
        constat = Demande.objects.get(pk=c['id'])
        self.assertEqual((constat.demandeur, constat.cree_par, constat.statut), (self.agent, self.chef, 'en_validation'))
        self.assertTrue(Notification.objects.filter(destinataire=self.agent, evenement='absence_constatee').exists())
        self.en(self.agent)
        self.assertEqual(self.client.get('/api/api/absences/a-regulariser/').data[0]['id'], constat.pk)
        # Régularisation : absence justifiée sur la même journée (chevauchement toléré avec le constat)
        hier = str(jour_ouvrable_passe())
        TypeAbsence.objects.filter(code='autorisation_personnelle').update(validation_rh=False)
        pk = self.creer_absence(TypeDemande.objects.get(code='ABS05'), type_absence='autorisation_personnelle',
                                debut=hier, fin=hier, regularise=constat.pk)
        self.soumettre(pk)
        self.agir(pk, self.chef)
        self.assertEqual(Demande.objects.get(pk=constat.pk).statut, 'annulee')

    def test_regularisation_hors_delai(self):
        c = self.constater(self.chef)
        Demande.objects.filter(pk=c['id']).update(soumise_le=timezone.now() - timedelta(days=10))
        hier = str(jour_ouvrable_passe())
        pk = self.creer_absence(TypeDemande.objects.get(code='ABS05'), type_absence='autorisation_personnelle',
                                debut=hier, fin=hier, regularise=c['id'])
        self.assertIn('délai de régularisation', str(self.soumettre(pk, attendu=400)))

    def test_apercu_et_fiche_du_constat(self):
        hier = str(jour_ouvrable_passe())
        saisie = {'type_absence': 'absence_injustifiee', 'debut': hier, 'fin': hier}
        # Aperçu du calcul par le N+1 pour son collaborateur, en mode constat ; refusé à un tiers
        self.en(self.chef)
        r = self.client.post('/api/api/absences/calculer/', {'categorie': self.abs10.pk, 'absence': saisie,
                                                             'demandeur': self.agent.pk, 'mode_saisie': 'constat'}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(r.data['absence']['constat'])
        self.en(self.autre)
        r = self.client.post('/api/api/absences/calculer/', {'categorie': self.abs10.pk, 'absence': saisie,
                                                             'demandeur': self.agent.pk, 'mode_saisie': 'constat'}, format='json')
        self.assertEqual(r.status_code, 403)
        # Fiche : date limite de régularisation
        c = self.constater(self.chef)
        self.en(self.agent)
        a = self.client.get(f"/api/api/demandes/{c['id']}/").data['absence']
        self.assertTrue(a['constat'])
        self.assertIsNotNone(a['regularisable_jusqu_au'])

    def test_constat_par_n1_desactive(self):
        p = ParametresAbsence.charger()
        p.constat_par_n_plus_1 = False
        p.save()
        self.constater(self.chef, attendu=403)
        self.constater(self.rh)


class CalendrierEquipeTests(AbsenceBase):
    def test_equipe_voit_et_confidentialite(self):
        debut = jour_ouvrable_passe()
        pk = self.creer_absence(self.abs02, type_absence='maladie', debut=str(debut), fin=str(debut))
        self.soumettre(pk)
        du = str(debut.replace(day=1))
        # Collègue de même N+1 : voit l'absence, sous le libellé de la catégorie
        self.en(self.autre)
        r = self.client.get(f'/api/api/absences/calendrier/?du={du}&au={debut}')
        ab = [a for a in r.data['absences'] if a['user'] == self.agent.pk]
        self.assertEqual(ab[0]['libelle'], self.abs02.libelle)
        self.assertIsNone(ab[0]['id'])
        # Visibilité « ses propres absences » : plus rien
        p = ParametresAbsence.charger()
        p.calendrier_visibilite = 'aucun'
        p.save()
        r = self.client.get(f'/api/api/absences/calendrier/?du={du}&au={debut}')
        self.assertFalse([a for a in r.data['absences'] if a['user'] == self.agent.pk])
        # Le N+1 garde la vue de son équipe ? non : réglage « aucun » ; les RH voient tout
        self.en(self.rh)
        r = self.client.get(f'/api/api/absences/calendrier/?du={du}&au={debut}')
        self.assertEqual([a['libelle'] for a in r.data['absences'] if a['user'] == self.agent.pk], ['Maladie ordinaire'])


class RapportsTests(AbsenceBase):
    def test_export_paie_et_statistiques(self):
        TypeAbsence.objects.filter(code='sans_solde').update(validation_rh=False)
        debut = lundi_prochain()
        pk = self.creer_absence(TypeDemande.objects.get(code='ABS07'), type_absence='sans_solde',
                                debut=str(debut), fin=str(debut + timedelta(days=1)))
        self.soumettre(pk)
        self.agir(pk, self.chef)
        du, au = debut.replace(day=1), debut + timedelta(days=40)
        self.en(self.agent)
        self.assertEqual(self.client.get(f'/api/api/absences/export-paie/?du={du}&au={au}').status_code, 403)
        self.en(self.rh)
        r = self.client.get(f'/api/api/absences/export-paie/?du={du}&au={au}')
        self.assertEqual(r.status_code, 200)
        from io import BytesIO
        from openpyxl import load_workbook
        ws = load_workbook(BytesIO(r.content)).worksheets[0]
        ligne = [c.value for c in ws[2]]
        attendu = float(calendrier.duree(debut, debut + timedelta(days=1), 'ouvrable'))
        self.assertEqual((ligne[0], ligne[12], ligne[16]), ('agent', attendu, attendu))
        r = self.client.get(f'/api/api/absences/statistiques/?du={du}&au={au}')
        self.assertEqual(D(r.data['jours_absence']), D(str(attendu)))
        self.assertEqual(r.data['par_categorie'][0]['libelle'], 'Absences sans solde')


class JustificatifTests(AbsenceBase):
    def test_rappel_puis_alerte_rh_et_piece_au_retour(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from . import suivi
        TypeAbsence.objects.filter(code='maladie').update(validation_hierarchique=False, validation_rh=False)
        j = timezone.localdate() - timedelta(days=5)
        pk = self.creer_absence(self.abs02, type_absence='maladie', debut=str(j), fin=str(j))
        TypeAbsence.objects.filter(code='maladie').update(delai_a_posteriori_jours=10)
        self.soumettre(pk)
        self.assertIn(self.statut(pk), ('approuvee', 'cloturee'))
        suivi.relancer_justificatifs()
        self.assertTrue(Notification.objects.filter(demande_id=pk, evenement='justificatif_retard').exists())
        self.assertTrue(Notification.objects.filter(demande_id=pk, evenement='justificatif_alerte_rh',
                                                    destinataire=self.rh).exists())
        n = Notification.objects.count()
        suivi.relancer_justificatifs()
        self.assertEqual(Notification.objects.count(), n)     # une seule fois
        # Le salarié peut joindre le certificat après l'approbation
        self.en(self.agent)
        self.assertFalse(self.client.get(f'/api/api/demandes/{pk}/').data['absence']['justificatif']['fourni'])
        piece = TypeAbsence.objects.get(code='maladie').type_piece_id
        r = self.client.post(f'/api/api/demandes/{pk}/documents/',
                             {'fichier': SimpleUploadedFile('certificat.pdf', b'%PDF-1.4 test'), 'type_piece': piece})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertTrue(self.client.get(f'/api/api/demandes/{pk}/').data['absence']['justificatif']['fourni'])


class ActivationTests(AbsenceBase):
    def regler(self, **valeurs):
        ParametresAbsence.objects.update(**valeurs)

    def test_module_desactive(self):
        debut = timezone.localdate() + timedelta(days=30)
        en_cours = self.creer_absence(self.abs01, type_absence='conge_paye', debut=str(debut), fin=str(debut))
        self.regler(module_actif=False)
        self.en(self.agent)
        # Catégories d'absence retirées du choix, saisie et soumission refusées, écrans fermés
        codes = [t['code'] for t in self.client.get('/api/api/types-demande/').data]
        self.assertNotIn('ABS01', codes)
        self.assertIn('ABS01', [t['code'] for t in self.client.get('/api/api/types-demande/?tous=1').data])
        self.creer_absence(self.abs01, attendu=400, type_absence='conge_paye', debut=str(debut), fin=str(debut))
        self.assertIn('désactivé', str(self.soumettre(en_cours, attendu=400)))
        for url in ('calendrier', 'soldes', 'a-regulariser'):
            self.assertEqual(self.client.get(f'/api/api/absences/{url}/').status_code, 403, url)
        r = self.client.get('/api/api/absences/referentiel/').data
        self.assertEqual((r['module_actif'], r['soldes_actifs']), (False, False))
        # Le paramétrage reste accessible au gestionnaire RH pour le réactiver
        self.en(self.user('grh', groupes=('gestionnaire_rh',)))
        r = self.client.put('/api/api/absences/parametres/', {'module_actif': True}, format='json')
        self.assertEqual(r.status_code, 200, r.data)
        self.en(self.agent)
        self.soumettre(en_cours)

    def test_soldes_desactives(self):
        self.regler(soldes_actifs=False)
        TypeAbsence.objects.filter(code='conge_paye').update(validation_hierarchique=False, validation_rh=False)
        debut = timezone.localdate() + timedelta(days=60)
        # Au-delà de tout solde : acceptée, rien n'est décompté ni généré
        pk = self.creer_absence(self.abs01, type_absence='conge_paye', debut=str(debut), fin=str(debut + timedelta(days=45)))
        self.soumettre(pk)
        self.assertFalse(MouvementCompteur.objects.exists())
        from . import suivi
        self.assertEqual(suivi.traiter()[0], 0)
        self.en(self.agent)
        self.assertEqual(self.client.get('/api/api/absences/soldes/').status_code, 403)
        self.assertEqual(self.client.get('/api/api/absences/calendrier/').status_code, 200)
        self.assertFalse(self.client.get('/api/api/absences/referentiel/').data['soldes_actifs'])


class RecapitulatifTests(AbsenceBase):
    def test_portees_detail_et_confidentialite(self):
        TypeAbsence.objects.filter(code='maladie').update(validation_hierarchique=False, validation_rh=False)
        j = jour_ouvrable_passe()
        pk = self.creer_absence(self.abs02, type_absence='maladie', debut=str(j), fin=str(j))
        self.soumettre(pk)
        q = f'du={j}&au={j}'
        url = '/api/api/absences/recapitulatif/'
        # Le salarié : lui-même, avec les jours non rémunérés
        self.en(self.agent)
        r = self.client.get(f'{url}?{q}').data
        self.assertEqual((r['portee'], [x['id'] for x in r['lignes']]), ('soi', [self.agent.pk]))
        self.assertEqual(D(r['lignes'][0]['jours']), D('1'))
        self.assertIsNotNone(r['lignes'][0]['non_remuneres'])
        # Le N+1 : son équipe ; type confidentiel masqué, pas de donnée de paie
        self.en(self.chef)
        r = self.client.get(f'{url}?{q}').data
        self.assertEqual(r['portee'], 'equipe')
        ligne = next(x for x in r['lignes'] if x['id'] == self.agent.pk)
        self.assertIsNone(ligne['non_remuneres'])
        d = self.client.get(f'{url}{self.agent.pk}/?{q}').data
        self.assertEqual((d['absences'][0]['libelle'], d['absences'][0]['confidentiel']), (self.abs02.libelle, True))
        r = self.client.get(f'{url}?{q}&type_absence=maladie').data
        self.assertNotIn(self.agent.pk, [x['id'] for x in r['lignes']])
        self.assertIn(self.agent.pk, [x['id'] for x in self.client.get(f'{url}?{q}&tous=1').data['lignes']])
        # Un collègue hors de la chaîne hiérarchique : refusé
        self.en(self.autre)
        self.assertEqual(self.client.get(f'{url}{self.agent.pk}/?{q}').status_code, 403)
        # Les RH : tout le monde, détail complet, filtre par type
        self.en(self.rh)
        r = self.client.get(f'{url}?{q}&type_absence=maladie').data
        self.assertEqual((r['portee'], [x['id'] for x in r['lignes']]), ('rh', [self.agent.pk]))
        d = self.client.get(f'{url}{self.agent.pk}/?{q}').data
        self.assertEqual(d['absences'][0]['libelle'], 'Maladie ordinaire')
        self.assertEqual(D(d['total']), D('1'))
