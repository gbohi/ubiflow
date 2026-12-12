"""
Absences (paramétrage en trois niveaux, rien n'est codé en dur) :

  1. Catégorie  = type de demande de la famille « absence » (code, libellé,
     icône, couleur, pièces, annulation et SON circuit de validation) ;
  2. Type d'absence (maladie, mariage du salarié…) rattaché à une catégorie ;
  3. Règles de gestion du type (durée, unité, rémunération, décompte d'un
     compteur, justificatif, ancienneté, public, délais, validations…).

Les compteurs (congés annuels, permissions exceptionnelles…) portent les
droits : dotation fixe par période ou acquisition mensuelle, majorations
d'ancienneté, report. Leur solde est la somme de leurs mouvements.
"""
from django.conf import settings
from django.db import models

UNITES = [('ouvrable', 'Jour ouvrable'), ('ouvre', 'Jour ouvré'), ('calendaire', 'Jour calendaire')]
JOURS_SEMAINE = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche']


class ParametresAbsence(models.Model):
    """Réglages généraux du module (une seule ligne)."""
    # Module activé : désactivé, aucune absence ne peut être saisie ni soumise, les écrans sont masqués
    # (les demandes déjà engagées restent consultables et peuvent finir leur circuit)
    module_actif = models.BooleanField(default=True)
    # Gestion des soldes (interrupteur général) : désactivée, ni droits générés, ni contrôle, ni décompte
    soldes_actifs = models.BooleanField(default=True)
    # Jours de la semaine comptés comme jours ouvrables / ouvrés (0 = lundi … 6 = dimanche)
    jours_ouvrables = models.JSONField(default=list, blank=True)
    jours_ouvres = models.JSONField(default=list, blank=True)
    # Demi-journées autorisées dans le module (chaque type peut aussi les refuser)
    demi_journees = models.BooleanField(default=True)
    # Personnes « RH » : voient les absences confidentielles, gèrent les compteurs et constats
    responsabilites_rh = models.ManyToManyField('api.Responsabilite', blank=True, related_name='+')
    # Absences constatées (lot D) : le N+1 peut constater, ainsi que les responsabilités listées
    constat_par_n_plus_1 = models.BooleanField(default=True)
    responsabilites_constat = models.ManyToManyField('api.Responsabilite', blank=True, related_name='+')
    # Calendrier des absences : qui voit les absences de qui (les RH voient tout)
    VISIBILITES = [('aucun', 'Ses propres absences seulement'),
                   ('equipe', 'Son équipe : son N+1, ses collègues de même N+1 et ses collaborateurs'),
                   ('departement', 'Son département'), ('tous', 'Toute la société')]
    calendrier_visibilite = models.CharField(max_length=12, choices=VISIBILITES, default='equipe')
    # Absences en cours de validation affichées (distinguées) dans le calendrier
    calendrier_en_attente = models.BooleanField(default=True)
    # Justificatifs à fournir au retour : rappel au salarié N jours avant l'échéance, alerte RH après
    relance_justificatif_jours = models.PositiveSmallIntegerField(default=1)
    alerte_rh_justificatif = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "paramètres des absences"

    @classmethod
    def charger(cls):
        obj = cls.objects.first()
        if obj is None:
            obj = cls.objects.create(jours_ouvrables=[0, 1, 2, 3, 4, 5], jours_ouvres=[0, 1, 2, 3, 4])
        return obj

    @classmethod
    def module_en_service(cls):
        return cls.charger().module_actif

    @classmethod
    def soldes_en_service(cls):
        p = cls.charger()
        return p.module_actif and p.soldes_actifs


class CompteurAbsence(models.Model):
    """Droits d'absence d'un salarié (congés annuels, permissions exceptionnelles…)."""
    MODES = [('dotation', 'Droit fixe par période'), ('acquisition', 'Acquisition par mois de présence')]
    PERIODES = [('civile', 'Année civile'), ('mois', 'Année commençant au mois choisi'),
                ('anniversaire', "Date anniversaire d'embauche")]
    code = models.SlugField(max_length=30, unique=True)
    libelle = models.CharField(max_length=100)
    mode = models.CharField(max_length=12, choices=MODES, default='dotation')
    # Dotation : jours par période ; acquisition : jours par mois de présence
    droit = models.DecimalField(max_digits=6, decimal_places=2, default=0)
    unite = models.CharField(max_length=10, choices=UNITES, default='ouvrable')
    periode = models.CharField(max_length=12, choices=PERIODES, default='civile')
    mois_debut = models.PositiveSmallIntegerField(default=1)   # période « mois »
    # Ancienneté minimale (mois) pour ouvrir des droits
    anciennete_min_mois = models.PositiveIntegerField(default=0)
    # Reliquat reporté sur la période suivante (plafonné si report_max est renseigné)
    report_autorise = models.BooleanField(default=False)
    report_max = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    # Solde insuffisant : refus à la soumission, sauf si autorisé
    solde_negatif_autorise = models.BooleanField(default=False)
    # Mouvements automatiques (dotations, acquisitions, reports) générés à partir de cette date ;
    # l'historique antérieur est repris par une « reprise initiale » (import ou saisie RH)
    date_debut = models.DateField(null=True, blank=True)
    actif = models.BooleanField(default=True)
    ordre = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['ordre', 'libelle']
        verbose_name = "compteur d'absence"

    def __str__(self):
        return self.libelle


class MajorationCompteur(models.Model):
    """Jours supplémentaires par période à partir d'une ancienneté (ex. 5 ans : +1 jour)."""
    compteur = models.ForeignKey(CompteurAbsence, on_delete=models.CASCADE, related_name='majorations')
    anciennete_annees = models.PositiveIntegerField()
    jours = models.DecimalField(max_digits=6, decimal_places=2)

    class Meta:
        ordering = ['anciennete_annees']


class TypeAbsence(models.Model):
    """Type d'absence et ses règles de gestion."""
    MODES_DUREE = [('libre', 'Libre'), ('plafond', 'Plafonnée (durée maximale)'),
                   ('fixe', "Fixe par événement (durée accordée d'office)")]
    REMUNERATIONS = [('maintenue', 'Salaire maintenu'), ('partielle', 'Rémunération partielle'),
                     ('sans_solde', 'Sans solde')]
    PUBLICS = [('tous', 'Tous les salariés'), ('F', 'Femmes'), ('M', 'Hommes')]
    JUSTIFICATIFS = [('aucun', 'Aucun'), ('facultatif', 'Facultatif'), ('obligatoire', 'Obligatoire')]
    MOMENTS = [('avant', 'À la demande'), ('retour', 'Au retour (dans le délai fixé)')]
    SAISIES = [('demande', 'Demandée par le salarié'), ('constat', 'Constatée (N+1 ou RH)')]

    code = models.SlugField(max_length=30, unique=True)
    libelle = models.CharField(max_length=150)
    # Catégorie = type de demande de la famille « absence » (porte le circuit de validation)
    categorie = models.ForeignKey('demandes.TypeDemande', on_delete=models.PROTECT, related_name='types_absence',
                                  limit_choices_to={'famille': 'absence'})
    description = models.TextField(blank=True)
    reference_reglementaire = models.CharField(max_length=255, blank=True)
    # Durée
    mode_duree = models.CharField(max_length=10, choices=MODES_DUREE, default='libre')
    duree = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    unite = models.CharField(max_length=10, choices=UNITES, default='ouvrable')
    demi_journee = models.BooleanField(default=True)
    # Décompte d'un compteur (congés annuels, permissions exceptionnelles…) ; vide = aucun
    compteur = models.ForeignKey(CompteurAbsence, on_delete=models.PROTECT, null=True, blank=True,
                                 related_name='types')
    # Paie
    remuneration = models.CharField(max_length=10, choices=REMUNERATIONS, default='maintenue')
    taux_remuneration = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    # Conditions
    anciennete_min_mois = models.PositiveIntegerField(default=0)
    public = models.CharField(max_length=4, choices=PUBLICS, default='tous')
    # Justificatif
    justificatif = models.CharField(max_length=12, choices=JUSTIFICATIFS, default='aucun')
    type_piece = models.ForeignKey('demandes.TypePiece', on_delete=models.PROTECT, null=True, blank=True,
                                   related_name='+')
    moment_justificatif = models.CharField(max_length=6, choices=MOMENTS, default='avant')
    delai_justificatif_jours = models.PositiveIntegerField(null=True, blank=True)
    # Délais
    delai_prevenance_jours = models.PositiveIntegerField(default=0)
    a_posteriori = models.BooleanField(default=False)
    delai_a_posteriori_jours = models.PositiveIntegerField(null=True, blank=True)
    # Circuit (conditions disponibles dans le circuit de la catégorie)
    validation_hierarchique = models.BooleanField(default=True)
    validation_rh = models.BooleanField(default=True)
    # Type et pièces visibles du salarié, des RH et des administrateurs seulement
    confidentiel = models.BooleanField(default=False)
    # Affichée dans le calendrier d'équipe (sinon : visible du salarié, de son N+1 et des RH seulement)
    visible_calendrier = models.BooleanField(default=True)
    # Saisie : demandée par le salarié ou constatée ; régularisation d'un constat
    mode_saisie = models.CharField(max_length=8, choices=SAISIES, default='demande')
    regularisable = models.BooleanField(default=False)
    delai_regularisation_jours = models.PositiveIntegerField(null=True, blank=True)
    actif = models.BooleanField(default=True)
    ordre = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['categorie__ordre', 'ordre', 'libelle']
        verbose_name = "type d'absence"

    def __str__(self):
        return self.libelle


class MouvementCompteur(models.Model):
    """Mouvement d'un compteur : le solde est la somme des mouvements de la période."""
    NATURES = [('dotation', 'Dotation'), ('acquisition', 'Acquisition'), ('majoration', 'Majoration'),
               ('prise', 'Absence'), ('annulation', "Annulation d'absence"), ('ajustement', 'Ajustement'),
               ('reprise', 'Reprise initiale'), ('report', 'Report'), ('expiration', 'Expiration')]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='mouvements_absence')
    compteur = models.ForeignKey(CompteurAbsence, on_delete=models.PROTECT, related_name='mouvements')
    # Début de la période de droits concernée
    periode = models.DateField()
    date = models.DateField()
    nature = models.CharField(max_length=12, choices=NATURES)
    jours = models.DecimalField(max_digits=7, decimal_places=2)
    demande = models.ForeignKey('demandes.Demande', on_delete=models.SET_NULL, null=True, blank=True,
                                related_name='mouvements_compteur')
    # Clé d'unicité des mouvements automatiques (acquisition d'un mois, dotation d'une période…)
    cle = models.CharField(max_length=80, blank=True)
    motif = models.CharField(max_length=255, blank=True)
    auteur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='+')
    cree_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-id']
        constraints = [models.UniqueConstraint(fields=['user', 'compteur', 'cle'], condition=~models.Q(cle=''),
                                               name='mouvement_automatique_unique')]
