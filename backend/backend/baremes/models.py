"""
Barèmes financiers datés (§3.6) : per diem, tarifs kilométriques, tarifs de
transport par ville, forfaits des rubriques de frais, taux de change. Une ligne n'est jamais modifiée : un changement = une nouvelle
ligne avec sa date d'effet (historique complet). Les demandes soumises
gardent une copie des barèmes appliqués (aucun effet rétroactif).
"""
from django.conf import settings
from django.db import models

TYPES_MISSION = [('locale', 'Mission locale'), ('hors_pays', 'Mission hors pays')]


class LigneBareme(models.Model):
    date_effet = models.DateField(db_index=True)
    motif = models.CharField(max_length=255, blank=True)
    modifie_par = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='+')
    modifie_le = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True
        ordering = ['-date_effet', '-id']


class PerDiem(LigneBareme):
    type_mission = models.CharField(max_length=10, choices=TYPES_MISSION)
    categorie = models.ForeignKey('api.Categoriesalarie', on_delete=models.PROTECT, related_name='per_diems')
    montant = models.DecimalField(max_digits=14, decimal_places=2)
    devise = models.CharField(max_length=3)

    CLE = ('type_mission', 'categorie')

    def __str__(self):
        return f"Per diem {self.get_type_mission_display().lower()} · {self.categorie} : {self.montant:,.0f} {self.devise}".replace(',', ' ')


class TarifKilometrique(LigneBareme):
    """
    Tarif par km d'un moyen « au kilomètre » (voiture, moto…). Moyen vide = tous les
    moyens au kilomètre ; catégorie vide = toutes les catégories.
    """
    type_mission = models.CharField(max_length=10, choices=TYPES_MISSION, default='locale')
    moyen = models.ForeignKey('missions.MoyenTransport', on_delete=models.PROTECT, null=True, blank=True,
                              related_name='tarifs_km')
    categorie = models.ForeignKey('api.Categoriesalarie', on_delete=models.PROTECT, null=True, blank=True,
                                  related_name='tarifs_km')
    montant = models.DecimalField(max_digits=10, decimal_places=2)
    devise = models.CharField(max_length=3)

    CLE = ('type_mission', 'moyen', 'categorie')

    def __str__(self):
        return f"Tarif kilométrique {self.get_type_mission_display().lower()} · {self.categorie or 'toutes catégories'} : {self.montant} {self.devise}/km"


class TarifTransportVille(LigneBareme):
    """Transport sans véhicule personnel, aller-retour inclus, même tarif pour toutes les catégories."""
    ville = models.ForeignKey('missions.Ville', on_delete=models.PROTECT, related_name='tarifs_transport')
    montant = models.DecimalField(max_digits=14, decimal_places=2)
    devise = models.CharField(max_length=3)

    CLE = ('ville',)

    def __str__(self):
        return f"Transport {self.ville} : {self.montant:,.0f} {self.devise}".replace(',', ' ')


class ForfaitTransportHorsPays(LigneBareme):
    """
    Ancien forfait « trajet vers l'aéroport » imposé aux missions hors pays. Remplacé par
    la rubrique de frais « Trajet vers l'aéroport » (missions.0010) ; conservé pour
    l'historique des barèmes et des demandes figées avant ce changement.
    """
    montant = models.DecimalField(max_digits=14, decimal_places=2)
    devise = models.CharField(max_length=3)

    CLE = ()

    def __str__(self):
        return f"Forfait transport hors pays : {self.montant:,.0f} {self.devise}".replace(',', ' ')


class TarifRubrique(LigneBareme):
    """Montant d'une rubrique de frais au forfait (fixe ou par jour)."""
    rubrique = models.ForeignKey('missions.RubriqueFrais', on_delete=models.PROTECT, related_name='tarifs')
    montant = models.DecimalField(max_digits=14, decimal_places=2)
    devise = models.CharField(max_length=3)

    CLE = ('rubrique',)

    def __str__(self):
        return f"{self.rubrique} : {self.montant:,.0f} {self.devise}".replace(',', ' ')


class TauxChange(LigneBareme):
    """1 unité de `devise` = `taux` unités de la devise de référence."""
    devise = models.CharField(max_length=3)
    taux = models.DecimalField(max_digits=18, decimal_places=6)

    CLE = ('devise',)

    def __str__(self):
        return f"Taux de change 1 {self.devise} = {self.taux.normalize()}"

