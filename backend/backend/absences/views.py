"""
API des absences :
  categories-absence/, types-absence/, compteurs-absence/ : paramétrage (RH, administrateurs)
  absences/parametres/      GET / PUT : calendrier, demi-journées, RH, constats
  absences/calculer/        POST { categorie, absence, demande? } : durée, contrôles, solde (aperçu)
  absences/soldes/          GET ?user= : situation des compteurs (soi-même ; RH pour les autres)
"""
from django.contrib.auth import get_user_model
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from api.permissions import IsAuthenticated
from demandes.models import Demande, TypeDemande
from demandes.services import peut_voir
from demandes.views import _JournalMixin
from workflow.erreurs import ErreurMetier, Interdit

from . import calendrier, compteurs, regles
from .acces import est_rh, peut_parametrer
from .models import CompteurAbsence, ParametresAbsence, TypeAbsence
from .serializers import (CategorieAbsenceSerializer, CompteurAbsenceSerializer, ParametresAbsenceSerializer,
                          TypeAbsenceSerializer)


class LectureConnecteEcritureRH(permissions.BasePermission):
    message = "Modification réservée aux gestionnaires RH et aux administrateurs."

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        return request.method in permissions.SAFE_METHODS or peut_parametrer(request.user)


class CategorieAbsenceViewSet(_JournalMixin, viewsets.ModelViewSet):
    serializer_class = CategorieAbsenceSerializer
    permission_classes = [LectureConnecteEcritureRH]
    pagination_class = None

    def get_queryset(self):
        qs = TypeDemande.objects.filter(famille='absence').order_by('ordre', 'libelle')
        return qs.filter(actif=True) if self.request.query_params.get('actifs') else qs


class TypeAbsenceViewSet(_JournalMixin, viewsets.ModelViewSet):
    serializer_class = TypeAbsenceSerializer
    permission_classes = [LectureConnecteEcritureRH]
    pagination_class = None

    def get_queryset(self):
        qs = TypeAbsence.objects.select_related('categorie', 'compteur', 'type_piece')
        p = self.request.query_params
        if p.get('actifs'):
            qs = qs.filter(actif=True, categorie__actif=True)
        if p.get('categorie'):
            qs = qs.filter(categorie_id=p['categorie'])
        if p.get('mode_saisie'):
            qs = qs.filter(mode_saisie=p['mode_saisie'])
        return qs


class CompteurAbsenceViewSet(_JournalMixin, viewsets.ModelViewSet):
    serializer_class = CompteurAbsenceSerializer
    permission_classes = [LectureConnecteEcritureRH]
    pagination_class = None
    queryset = CompteurAbsence.objects.prefetch_related('majorations', 'types')


class ParametresAbsenceView(APIView):
    permission_classes = [LectureConnecteEcritureRH]

    def get(self, request):
        return Response(ParametresAbsenceSerializer(ParametresAbsence.charger()).data)

    def put(self, request):
        from audit.services import journaliser
        obj = ParametresAbsence.charger()
        avant = ParametresAbsenceSerializer(obj).data
        s = ParametresAbsenceSerializer(obj, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        journaliser(request.user, 'parametrage.modification', obj, avant=avant, apres=s.data, request=request)
        return Response(s.data)


class ReferentielAbsenceView(APIView):
    """Listes de choix des écrans (libellés tenus côté serveur, jamais dupliqués dans les clients)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from .models import UNITES, MouvementCompteur
        liste = lambda choix: [{'code': c, 'libelle': l} for c, l in choix]
        T, C = TypeAbsence, CompteurAbsence
        return Response({
            'unites': liste(UNITES), 'modes_duree': liste(T.MODES_DUREE), 'remunerations': liste(T.REMUNERATIONS),
            'publics': liste(T.PUBLICS), 'justificatifs': liste(T.JUSTIFICATIFS), 'moments': liste(T.MOMENTS),
            'saisies': liste(T.SAISIES), 'modes_compteur': liste(C.MODES), 'periodes': liste(C.PERIODES),
            'natures_mouvement': liste(MouvementCompteur.NATURES),
            'moments_debut': liste(calendrier.MOMENTS_DEBUT.items()),
            'moments_fin': liste(calendrier.MOMENTS_FIN.items()),
            'est_rh': est_rh(request.user), 'peut_parametrer': peut_parametrer(request.user),
        })


class CalculerAbsenceView(APIView):
    """Aperçu pendant la saisie : durée, règles du type, solde du compteur (rien n'est enregistré)."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        categorie = get_object_or_404(TypeDemande, pk=request.data.get('categorie'), famille='absence')
        demande = None
        if request.data.get('demande'):
            demande = get_object_or_404(Demande, pk=request.data['demande'])
            if not peut_voir(demande, request.user):
                raise Interdit("Demande inaccessible.")
        demandeur = demande.demandeur if demande else request.user
        if request.data.get('demandeur') and not demande:
            from demandes.pour_autrui import beneficiaires_possibles
            cible = int(request.data['demandeur'])
            if cible != request.user.pk:
                demandeur = next((u for u in beneficiaires_possibles(request.user) if u.pk == cible), None)
                if demandeur is None:
                    raise Interdit("Collaborateur hors de votre périmètre.")
        try:
            absence = regles.normaliser(categorie, request.data.get('absence'), complet=False)
        except ErreurMetier as e:
            detail = e.detail.get('absence', {}) if isinstance(e.detail, dict) else {}
            return Response({'absence': None, 'erreurs': [str(v) for v in detail.values()],
                             'champs': {k: str(v) for k, v in detail.items()}, 'signalements': [], 'solde': None})
        resultat = regles.controler(demandeur, absence, timezone.localdate(), demande) if absence else \
            {'erreurs': [], 'signalements': [], 'solde': None}
        return Response({'absence': absence, **resultat, 'champs': {}})


class SoldesView(APIView):
    """Situation des compteurs actifs d'un salarié (le sien ; RH pour tout salarié)."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        if request.query_params.get('user') and int(request.query_params['user']) != user.pk:
            if not est_rh(request.user):
                raise Interdit("Consultation réservée aux RH.")
            user = get_object_or_404(get_user_model(), pk=request.query_params['user'])
        return Response([compteurs.situation(user, c) for c in CompteurAbsence.objects.filter(actif=True)])
