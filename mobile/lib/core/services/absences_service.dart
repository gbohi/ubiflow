// lib/core/services/absences_service.dart
//
// Absences : types d'une catégorie, paramètres (demi-journées), listes de
// choix et calcul pendant la saisie (durée, règles du type, solde), soldes.

import '../api/api_client.dart';

List<Map<String, dynamic>> _liste(dynamic data) =>
    List<Map<String, dynamic>>.from((data is Map ? data['results'] : data) as List? ?? const []);

class AbsencesService {
  Map<String, dynamic>? _referentiel;

  /// [frais] : relu du serveur (activation du module et des soldes, droits de l'utilisateur connecté)
  Future<Map<String, dynamic>> referentiel({bool frais = false}) async {
    if (frais || _referentiel == null) {
      _referentiel = Map<String, dynamic>.from((await apiClient.get('/absences/referentiel/')).data as Map);
    }
    return _referentiel!;
  }

  Future<Map<String, dynamic>> parametres() async =>
      Map<String, dynamic>.from((await apiClient.get('/absences/parametres/')).data as Map);

  Future<List<Map<String, dynamic>>> types(int categorie) async => _liste((await apiClient
          .get('/types-absence/', params: {'categorie': categorie, 'actifs': 1, 'mode_saisie': 'demande'}))
      .data);

  Future<Map<String, dynamic>> calculer(int categorie, Map<String, dynamic> absence, {int? demande}) async =>
      Map<String, dynamic>.from((await apiClient.post('/absences/calculer/',
              data: {'categorie': categorie, 'absence': absence, if (demande != null) 'demande': demande}))
          .data as Map);

  Future<List<Map<String, dynamic>>> soldes() async => _liste((await apiClient.get('/absences/soldes/')).data);

  /// Catégories actives (nombre de types ouverts à la demande : une catégorie de seuls constats n'est pas proposée)
  Future<List<Map<String, dynamic>>> categories() async =>
      _liste((await apiClient.get('/categories-absence/', params: {'actifs': 1})).data);

  Future<List<Map<String, dynamic>>> mouvements(String compteur) async =>
      _liste((await apiClient.get('/absences/mouvements/', params: {'compteur': compteur})).data);

  /// Absences constatées que je peux encore régulariser
  Future<List<Map<String, dynamic>>> aRegulariser() async => _liste((await apiClient.get('/absences/a-regulariser/')).data);

  /// Jours d'absence par salarié (RH : tous ; N+1 : son équipe ; salarié : lui-même)
  Future<Map<String, dynamic>> recapitulatif(Map<String, dynamic> filtres) async => Map<String, dynamic>.from(
      (await apiClient.get('/absences/recapitulatif/', params: filtres)).data as Map);

  Future<Map<String, dynamic>> recapitulatifSalarie(int id, Map<String, dynamic> filtres) async =>
      Map<String, dynamic>.from((await apiClient.get('/absences/recapitulatif/$id/', params: filtres)).data as Map);

  /// Calendrier des absences visibles (son équipe selon le paramétrage, tous pour les RH)
  Future<Map<String, dynamic>> calendrier(String du, String au) async => Map<String, dynamic>.from(
      (await apiClient.get('/absences/calendrier/', params: {'du': du, 'au': au})).data as Map);
}

final absencesService = AbsencesService();
