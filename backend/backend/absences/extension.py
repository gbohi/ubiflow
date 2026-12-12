"""
Extension « absence » du socle des demandes : saisie structurée
(`donnees['absence']`), contrôle des règles du type à la soumission,
décompte du compteur à l'approbation, champs utilisables dans les
conditions du circuit de la catégorie.
"""
from demandes.extensions import Extension
from workflow.erreurs import ErreurMetier

from . import compteurs, regles
from .models import ParametresAbsence, TypeAbsence

CHAMPS_SENSIBLES = ('type_absence', 'debut', 'debut_moment', 'fin', 'fin_moment', 'duree')


class ExtensionAbsence(Extension):

    def valider(self, type_demande, donnees, complet):
        if not ParametresAbsence.module_en_service():
            raise ErreurMetier({'absence': ["Le module Absences est désactivé : aucune absence ne peut être "
                                             "saisie ni soumise pour le moment."]})
        return {'absence': regles.normaliser(type_demande, donnees.get('absence'), complet)}

    def avant_soumission(self, demande, d, premiere):
        absence = (demande.donnees or {}).get('absence') or {}
        if absence.get('constat') and demande.cree_par_id == demande.demandeur_id:
            raise ErreurMetier({'absence': ["Une absence constatée est enregistrée par le N+1 ou les RH "
                                             "(Absences › Constater une absence)."]})
        resultat = regles.controler(demande.demandeur, absence, d, demande)
        if resultat['erreurs']:
            raise ErreurMetier({'absence': resultat['erreurs']})
        demande.montant_demande = demande.montant_demande_ref = None
        return {'absence': {k: absence.get(k) for k in ('type_absence', 'debut', 'fin', 'duree', 'unite')},
                'solde': resultat['solde'], 'signalements': resultat['signalements']}, \
            ('\n'.join(resultat['signalements']) or None)

    def apres_approbation(self, demande, infos=None):
        compteurs.decompter(demande)
        from . import constats
        constats.apres_regularisation(demande, infos)

    def apres_annulation(self, demande, infos=None):
        compteurs.recrediter(demande)

    def contexte(self, demande):
        a = (demande.donnees or {}).get('absence') or {}
        t = TypeAbsence.objects.filter(code=a.get('type_absence')).first()
        oui = lambda v: 'oui' if v else 'non'
        return {'absence.type': a.get('type_absence'), 'absence.duree': a.get('duree'),
                'absence.remuneration': a.get('remuneration'),
                'absence.validation_hierarchique': oui(t.validation_hierarchique) if t else None,
                'absence.validation_rh': oui(t.validation_rh) if t else None}

    def champs_condition(self, type_demande):
        return [
            {'code': 'absence.validation_hierarchique', 'libelle': 'Absence : validation hiérarchique requise (type)',
             'nature': 'liste', 'options': ['oui', 'non']},
            {'code': 'absence.validation_rh', 'libelle': 'Absence : validation RH requise (type)',
             'nature': 'liste', 'options': ['oui', 'non']},
            {'code': 'absence.type', 'libelle': "Absence : type d'absence", 'nature': 'liste',
             'options': list(TypeAbsence.objects.filter(categorie=type_demande).values_list('code', flat=True))},
            {'code': 'absence.duree', 'libelle': 'Absence : durée (jours)', 'nature': 'nombre'},
            {'code': 'absence.remuneration', 'libelle': 'Absence : rémunération', 'nature': 'liste',
             'options': [c for c, _ in TypeAbsence.REMUNERATIONS]},
        ]

    def modification_sensible(self, ancien, nouveau):
        a, n = ((x or {}).get('absence') or {} for x in (ancien, nouveau))
        return any(a.get(k) != n.get(k) for k in CHAMPS_SENSIBLES)
