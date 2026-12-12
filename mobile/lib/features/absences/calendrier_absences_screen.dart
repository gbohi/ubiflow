// lib/features/absences/calendrier_absences_screen.dart
//
// Calendrier des absences du mois en liste : pour chaque collaborateur
// visible (son équipe selon le paramétrage, tout le monde pour les RH), ses
// absences du mois. Les absences en validation sont signalées.

import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../../core/api/api_client.dart';
import '../../core/services/absences_service.dart';
import '../../core/widgets/common_widgets.dart';
import '../demandes/absence_saisie.dart';
import '../demandes/demande_detail_screen.dart';
import 'mes_absences_screen.dart';

Color _couleur(String? hex) {
  final v = int.tryParse((hex ?? '').replaceFirst('#', ''), radix: 16);
  return v == null ? const Color(0xFF1565C0) : Color(0xFF000000 | v);
}

class CalendrierAbsencesScreen extends StatefulWidget {
  const CalendrierAbsencesScreen({super.key});
  @override
  State<CalendrierAbsencesScreen> createState() => _CalendrierAbsencesScreenState();
}

class _CalendrierAbsencesScreenState extends State<CalendrierAbsencesScreen> {
  DateTime _mois = DateTime(DateTime.now().year, DateTime.now().month);
  Map<String, dynamic>? _donnees;
  String? _erreur;
  bool _avecAbsenceSeulement = true;

  @override
  void initState() {
    super.initState();
    _charger();
  }

  Future<void> _charger() async {
    final f = DateFormat('yyyy-MM-dd');
    setState(() => _donnees = null);
    try {
      final d = await absencesService.calendrier(f.format(_mois), f.format(DateTime(_mois.year, _mois.month + 1, 0)));
      if (mounted) setState(() { _donnees = d; _erreur = null; });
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
    final d = _donnees;
    final personnes = List<Map>.from(d?['personnes'] as List? ?? []);
    final absences = List<Map>.from(d?['absences'] as List? ?? []);
    final lignes = [
      for (final p in personnes)
        (p, absences.where((a) => a['user'] == p['id']).toList()),
    ].where((x) => !_avecAbsenceSeulement || x.$2.isNotEmpty || x.$1['moi'] == true).toList();
    return Scaffold(
      body: Column(children: [
        EnTeteMarine(
            titre: 'Calendrier des absences',
            sousTitre: d == null ? null : (d['rh'] == true ? 'Tous les salariés (RH)' : '${d['visibilite']}')),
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
            value: _avecAbsenceSeulement,
            onChanged: (v) => setState(() => _avecAbsenceSeulement = v),
            title: const Text('Seulement les collaborateurs absents')),
        Expanded(
          child: _erreur != null
              ? ListView(children: [
                  EmptyState(icon: Icons.wifi_off_rounded, title: 'Chargement impossible', subtitle: _erreur),
                  Center(child: TextButton(onPressed: _charger, child: const Text('Réessayer'))),
                ])
              : d == null
                  ? const Center(child: CircularProgressIndicator())
                  : RefreshIndicator(
                      onRefresh: _charger,
                      child: lignes.isEmpty
                          ? ListView(children: const [EmptyState(icon: Icons.event_available_outlined, title: 'Aucune absence ce mois-ci')])
                          : ListView.separated(
                              padding: const EdgeInsets.fromLTRB(14, 4, 14, 24),
                              itemCount: lignes.length,
                              separatorBuilder: (_, __) => const SizedBox(height: 8),
                              itemBuilder: (_, i) {
                                final (p, abs) = lignes[i];
                                return CarteListe(lignes: [
                                  ListTile(
                                    dense: true,
                                    title: Text('${p['nom']}${p['moi'] == true ? ' (moi)' : ''}',
                                        style: const TextStyle(fontWeight: FontWeight.w700)),
                                    subtitle: Text('${p['departement'] ?? ''}'),
                                  ),
                                  if (abs.isEmpty)
                                    const ListTile(dense: true, title: Text('Aucune absence', style: TextStyle(color: Colors.grey))),
                                  for (final a in abs)
                                    ListTile(
                                      dense: true,
                                      leading: Icon(Icons.circle, size: 14, color: _couleur(a['couleur'] as String?)),
                                      title: Text('${a['libelle']}'),
                                      subtitle: Text('Du ${dateJour(a['debut'])}${a['debut_moment'] == 'apres_midi' ? ' après-midi' : ''}'
                                          ' au ${dateJour(a['fin'])}${a['fin_moment'] == 'midi' ? ' midi' : ''}'
                                          '${a['duree'] != null ? ' · ${nombreAbsence(a['duree'])} ${'${a['unite_libelle'] ?? ''}'.toLowerCase()}(s)' : ''}'),
                                      trailing: a['statut'] == 'en_validation'
                                          ? const PastilleStatut(label: 'En validation', ton: TonPastille.or)
                                          : null,
                                      onTap: a['id'] == null
                                          ? null
                                          : () => Navigator.push(context,
                                              MaterialPageRoute(builder: (_) => DemandeDetailScreen(id: a['id'] as int))),
                                    ),
                                ]);
                              },
                            ),
                    ),
        ),
      ]),
    );
  }
}
