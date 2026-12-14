// lib/features/absences/mes_absences_screen.dart
//
// Mes absences : soldes des compteurs (disponible, solde, en validation),
// mouvements du compteur choisi, absences constatées à régulariser et accès
// au calendrier de l'équipe.

import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../../core/api/api_client.dart';
import '../../core/services/absences_service.dart';
import '../../core/widgets/common_widgets.dart';
import '../demandes/absence_saisie.dart';
import '../demandes/demande_detail_screen.dart';
import '../demandes/nouvelle_demande_screen.dart';
import 'calendrier_absences_screen.dart';
import 'recap_absences_screen.dart';

String dateJour(dynamic iso) {
  final d = DateTime.tryParse('${iso ?? ''}');
  return d == null ? '—' : DateFormat('dd/MM/yyyy').format(d);
}

class MesAbsencesScreen extends StatefulWidget {
  const MesAbsencesScreen({super.key});
  @override
  State<MesAbsencesScreen> createState() => _MesAbsencesScreenState();
}

class _MesAbsencesScreenState extends State<MesAbsencesScreen> {
  List<Map<String, dynamic>>? _soldes;
  List<Map<String, dynamic>> _aRegulariser = [];
  List<Map<String, dynamic>> _mouvements = [];
  String _compteur = '';
  String? _erreur;
  /// Gestion des soldes activée (paramètres généraux)
  bool _soldesActifs = true;

  @override
  void initState() {
    super.initState();
    _charger();
  }

  Future<void> _charger() async {
    try {
      final ref = await absencesService.referentiel(frais: true);
      _soldesActifs = ref['soldes_actifs'] != false;
      final r = await Future.wait([
        _soldesActifs ? absencesService.soldes() : Future.value(<Map<String, dynamic>>[]),
        absencesService.aRegulariser(),
      ]);
      if (!mounted) return;
      setState(() {
        _soldes = r[0];
        _aRegulariser = r[1];
        _erreur = null;
      });
      if (r[0].isNotEmpty) _choisir(_compteur.isEmpty ? '${r[0].first['compteur']}' : _compteur);
    } catch (e) {
      if (mounted) setState(() => _erreur = messageErreurApi(e) ?? 'Chargement impossible.');
    }
  }

  Future<void> _choisir(String code) async {
    setState(() => _compteur = code);
    try {
      final m = await absencesService.mouvements(code);
      if (mounted && _compteur == code) setState(() => _mouvements = m);
    } catch (_) {}
  }

  @override
  Widget build(BuildContext context) {
    final soldes = _soldes;
    final theme = Theme.of(context);
    return Scaffold(
      body: Column(children: [
        EnTeteMarine(titre: 'Mes absences', sousTitre: 'Soldes, mouvements et calendrier', actions: [
          EnTeteBouton(
              icone: Icons.format_list_numbered_rounded,
              tooltip: "Jours d'absence",
              onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const RecapAbsencesScreen()))),
          EnTeteBouton(
              icone: Icons.calendar_month_outlined,
              tooltip: "Calendrier de l'équipe",
              onPressed: () => Navigator.push(context, MaterialPageRoute(builder: (_) => const CalendrierAbsencesScreen()))),
        ]),
        Expanded(
          child: _erreur != null
              ? ListView(children: [
                  EmptyState(icon: Icons.wifi_off_rounded, title: 'Chargement impossible', subtitle: _erreur),
                  Center(child: TextButton(onPressed: _charger, child: const Text('Réessayer'))),
                ])
              : soldes == null
                  ? const Center(child: CircularProgressIndicator())
                  : RefreshIndicator(
                      onRefresh: _charger,
                      child: ListView(padding: const EdgeInsets.fromLTRB(14, 14, 14, 24), children: [
                        for (final r in _aRegulariser) ...[
                          BandeauInfo(
                            icone: Icons.warning_amber_rounded,
                            ton: TonPastille.or,
                            texte: 'Absence constatée ${r['reference']} (${r['type_absence_libelle']}, '
                                'du ${dateJour(r['debut'])} au ${dateJour(r['fin'])}) : '
                                'régularisable jusqu\'au ${dateJour(r['limite'])}.',
                            action: TextButton(
                                onPressed: () => Navigator.push(context,
                                    MaterialPageRoute(builder: (_) => NouvelleDemandeScreen(regularisation: r))),
                                child: const Text('Régulariser')),
                          ),
                          const SizedBox(height: 8),
                        ],
                        if (!_soldesActifs)
                          const BandeauInfo(
                              icone: Icons.info_outline_rounded,
                              ton: TonPastille.gris,
                              texte: "Les soldes d'absences ne sont pas gérés dans l'application pour le moment.")
                        else if (soldes.isEmpty)
                          const EmptyState(icon: Icons.event_available_outlined, title: 'Aucun compteur')
                        else
                          for (final s in soldes) ...[
                            CarteListe(lignes: [
                              ListTile(
                                selected: s['compteur'] == _compteur,
                                onTap: () => _choisir('${s['compteur']}'),
                                title: Text('${s['libelle']}', style: const TextStyle(fontWeight: FontWeight.w700)),
                                subtitle: Text('Solde ${nombreAbsence(s['solde'])} · en validation ${nombreAbsence(s['en_attente'])}\n'
                                    'Période du ${dateJour(s['periode_debut'])} au ${dateJour(s['periode_fin'])}'),
                                isThreeLine: true,
                                trailing: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
                                  Text(nombreAbsence(s['disponible']),
                                      style: theme.textTheme.titleLarge?.copyWith(fontWeight: FontWeight.w800)),
                                  const Text('disponible(s)', style: TextStyle(fontSize: 11)),
                                ]),
                              ),
                            ]),
                            const SizedBox(height: 8),
                          ],
                        if (_mouvements.isNotEmpty) ...[
                          const LibelleSection('Mouvements'),
                          CarteListe(lignes: [
                            for (final m in _mouvements)
                              ListTile(
                                dense: true,
                                title: Text('${m['nature_libelle']} · ${dateJour(m['date'])}'),
                                subtitle: Text([m['motif'], m['demande_reference']]
                                    .where((x) => x != null && '$x'.isNotEmpty)
                                    .join(' · ')),
                                trailing: Text(
                                    '${(num.tryParse('${m['jours']}') ?? 0) > 0 ? '+' : ''}${nombreAbsence(m['jours'])}',
                                    style: TextStyle(
                                        fontWeight: FontWeight.w700,
                                        color: (num.tryParse('${m['jours']}') ?? 0) < 0 ? Colors.red : Colors.green)),
                                onTap: m['demande'] == null
                                    ? null
                                    : () => Navigator.push(context,
                                        MaterialPageRoute(builder: (_) => DemandeDetailScreen(id: m['demande'] as int))),
                              ),
                          ]),
                        ],
                      ]),
                    ),
        ),
      ]),
    );
  }
}
