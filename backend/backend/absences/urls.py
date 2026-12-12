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
               path('absences/soldes/', views.SoldesView.as_view())] + router.urls
