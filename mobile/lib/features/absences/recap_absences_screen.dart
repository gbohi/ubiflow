// lib/features/absences/recap_absences_screen.dart
//
// Jours d'absence du mois : par salarié (RH : tous ; N+1 : son équipe), un
// toucher ouvre la liste de ses absences ; le salarié voit directement la
// sienne. Jours comptés sur la période, en jours ouvrables.

import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../../core/api/api_client.dart';
import '../../core/services/absences_service.dart';
import '../../core/widgets/common_widgets.dart';
import '../demandes/absence_saisie.dart';
import '../demandes/demande_detail_screen.dart';
import 'mes_absences_screen.dart';

Map<String, dynamic> _filtres(DateTime mois, bool enValidation) {
  final f = DateFormat('yyyy-MM-dd');
  return {'du': f.format(mois), 'au': f.format(DateTime(mois.year, mois.month + 1, 0)), if (enValidation) 'en_validation': 1};
}

class RecapAbsencesScreen extends StatefulWidget {
  const RecapAbsencesScreen({super.key});
  @override
  State<RecapAbsencesScreen> createState() => _RecapAbsencesScreenState();
}

class _RecapAbsencesScreenState extends State<RecapAbsencesScreen> {
  DateTime _mois = DateTime(DateTime.now().year, DateTime.now().month);
  bool _enValidation = false;
  Map<String, dynamic>? _recap;
  Map<String, dynamic>? _detail;
  String? _erreur;

  @override
  void initState() {
    super.initState();
    _charger();
  }

  Future<void> _charger() async {
    setState(() { _recap = null; _detail = null; });
    try {
      final f = _filtres(_mois, _enValidation);
      final r = await absencesService.recapitulatif(f);
      Map<String, dynamic>? d;
      final lignes = List<Map>.from(r['lignes'] as List? ?? []);
      if (r['portee'] == 'soi' && lignes.isNotEmpty) d = await absencesService.recapitulatifSalarie(lignes.first['id'] as int, f);
      if (mounted) setState(() { _recap = r; _detail = d; _erreur = null; });
    } catch (e) {
      if (mounted) setState(() => _erreur = messageErreurApi(e) ?? 'Chargement impossible.');
    }
  }

  void _decaler(int n) {
    _mois = DateTime(_mois.year, _mois.month + n);
    _charger();
  }

  @override
  Widget build(BuildContext context) {
    final r = _recap;
    final soi = r?['portee'] == 'soi';
    final lignes = List<Map>.from(r?['lignes'] as List? ?? []);
    return Scaffold(
      body: Column(children: [
        EnTeteMarine(
            titre: r?['portee'] == 'rh' ? 'Absences par salarié' : r?['portee'] == 'equipe' ? 'Absences de mon équipe' : "Mes jours d'absence",
            sousTitre: 'En jours ouvrables'),
        Padding(
          padding: const EdgeInsets.fromLTRB(8, 8, 8, 0),
          child: Row(children: [
            IconButton(onPressed: () => _decaler(-1), icon: const Icon(Icons.chevron_left_rounded), tooltip: 'Mois précédent'),
            Expanded(
                child: Text(toBeginningOfSentenceCase(DateFormat('MMMM yyyy', 'fr_FR').format(_mois)) ?? '',
                    textAlign: TextAlign.center, style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16))),
            IconButton(onPressed: () => _decaler(1), icon: const Icon(Icons.chevron_right_rounded), tooltip: 'Mois suivant'),
          ]),
        ),
        SwitchListTile.adaptive(
            dense: true,
            value: _enValidation,
            onChanged: (v) { _enValidation = v; _charger(); },
            title: const Text('Inclure les absences en validation')),
        Expanded(
          child: _erreur != null
              ? ListView(children: [
                  EmptyState(icon: Icons.wifi_off_rounded, title: 'Chargement impossible', subtitle: _erreur),
                  Center(child: TextButton(onPressed: _charger, child: const Text('Réessayer'))),
                ])
              : r == null
                  ? const Center(child: CircularProgressIndicator())
                  : RefreshIndicator(
                      onRefresh: _charger,
                      child: soi
                          ? ListeAbsencesRecap(detail: _detail)
                          : ListView(padding: const EdgeInsets.fromLTRB(14, 4, 14, 24), children: [
                              Padding(
                                padding: const EdgeInsets.only(bottom: 8),
                                child: Text('${r['total']['salaries']} salarié(s) absent(s) · ${r['total']['nombre']} absence(s) · '
                                    '${nombreAbsence(r['total']['jours'])} jour(s)'),
                              ),
                              if (lignes.isEmpty)
                                const EmptyState(icon: Icons.event_available_outlined, title: 'Aucune absence sur la période')
                              else
                                CarteListe(lignes: [
                                  for (final l in lignes)
                                    ListTile(
                                      title: Text('${l['nom']}${l['moi'] == true ? ' (moi)' : ''}',
                                          style: const TextStyle(fontWeight: FontWeight.w700)),
                                      subtitle: Text('${'${l['departement'] ?? ''}'.isEmpty ? '' : '${l['departement']} · '}${l['nombre']} absence(s)'
                                          '${(num.tryParse('${l['en_validation']}') ?? 0) > 0 ? ' · dont ${nombreAbsence(l['en_validation'])} en validation' : ''}'),
                                      trailing: Text(nombreAbsence(l['jours']),
                                          style: const TextStyle(fontWeight: FontWeight.w800, fontSize: 16)),
                                      onTap: () => Navigator.push(context, MaterialPageRoute(
                                          builder: (_) => _DetailSalarieScreen(id: l['id'] as int, nom: '${l['nom']}',
                                              filtres: _filtres(_mois, _enValidation)))),
                                    ),
                                ]),
                            ]),
                    ),
        ),
      ]),
    );
  }
}

class _DetailSalarieScreen extends StatelessWidget {
  final int id;
  final String nom;
  final Map<String, dynamic> filtres;
  const _DetailSalarieScreen({required this.id, required this.nom, required this.filtres});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Column(children: [
        EnTeteMarine(titre: nom, sousTitre: 'Du ${dateJour(filtres['du'])} au ${dateJour(filtres['au'])}'),
        Expanded(
          child: FutureBuilder<Map<String, dynamic>>(
            future: absencesService.recapitulatifSalarie(id, filtres),
            builder: (_, snap) => snap.hasError
                ? EmptyState(icon: Icons.wifi_off_rounded, title: 'Chargement impossible', subtitle: messageErreurApi(snap.error!))
                : snap.hasData
                    ? ListeAbsencesRecap(detail: snap.data)
                    : const Center(child: CircularProgressIndicator()),
          ),
        ),
      ]),
    );
  }
}

/// Absences d'un salarié sur la période (jours comptés sur la période)
class ListeAbsencesRecap extends StatelessWidget {
  final Map<String, dynamic>? detail;
  const ListeAbsencesRecap({super.key, required this.detail});

  @override
  Widget build(BuildContext context) {
    final d = detail;
    final absences = List<Map>.from(d?['absences'] as List? ?? []);
    return ListView(padding: const EdgeInsets.fromLTRB(14, 4, 14, 24), children: [
      if (d != null)
        Padding(
          padding: const EdgeInsets.only(bottom: 8),
          child: Text('${absences.length} absence(s) · ${nombreAbsence(d['total'])} jour(s) ouvrable(s)',
              style: const TextStyle(fontWeight: FontWeight.w600)),
        ),
      if (absences.isEmpty)
        const EmptyState(icon: Icons.event_available_outlined, title: 'Aucune absence sur la période')
      else
        CarteListe(lignes: [
          for (final a in absences)
            ListTile(
              title: Text('${a['libelle']}${a['constat'] == true ? ' (constatée)' : ''}'),
              subtitle: Text('${a['reference']} · du ${dateJour(a['debut'])} au ${dateJour(a['fin'])}\n'
                  '${a['statut_libelle']}${'${a['remuneration'] ?? ''}'.isNotEmpty ? ' · ${a['remuneration']}' : ''}'),
              isThreeLine: true,
              trailing: Text(nombreAbsence(a['jours_periode']), style: const TextStyle(fontWeight: FontWeight.w800)),
              onTap: () => Navigator.push(context, MaterialPageRoute(builder: (_) => DemandeDetailScreen(id: a['id'] as int))),
            ),
        ]),
    ]);
  }
}
