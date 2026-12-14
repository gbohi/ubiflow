"""
API des absences :
  categories-absence/, types-absence/, compteurs-absence/ : paramétrage (RH, administrateurs)
  absences/parametres/      GET / PUT : calendrier, demi-journées, RH, constats
  absences/calculer/        POST { categorie, absence, demande? } : durée, contrôles, solde (aperçu)
  absences/soldes/          GET ?user= : situation des compteurs (soi-même ; RH pour les autres)
"""
from decimal import Decimal, InvalidOperation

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

from . import calendrier, compteurs, constats, equipe, rapports, recap, regles, reprise
from .acces import est_rh, peut_parametrer
from .models import CompteurAbsence, ParametresAbsence, TypeAbsence
from .serializers import (CategorieAbsenceSerializer, CompteurAbsenceSerializer, ParametresAbsenceSerializer,
                          TypeAbsenceSerializer)


class ModuleActif(permissions.BasePermission):
    """Écrans du module : indisponibles quand le module Absences est désactivé."""
    message = "Le module Absences est désactivé (Paramètres › Absences)."

    def has_permission(self, request, view):
        return ParametresAbsence.module_en_service()


class SoldesActifs(permissions.BasePermission):
    message = "La gestion des soldes d'absences est désactivée (Paramètres › Absences)."

    def has_permission(self, request, view):
        return ParametresAbsence.soldes_en_service()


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
        params = ParametresAbsence.charger()
        return Response({
            'unites': liste(UNITES), 'modes_duree': liste(T.MODES_DUREE), 'remunerations': liste(T.REMUNERATIONS),
            'publics': liste(T.PUBLICS), 'justificatifs': liste(T.JUSTIFICATIFS), 'moments': liste(T.MOMENTS),
            'saisies': liste(T.SAISIES), 'modes_compteur': liste(C.MODES), 'periodes': liste(C.PERIODES),
            'natures_mouvement': liste(MouvementCompteur.NATURES),
            'moments_debut': liste(calendrier.MOMENTS_DEBUT.items()),
            'moments_fin': liste(calendrier.MOMENTS_FIN.items()),
            'visibilites': liste(ParametresAbsence.VISIBILITES),
            'est_rh': est_rh(request.user), 'peut_parametrer': peut_parametrer(request.user),
            'peut_constater': bool(constats.constatables(request.user)),
            'module_actif': params.module_actif, 'soldes_actifs': params.module_actif and params.soldes_actifs,
        })


class CalculerAbsenceView(APIView):
    """Aperçu pendant la saisie : durée, règles du type, solde du compteur (rien n'est enregistré)."""
    permission_classes = [IsAuthenticated, ModuleActif]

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
                if demandeur is None and request.data.get('mode_saisie') == 'constat':
                    demandeur = next((u for u in constats.constatables(request.user) if u.pk == cible), None)
                if demandeur is None:
                    raise Interdit("Collaborateur hors de votre périmètre.")
        try:
            absence = regles.normaliser(categorie, request.data.get('absence'), complet=False,
                                        mode_saisie=request.data.get('mode_saisie') or None)
        except ErreurMetier as e:
            detail = e.detail.get('absence', {}) if isinstance(e.detail, dict) else {}
            return Response({'absence': None, 'erreurs': [str(v) for v in detail.values()],
                             'champs': {k: str(v) for k, v in detail.items()}, 'signalements': [], 'solde': None})
        resultat = regles.controler(demandeur, absence, timezone.localdate(), demande) if absence else \
            {'erreurs': [], 'signalements': [], 'solde': None}
        return Response({'absence': absence, **resultat, 'champs': {}})


class SoldesView(APIView):
    """Situation des compteurs actifs d'un salarié (le sien ; RH pour tout salarié)."""
    permission_classes = [IsAuthenticated, SoldesActifs]

    def get(self, request):
        user = request.user
        if request.query_params.get('user') and int(request.query_params['user']) != user.pk:
            if not est_rh(request.user):
                raise Interdit("Consultation réservée aux RH.")
            user = get_object_or_404(get_user_model(), pk=request.query_params['user'])
        return Response([compteurs.situation(user, c) for c in CompteurAbsence.objects.filter(actif=True)])


def _exiger_rh(request):
    if not est_rh(request.user):
        raise Interdit("Réservé aux gestionnaires RH.")


def _date_param(request, cle, defaut):
    from datetime import date
    v = request.query_params.get(cle)
    if not v:
        return defaut
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        raise ErreurMetier({cle: 'Date invalide (AAAA-MM-JJ).'})


def _periode(request):
    """Période ?du=&au= (par défaut : le mois en cours), un an au plus."""
    from datetime import date, timedelta
    today = timezone.localdate()
    fin_mois = date(today.year + (today.month == 12), today.month % 12 + 1, 1) - timedelta(days=1)
    du = _date_param(request, 'du', date(today.year, today.month, 1))
    au = _date_param(request, 'au', fin_mois)
    if au < du:
        raise ErreurMetier({'au': 'La fin précède le début.'})
    if (au - du).days > 366:
        raise ErreurMetier({'au': 'Période limitée à un an.'})
    return du, au


class MouvementsView(APIView):
    """Mouvements d'un compteur (les siens ; RH pour tout salarié)."""
    permission_classes = [IsAuthenticated, SoldesActifs]

    def get(self, request):
        from .models import MouvementCompteur
        from .serializers import MouvementSerializer
        user = request.user
        if request.query_params.get('user') and int(request.query_params['user']) != user.pk:
            _exiger_rh(request)
            user = get_object_or_404(get_user_model(), pk=request.query_params['user'])
        qs = MouvementCompteur.objects.filter(user=user).select_related('compteur', 'auteur', 'demande')
        if request.query_params.get('compteur'):
            qs = qs.filter(compteur__code=request.query_params['compteur'])
        if request.query_params.get('periode'):
            qs = qs.filter(periode=request.query_params['periode'])
        return Response(MouvementSerializer(qs[:500], many=True).data)


class AjustementView(APIView):
    permission_classes = [IsAuthenticated, SoldesActifs]

    def post(self, request):
        from audit.services import journaliser
        _exiger_rh(request)
        user = get_object_or_404(get_user_model(), pk=request.data.get('user'))
        compteur = get_object_or_404(CompteurAbsence, code=request.data.get('compteur'))
        try:
            jours = Decimal(str(request.data.get('jours', '')).replace(',', '.'))
        except InvalidOperation:
            raise ErreurMetier({'jours': 'Nombre de jours invalide.'})
        m = compteurs.ajuster(user, compteur, jours, request.data.get('motif'), request.user)
        journaliser(request.user, 'absences.ajustement', m, apres={'user': user.pk, 'compteur': compteur.code,
                                                                   'jours': str(jours), 'motif': m.motif},
                    request=request)
        return Response(compteurs.situation(user, compteur), status=201)


class SoldesSalariesView(APIView):
    """Soldes de tous les salariés actifs (RH)."""
    permission_classes = [IsAuthenticated, SoldesActifs]

    def get(self, request):
        from api import organisation as org
        _exiger_rh(request)
        q = (request.query_params.get('search') or '').strip().lower()
        liste = list(CompteurAbsence.objects.filter(actif=True).prefetch_related('majorations'))
        lignes = []
        for u in get_user_model().objects.filter(is_active=True, is_superuser=False).order_by('nom', 'prenom'):
            nom = f"{u.prenom} {u.nom}".strip()
            if q and q not in nom.lower() and q not in u.username.lower():
                continue
            dept = org.departement_de(u)
            lignes.append({'id': u.pk, 'matricule': u.username, 'nom': nom,
                           'departement': getattr(dept, 'libelle_service', ''),
                           'date_embauche': u.date_embauche.isoformat() if u.date_embauche else None,
                           'soldes': {c.code: compteurs.situation(u, c) for c in liste}})
        return Response({'compteurs': [{'code': c.code, 'libelle': c.libelle} for c in liste], 'salaries': lignes})


class RepriseView(APIView):
    """GET : modèle Excel ; POST {fichier, enregistrer} : contrôle puis reprise des soldes (RH)."""
    permission_classes = [IsAuthenticated, SoldesActifs]

    def get(self, request):
        from django.http import HttpResponse
        _exiger_rh(request)
        r = HttpResponse(reprise.modele(),
                         content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        r['Content-Disposition'] = 'attachment; filename="modele-reprise-soldes.xlsx"'
        return r

    def post(self, request):
        from audit.services import journaliser
        _exiger_rh(request)
        fichier = request.FILES.get('fichier')
        if not fichier:
            raise ErreurMetier({'fichier': 'Choisissez le fichier Excel.'})
        enregistrer = str(request.data.get('enregistrer', '')).lower() in ('1', 'true', 'oui')
        resultat = reprise.importer(fichier, request.user, enregistrer)
        if resultat['enregistre']:
            journaliser(request.user, 'absences.reprise', None, apres={'lignes': len(resultat['lignes'])},
                        request=request)
        return Response(resultat)


class ConstatsView(APIView):
    """GET : salariés dont on peut constater l'absence ; POST {salarie, absence} : constat."""
    permission_classes = [IsAuthenticated, ModuleActif]

    def get(self, request):
        return Response([{'id': u.pk, 'nom': f"{u.prenom} {u.nom}".strip(), 'matricule': u.username}
                         for u in constats.constatables(request.user)])

    def post(self, request):
        from audit.services import infos_requete
        d = constats.constater(request.user, request.data.get('salarie'), request.data.get('absence'),
                               infos_requete(request))
        return Response({'id': d.pk, 'reference': d.reference, 'statut': d.statut}, status=201)


class ARegulariserView(APIView):
    permission_classes = [IsAuthenticated, ModuleActif]

    def get(self, request):
        return Response(constats.a_regulariser(request.user))


class CalendrierView(APIView):
    permission_classes = [IsAuthenticated, ModuleActif]

    def get(self, request):
        du, au = _periode(request)
        return Response(equipe.calendrier(request.user, du, au, request.query_params.get('departement') or None))


class ExportPaieView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from django.http import HttpResponse
        from audit.services import journaliser
        _exiger_rh(request)
        du, au = _periode(request)
        contenu = rapports.export_paie(du, au, request.query_params.get('departement') or None,
                                       request.query_params.get('en_validation') in ('1', 'true'))
        journaliser(request.user, 'absences.export_paie', None, apres={'du': str(du), 'au': str(au)}, request=request)
        r = HttpResponse(contenu, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        r['Content-Disposition'] = f'attachment; filename="absences-paie-{du:%Y%m%d}-{au:%Y%m%d}.xlsx"'
        return r


class StatistiquesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        _exiger_rh(request)
        du, au = _periode(request)
        return Response(rapports.statistiques(du, au, request.query_params.get('departement') or None))


def _filtres_recap(request):
    p = request.query_params
    oui = lambda k: p.get(k) in ('1', 'true', 'oui')
    return {'departement': p.get('departement') or None, 'categorie': p.get('categorie') or None,
            'type_absence': p.get('type_absence') or None, 'remuneration': p.get('remuneration') or None,
            'search': p.get('search') or '', 'en_validation': oui('en_validation'), 'tous': oui('tous')}


class RecapitulatifView(APIView):
    """Total des jours d'absence par salarié (RH : tous ; N+1 : son équipe ; salarié : lui-même)."""
    permission_classes = [IsAuthenticated, ModuleActif]

    def get(self, request):
        du, au = _periode(request)
        return Response(recap.recapitulatif(request.user, du, au, _filtres_recap(request)))


class RecapitulatifSalarieView(APIView):
    """Absences d'un salarié du périmètre sur la période (mêmes filtres)."""
    permission_classes = [IsAuthenticated, ModuleActif]

    def get(self, request, pk):
        du, au = _periode(request)
        return Response(recap.detail(request.user, pk, du, au, _filtres_recap(request)))
