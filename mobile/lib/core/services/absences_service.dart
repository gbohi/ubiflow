// lib/core/services/absences_service.dart
//
// Absences : types d'une catégorie, paramètres (demi-journées), listes de
// choix et calcul pendant la saisie (durée, règles du type, solde), soldes.

import '../api/api_client.dart';

List<Map<String, dynamic>> _liste(dynamic data) =>
    List<Map<String, dynamic>>.from((data is Map ? data['results'] : data) as List? ?? const []);

class AbsencesService {
  Map<String, dynamic>? _referentiel;

  Future<Map<String, dynamic>> referentiel() async =>
      _referentiel ??= Map<String, dynamic>.from((await apiClient.get('/absences/referentiel/')).data as Map);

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
}

final absencesService = AbsencesService();
