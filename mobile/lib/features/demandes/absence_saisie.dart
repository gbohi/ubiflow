// lib/features/demandes/absence_saisie.dart
//
// Saisie d'une absence : type de la catégorie, dates, demi-journées si le
// paramétrage et le type l'autorisent, motif. Le serveur calcule la durée et
// contrôle les règles du type pendant la saisie ; aucune règle n'est codée ici.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:intl/intl.dart';
import '../../core/services/absences_service.dart';
import '../../shared/theme/app_theme.dart';

String nombreAbsence(dynamic v) {
  final n = num.tryParse('${v ?? ''}');
  if (n == null) return '';
  return (n == n.roundToDouble() ? n.toInt().toString() : n.toString()).replaceAll('.', ',');
}

/// Lignes (libellé, valeur) du récapitulatif d'une absence (fiche de la demande)
List<(String, String)> resumeAbsence(Map a, Map? calcul) {
  String date(dynamic iso) {
    final d = DateTime.tryParse('${iso ?? ''}');
    return d == null ? '—' : DateFormat('dd/MM/yyyy').format(d);
  }
  final solde = calcul?['solde'] as Map?;
  return [
    ("Type d'absence", '${a['type_absence_libelle'] ?? '—'}'),
    ('Période', 'du ${date(a['debut'])}${a['debut_moment'] == 'apres_midi' ? ' après-midi' : ''} '
        'au ${date(a['fin'])}${a['fin_moment'] == 'midi' ? ' midi' : ''} inclus'),
    ('Durée', '${nombreAbsence(a['duree'])} ${'${a['unite_libelle'] ?? ''}'.toLowerCase()}(s)'),
    if ('${a['compteur_libelle'] ?? ''}'.isNotEmpty) ('Compteur', '${a['compteur_libelle']}'),
    if (a['remuneration_libelle'] != null) ('Rémunération', '${a['remuneration_libelle']}'),
    if ('${a['motif'] ?? ''}'.isNotEmpty) ('Motif', '${a['motif']}'),
    if (a['constat'] == true)
      ('Constat', a['regularisable_jusqu_au'] != null
          ? 'Absence constatée, régularisable jusqu\'au ${date(a['regularisable_jusqu_au'])}'
          : 'Absence constatée'),
    if (a['justificatif'] is Map)
      ('Justificatif', (a['justificatif'] as Map)['fourni'] == true
          ? '${(a['justificatif'] as Map)['type_piece_libelle'] ?? 'Justificatif'} fourni'
          : '${'${(a['justificatif'] as Map)['type_piece_libelle'] ?? ''}'.isEmpty ? 'Justificatif' : (a['justificatif'] as Map)['type_piece_libelle']}'
              ' à joindre (Documents) au plus tard le ${date((a['justificatif'] as Map)['echeance'])}'),
    if (solde != null) ('Solde à la soumission', '${nombreAbsence(solde['disponible'])} disponible(s)'),
    for (final s in List.from(calcul?['signalements'] as List? ?? [])) ('À noter', '$s'),
  ];
}

class AbsenceSaisie extends StatefulWidget {
  final Map<String, dynamic> absence;
  final int categorie;
  final int? demandeId;
  final Map erreurs;
  /// Type choisi (pièce justificative attendue, objet de la demande)
  final ValueChanged<Map<String, dynamic>?> onType;
  const AbsenceSaisie({super.key, required this.absence, required this.categorie, required this.onType,
      this.demandeId, this.erreurs = const {}});

  @override
  State<AbsenceSaisie> createState() => _AbsenceSaisieState();
}

class _AbsenceSaisieState extends State<AbsenceSaisie> {
  List<Map<String, dynamic>> _types = [];
  Map<String, dynamic>? _ref;
  bool _demiJourneesParam = false;
  Map<String, dynamic>? _resultat;
  bool _calcul = false;
  Timer? _minuterie;
  int _requete = 0;

  Map<String, dynamic> get a => widget.absence;
  Map<String, dynamic>? get _type => _types.where((t) => t['code'] == a['type_absence']).firstOrNull;
  bool get _fixe => _type?['mode_duree'] == 'fixe' && _type?['duree'] != null;
  bool get _demi => _demiJourneesParam && _type?['demi_journee'] == true;

  @override
  void initState() {
    super.initState();
    absencesService.referentiel().then((r) { if (mounted) setState(() => _ref = r); }).catchError((_) {});
    absencesService.parametres().then((p) {
      if (mounted) setState(() => _demiJourneesParam = p['demi_journees'] == true);
    }).catchError((_) {});
    absencesService.types(widget.categorie).then((t) {
      if (!mounted) return;
      setState(() {
        _types = t;
        if (!t.any((x) => x['code'] == a['type_absence'])) a['type_absence'] = t.length == 1 ? t.first['code'] : '';
      });
      widget.onType(_type);
      _changer();
    }).catchError((_) {});
  }

  @override
  void dispose() {
    _minuterie?.cancel();
    super.dispose();
  }

  void _changer() {
    setState(() {});
    _minuterie?.cancel();
    _minuterie = Timer(const Duration(milliseconds: 400), () async {
      final n = ++_requete;
      setState(() => _calcul = true);
      try {
        final r = await absencesService.calculer(widget.categorie, a, demande: widget.demandeId);
        if (mounted && n == _requete) setState(() => _resultat = r);
      } catch (_) {
        if (mounted && n == _requete) setState(() => _resultat = null);
      } finally {
        if (mounted && n == _requete) setState(() => _calcul = false);
      }
    });
  }

  Future<void> _choisirDate(String cle) async {
    final actuelle = DateTime.tryParse('${a[cle] ?? ''}') ?? DateTime.tryParse('${a['debut'] ?? ''}') ?? DateTime.now();
    final jour = await showDatePicker(
      context: context,
      initialDate: actuelle,
      firstDate: DateTime.now().subtract(const Duration(days: 365)),
      lastDate: DateTime.now().add(const Duration(days: 730)),
    );
    if (jour == null || !mounted) return;
    a[cle] = DateFormat('yyyy-MM-dd').format(jour);
    _changer();
  }

  String? _erreur(String cle) {
    final e = widget.erreurs[cle] ?? (_resultat?['champs'] as Map?)?[cle];
    if (e == null) return null;
    return e is List ? e.join(' ') : '$e';
  }

  String _date(dynamic iso) {
    final d = DateTime.tryParse('${iso ?? ''}');
    return d == null ? 'Choisir' : DateFormat('dd/MM/yyyy').format(d);
  }

  Widget _champDate(String cle, String libelle) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: InkWell(
          onTap: () => _choisirDate(cle),
          child: InputDecorator(
            decoration: InputDecoration(labelText: libelle, border: const OutlineInputBorder(),
                errorText: _erreur(cle), suffixIcon: const Icon(Icons.calendar_today_rounded, size: 18)),
            child: Text(_date(a[cle])),
          ),
        ),
      );

  Widget _moment(String cle, String libelle, String defaut, List choix) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: DropdownButtonFormField<String>(
          value: '${a[cle] ?? defaut}',
          isExpanded: true,
          decoration: InputDecoration(labelText: libelle, border: const OutlineInputBorder()),
          items: [for (final m in choix) DropdownMenuItem(value: '${m['code']}', child: Text('${m['libelle']}'))],
          onChanged: (v) {
            a[cle] = v;
            _changer();
          },
        ),
      );

  @override
  Widget build(BuildContext context) {
    final t = _type;
    final r = _resultat;
    final abs = r?['absence'] as Map?;
    final solde = r?['solde'] as Map?;
    final petit = Theme.of(context).textTheme.bodySmall;
    final unite = '${t?['unite_libelle'] ?? ''}'.toLowerCase();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: DropdownButtonFormField<String>(
          value: _types.any((x) => x['code'] == a['type_absence']) ? '${a['type_absence']}' : null,
          isExpanded: true,
          decoration: InputDecoration(labelText: "Type d'absence *", border: const OutlineInputBorder(),
              errorText: _erreur('type_absence')),
          items: [for (final x in _types) DropdownMenuItem(value: '${x['code']}', child: Text('${x['libelle']}', overflow: TextOverflow.ellipsis))],
          onChanged: (v) {
            a['type_absence'] = v;
            if (!_demi) { a.remove('debut_moment'); a.remove('fin_moment'); }
            widget.onType(_type);
            _changer();
          },
        ),
      ),
      if (t != null)
        Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: Text([
            if (_fixe) 'Durée accordée : ${nombreAbsence(t['duree'])} $unite(s)'
            else if (t['mode_duree'] == 'plafond') 'Au maximum ${nombreAbsence(t['duree'])} $unite(s)'
            else 'Décompte en ${unite}s',
            '${t['remuneration_libelle']}',
            if ('${t['compteur_libelle'] ?? ''}'.isNotEmpty) 'décompté de « ${t['compteur_libelle']} »',
            if (t['justificatif'] != 'aucun')
              'justificatif ${'${t['justificatif_libelle']}'.toLowerCase()}${'${t['type_piece_libelle'] ?? ''}'.isNotEmpty ? ' : ${t['type_piece_libelle']}' : ''}'
                  '${t['moment_justificatif'] == 'retour' ? ' (au retour)' : ''}',
          ].join(' · '), style: petit),
        ),
      _champDate('debut', 'Début *'),
      if (_demi) _moment('debut_moment', 'À partir de', 'matin', List.from(_ref?['moments_debut'] as List? ?? [])),
      if (!_fixe) ...[
        _champDate('fin', 'Fin *'),
        if (_demi) _moment('fin_moment', "Jusqu'à", 'soir', List.from(_ref?['moments_fin'] as List? ?? [])),
      ],
      Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: TextFormField(
          initialValue: '${a['motif'] ?? ''}',
          maxLines: 2,
          maxLength: 2000,
          decoration: const InputDecoration(labelText: 'Motif / précisions (facultatif)', border: OutlineInputBorder()),
          onChanged: (v) => a['motif'] = v,
        ),
      ),
      if (t?['confidentiel'] == true)
        Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: Text('Absence confidentielle : le type précis, le motif et les pièces ne sont visibles que de vous et des RH.',
              style: petit),
        ),
      if (abs?['duree'] != null || (r?['erreurs'] as List? ?? []).isNotEmpty || (r?['signalements'] as List? ?? []).isNotEmpty)
        Card(
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              if (abs?['duree'] != null)
                Row(children: [
                  Expanded(
                    child: Text(
                        '${nombreAbsence(abs!['duree'])} ${'${abs['unite_libelle'] ?? ''}'.toLowerCase()}(s) '
                        'du ${_date(abs['debut'])}${abs['debut_moment'] == 'apres_midi' ? ' après-midi' : ''} '
                        'au ${_date(abs['fin'])}${abs['fin_moment'] == 'midi' ? ' midi' : ''} inclus',
                        style: const TextStyle(fontWeight: FontWeight.w600)),
                  ),
                  if (_calcul) const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2)),
                ]),
              if (solde != null)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text('${solde['libelle']} : solde ${nombreAbsence(solde['solde'])}, '
                      'disponible ${nombreAbsence(solde['disponible'])}', style: petit),
                ),
              for (final e in List.from(r?['erreurs'] as List? ?? []))
                Padding(padding: const EdgeInsets.only(top: 4),
                    child: Text('$e', style: const TextStyle(color: AppColors.error, fontSize: 12))),
              for (final s in List.from(r?['signalements'] as List? ?? []))
                Padding(padding: const EdgeInsets.only(top: 4), child: Text('$s', style: petit)),
            ]),
          ),
        ),
    ]);
  }
}
