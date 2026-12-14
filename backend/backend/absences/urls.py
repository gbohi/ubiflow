from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register(r'categories-absence', views.CategorieAbsenceViewSet, basename='categorie-absence')
router.register(r'types-absence', views.TypeAbsenceViewSet, basename='type-absence')
router.register(r'compteurs-absence', views.CompteurAbsenceViewSet, basename='compteur-absence')
urlpatterns = [path('absences/parametres/', views.ParametresAbsenceView.as_view()),
               path('absences/referentiel/', views.ReferentielAbsenceView.as_view()),
               path('absences/calculer/', views.CalculerAbsenceView.as_view()),
               path('absences/soldes/', views.SoldesView.as_view()),
               path('absences/soldes-salaries/', views.SoldesSalariesView.as_view()),
               path('absences/mouvements/', views.MouvementsView.as_view()),
               path('absences/ajustements/', views.AjustementView.as_view()),
               path('absences/reprise/', views.RepriseView.as_view()),
               path('absences/constats/', views.ConstatsView.as_view()),
               path('absences/a-regulariser/', views.ARegulariserView.as_view()),
               path('absences/calendrier/', views.CalendrierView.as_view()),
               path('absences/export-paie/', views.ExportPaieView.as_view()),
               path('absences/statistiques/', views.StatistiquesView.as_view()),
               path('absences/recapitulatif/', views.RecapitulatifView.as_view()),
               path('absences/recapitulatif/<int:pk>/', views.RecapitulatifSalarieView.as_view())] + router.urls
