// lib/features/demandes/demande_form_screen.dart
//
// Saisie d'une demande : création (brouillon) ou modification (brouillon,
// retour pour correction). Objet, montant, champs propres au type, demande
// de rattachement (frais complémentaires, annulation) et mission avec calcul
// en direct. « Enregistrer » garde un brouillon ; « Soumettre » l'envoie au
// circuit de validation. À la création, les pièces jointes choisies sont
// envoyées juste après l'enregistrement du brouillon, avant la soumission ;
// ensuite, elles se gèrent depuis la fiche.

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:intl/intl.dart';
import '../../core/api/api_client.dart';
import '../../core/services/demandes_service.dart';
import '../../core/widgets/common_widgets.dart';
import '../../shared/theme/app_theme.dart';
import 'demande_detail_screen.dart';
import 'fichiers.dart';
import 'absence_saisie.dart';
import 'mission_saisie.dart';

/// Erreurs champ par champ renvoyées par l'API (400), ou null.
Map<String, dynamic>? erreursChamps(Object e) {
  final data = e is DioException ? e.response?.data : null;
  return data is Map ? Map<String, dynamic>.from(data) : null;
}

class DemandeFormScreen extends StatefulWidget {
  final Map<String, dynamic> type;
  /// Demande à modifier (null : création)
  final Map<String, dynamic>? demande;
  /// Erreurs à afficher d'emblée (soumission refusée juste après la création)
  final Map<String, dynamic> erreurs;
  /// Absence constatée que la demande régularise (dates reprises, constat annulé à l'approbation)
  final Map<String, dynamic>? regularisation;
  const DemandeFormScreen({super.key, required this.type, this.demande, this.erreurs = const {}, this.regularisation});

  @override
  State<DemandeFormScreen> createState() => _DemandeFormScreenState();
}

class _DemandeFormScreenState extends State<DemandeFormScreen> {
  final _objet = TextEditingController();
  final _montant = TextEditingController();
  late final Map<String, dynamic> _donnees;
  late final Map<String, dynamic> _mission;
  late final Map<String, dynamic> _absence;
  Map<String, dynamic>? _typeAbsence;
  List<Map<String, dynamic>> _parents = [];
  int? _parent;
  List<Map<String, dynamic>> _collaborateurs = [];
  Map<String, dynamic> _erreurs = {};
  bool _enCours = false;
  /// Pièces choisies à la création (type de pièce facultatif), envoyées après l'enregistrement
  final List<({FichierChoisi fichier, int? type})> _pieces = [];
  List<Map<String, dynamic>> _typesPieces = [];

  Map<String, dynamic> get t => widget.type;
  bool get _estMission => t['famille'] == 'mission';
  bool get _estAbsence => t['famille'] == 'absence';
  bool get _avecParent => (t['parametres'] as Map?)?['parent'] != null;
  bool get _avecMontant => t['avec_montant'] == true && !_estMission && !_estAbsence;
  String get _typeMission => (t['parametres'] as Map?)?['type_mission'] as String? ?? 'locale';
  List<Map> get _exigencesSoumission {
    final exigees = List<Map>.from(t['exigences'] as List? ?? []).where((e) => e['moment'] == 'soumission').toList();
    // Justificatif à joindre à la demande, selon les règles du type d'absence choisi
    final ta = _typeAbsence;
    if (ta != null && ta['justificatif'] != 'aucun' && ta['moment_justificatif'] == 'avant' && ta['type_piece'] != null &&
        !exigees.any((e) => e['type_piece'] == ta['type_piece'])) {
      exigees.add({'type_piece': ta['type_piece'], 'type_piece_libelle': ta['type_piece_libelle'],
                   'obligatoire': ta['justificatif'] == 'obligatoire', 'moment': 'soumission'});
    }
    return exigees;
  }
  List<Map> get _piecesManquantes => _exigencesSoumission
      .where((e) => e['obligatoire'] == true && !_pieces.any((p) => p.type == e['type_piece']))
      .toList();
  List<Map> get _champs => List<Map>.from(t['champs'] as List? ?? []).where((c) => c['actif'] != false).toList();

  @override
  void initState() {
    super.initState();
    final d = widget.demande;
    _erreurs = Map<String, dynamic>.from(widget.erreurs);
    _objet.text = d?['objet'] as String? ?? '';
    _montant.text = d?['montant_demande'] == null ? '' : '${num.tryParse('${d!['montant_demande']}') ?? ''}';
    _donnees = Map<String, dynamic>.from(d?['donnees'] as Map? ?? {})..remove('mission')..remove('absence');
    _absence = Map<String, dynamic>.from(d?['absence'] as Map? ?? {});
    final reg = widget.regularisation;
    if (reg != null && d == null && widget.type['famille'] == 'absence') {
      _absence.addAll({'regularise': reg['id'], 'debut': reg['debut'], 'fin': reg['fin']});
    }
    _mission = Map<String, dynamic>.from(d?['mission'] as Map? ?? {});
    _mission['frais'] = [for (final f in List.from(_mission['frais'] as List? ?? [])) Map<String, dynamic>.from(f as Map)];
    _parent = d?['demande_parent'] as int?;
    if (_avecParent && d == null) {
      demandesService.parentsPossibles(t['id'] as int).then((p) {
        if (!mounted) return;
        setState(() {
          _parents = p;
          if (p.length == 1) _parent = p.first['id'] as int;
          _objetDepuisParent();
        });
      }).catchError((_) {});
    }
    if (d == null) {
      demandesService.typesPieces().then((types) {
        if (mounted) setState(() => _typesPieces = types.where((x) => x['actif'] != false).toList());
      }).catchError((_) {});
    }
    if (_champs.any((c) => c['nature'] == 'collaborateur')) {
      demandesService.annuaire().then((c) {
        if (mounted) setState(() => _collaborateurs = c);
      }).catchError((_) {});
    }
  }

  @override
  void dispose() {
    _objet.dispose();
    _montant.dispose();
    super.dispose();
  }

  /// Exemple du champ Objet, selon le type
  String get _exempleObjet => const {
        'MLO': "Ex. : Audit de l'agence de Bouaké",
        'MHP': 'Ex. : Séminaire régional à Dakar',
        'FRC': 'Ex. : Déjeuner avec la direction de la société X',
        'PAI': 'Ex. : Facture de maintenance des climatiseurs',
        'RMB': 'Ex. : Taxi aéroport au retour de mission',
        'FCM': 'Ex. : Prolongation de la mission de 2 jours',
        'ANN': 'Ex. : Mission reportée par le client',
      }[t['code']] ??
      'Résumez la demande en quelques mots';

  String _objetAuto = '';

  /// Annulation, frais complémentaires : objet proposé d'après la demande choisie (modifiable)
  void _objetDepuisParent() {
    final p = _parents.where((x) => x['id'] == _parent).firstOrNull;
    final prefixe = t['code'] == 'ANN' ? 'Annulation' : t['code'] == 'FCM' ? 'Frais complémentaires' : '';
    if (p == null || prefixe.isEmpty || (_objet.text.isNotEmpty && _objet.text != _objetAuto)) return;
    _objetAuto = '$prefixe — ${p['objet']}';
    _objet.text = _objetAuto;
  }

  /// L'objet suit le type d'absence tant qu'il n'a pas été modifié (catégorie seule si le type est confidentiel)
  void _changerTypeAbsence(Map<String, dynamic>? ta) {
    setState(() {
      _typeAbsence = ta;
      if (_objet.text.isNotEmpty && _objet.text != _objetAuto) return;
      _objetAuto = ta == null ? '' : (ta['confidentiel'] == true ? '${t['libelle']}' : '${ta['libelle']}');
      _objet.text = _objetAuto;
    });
  }

  String? _erreur(String cle, [Map? source]) {
    final donnees = source == null ? _erreurs['donnees'] as Map? : null;
    final e = (source ?? _erreurs)[cle] ?? donnees?[cle];
    if (e == null) return null;
    return e is List ? e.join(' ') : '$e';
  }

  Map<String, dynamic> get _contenu => {
        'objet': _objet.text.trim(),
        if (_avecMontant) 'montant_demande': num.tryParse(_montant.text.replaceAll(' ', '').replaceAll(',', '.')),
        'donnees': _donnees,
        if (_estMission) 'mission': _mission,
        if (_estAbsence) 'absence': _absence,
      };

  Future<void> _choisirPiece(int? type) async {
    final f = await choisirPiece(context);
    if (f != null && mounted) setState(() => _pieces.add((fichier: f, type: type)));
  }

  /// Autre pièce : fichier puis type (facultatif)
  Future<void> _autrePiece() async {
    final f = await choisirPiece(context);
    if (f == null || !mounted) return;
    final type = await showModalBottomSheet<int>(
      context: context,
      isScrollControlled: true,
      builder: (c) => SafeArea(
        child: ConstrainedBox(
          constraints: BoxConstraints(maxHeight: MediaQuery.of(c).size.height * 0.7),
          child: ListView(shrinkWrap: true, children: [
            const ListTile(title: Text('Type de pièce', style: TextStyle(fontWeight: FontWeight.w700))),
            ListTile(leading: const Icon(Icons.remove_circle_outline), title: const Text('Sans type'),
                onTap: () => Navigator.pop(c, -1)),
            for (final x in _typesPieces)
              ListTile(leading: const Icon(Icons.description_outlined), title: Text('${x['libelle']}'),
                  onTap: () => Navigator.pop(c, x['id'] as int)),
          ]),
        ),
      ),
    );
    if (type == null || !mounted) return;
    setState(() => _pieces.add((fichier: f, type: type == -1 ? null : type)));
  }

  String _libelleType(int? id) =>
      '${_typesPieces.where((x) => x['id'] == id).firstOrNull?['libelle'] ?? 'Sans type'}';

  /// Envoie les pièces choisies ; renvoie le message d'erreur de la première qui échoue
  Future<String?> _joindre(int id) async {
    for (final p in _pieces) {
      try {
        await demandesService.ajouterDocument(id, p.fichier.chemin, p.fichier.nom, typePiece: p.type);
      } catch (e) {
        return '${p.fichier.nom} : ${messageErreurApi(e) ?? 'envoi impossible'}';
      }
    }
    return null;
  }

  Future<void> _enregistrer({required bool soumettre}) async {
    if (_enCours) return;
    if (soumettre && widget.demande == null && _piecesManquantes.isNotEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text('Pièce obligatoire à joindre avant de soumettre : '
              '${_piecesManquantes.map((e) => e['type_piece_libelle']).join(', ')}.'),
          backgroundColor: AppColors.warning));
      return;
    }
    if (soumettre) {
      final ok = await showDialog<bool>(
        context: context,
        builder: (c) => AlertDialog(
          title: const Text('Soumettre la demande ?'),
          content: const Text('Elle part en validation et ne sera plus modifiable, sauf retour pour correction.'),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annuler')),
            FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Soumettre')),
          ],
        ),
      );
      if (ok != true || !mounted) return;
    }
    setState(() {
      _enCours = true;
      _erreurs = {};
    });
    final messenger = ScaffoldMessenger.of(context);
    final navigator = Navigator.of(context);
    Map<String, dynamic> d;
    try {
      d = widget.demande == null
          ? await demandesService.creer({
              'type_demande': t['id'],
              ..._contenu,
              if (_avecParent) 'demande_parent': _parent,
            })
          : await demandesService.modifier(widget.demande!['id'] as int, _contenu);
    } catch (e) {
      setState(() {
        _enCours = false;
        _erreurs = erreursChamps(e) ?? {};
      });
      messenger.showSnackBar(SnackBar(content: Text(messageErreurApi(e) ?? 'Vérifiez les informations saisies.'),
          backgroundColor: AppColors.error));
      return;
    }
    final id = d['id'] as int;
    if (widget.demande == null && _pieces.isNotEmpty) {
      final echec = await _joindre(id);
      if (echec != null) {
        // Le brouillon existe : on ouvre sa fiche pour rejoindre la pièce refusée
        messenger.showSnackBar(SnackBar(
            content: Text('Brouillon enregistré, pièce non jointe — $echec'), backgroundColor: AppColors.error));
        navigator.pushReplacement(MaterialPageRoute(builder: (_) => DemandeDetailScreen(id: id)));
        return;
      }
    }
    if (soumettre) {
      try {
        final s = await demandesService.soumettre(id);
        messenger.showSnackBar(SnackBar(content: Text('Demande ${s['reference']} soumise.'), backgroundColor: AppColors.success));
      } catch (e) {
        // Le brouillon est enregistré : on reste sur le formulaire pour corriger ce qui bloque
        final erreurs = erreursChamps(e) ?? {};
        setState(() {
          _enCours = false;
          _erreurs = erreurs;
        });
        messenger.showSnackBar(SnackBar(
            content: Text('Brouillon enregistré, soumission impossible : ${messageErreurApi(e) ?? 'vérifiez la saisie.'}'),
            backgroundColor: AppColors.error));
        if (widget.demande == null) {
          navigator.pushReplacement(MaterialPageRoute(
              builder: (_) => DemandeFormScreen(type: t, demande: d, erreurs: erreurs)));
        }
        return;
      }
    } else {
      messenger.showSnackBar(const SnackBar(content: Text('Brouillon enregistré.')));
    }
    // Retour à la fiche (remplace le formulaire)
    if (widget.demande != null) {
      navigator.pop(true);
    } else {
      navigator.pushReplacement(MaterialPageRoute(builder: (_) => DemandeDetailScreen(id: id)));
    }
  }

  @override
  Widget build(BuildContext context) {
    final modification = widget.demande != null;
    return Scaffold(
      body: Column(children: [
        EnTeteMarine(
          titre: modification ? 'Modifier la demande' : 'Nouvelle demande',
          sousTitre: '${t['libelle']}${modification && widget.demande!['reference'] != null ? ' · ${widget.demande!['reference']}' : ''}',
        ),
        Expanded(
          child: ListView(padding: const EdgeInsets.fromLTRB(14, 14, 14, 24), children: [
            if ((t['description'] as String? ?? '').isNotEmpty && !modification) ...[
              BandeauInfo(icone: Icons.info_outline_rounded, texte: '${t['description']}', ton: TonPastille.bleu),
              const SizedBox(height: 12),
            ],
            if (widget.demande?['statut'] == 'a_corriger') ...[
              const BandeauInfo(icone: Icons.undo_rounded, texte: 'Demande retournée pour correction : modifiez puis soumettez à nouveau.',
                  ton: TonPastille.or),
              const SizedBox(height: 12),
            ],
            _champ(TextField(
              controller: _objet,
              decoration: InputDecoration(labelText: 'Objet *', hintText: _exempleObjet, border: const OutlineInputBorder()),
            ), _erreur('objet')),
            if (_avecParent && !modification)
              _champ(DropdownButtonFormField<int>(
                value: _parent,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Demande concernée *', border: OutlineInputBorder()),
                items: [
                  for (final p in _parents)
                    DropdownMenuItem(
                      value: p['id'] as int,
                      child: Text('${p['reference']} · ${p['objet']}', overflow: TextOverflow.ellipsis),
                    ),
                ],
                onChanged: (v) => setState(() {
                  _parent = v;
                  _objetDepuisParent();
                }),
              ), _erreur('demande_parent') ?? (_parents.isEmpty ? 'Aucune demande ne peut être rattachée pour le moment.' : null)),
            if (_avecMontant)
              _champ(TextField(
                controller: _montant,
                keyboardType: const TextInputType.numberWithOptions(decimal: true),
                decoration: const InputDecoration(labelText: 'Montant demandé (XOF) *', border: OutlineInputBorder()),
              ), _erreur('montant_demande')),
            for (final c in _champs) _champDynamique(c),
            if (_estMission) ...[
              const LibelleSection('Mission'),
              MissionSaisie(
                mission: _mission,
                typeDemande: t['id'] as int,
                typeMission: _typeMission,
                demandeId: widget.demande?['id'] as int?,
                erreurs: Map.from(_erreurs['mission'] as Map? ?? {}),
              ),
            ],
            if (_estAbsence) ...[
              const LibelleSection('Absence'),
              if (_absence['regularise'] != null && widget.regularisation != null) ...[
                BandeauInfo(
                  icone: Icons.warning_amber_rounded,
                  ton: TonPastille.or,
                  texte: "Régularisation de l'absence constatée ${widget.regularisation!['reference']} "
                      "(${widget.regularisation!['type_absence_libelle']}). Une fois cette demande approuvée, le constat est annulé.",
                ),
                const SizedBox(height: 8),
              ],
              AbsenceSaisie(
                absence: _absence,
                categorie: t['id'] as int,
                demandeId: widget.demande?['id'] as int?,
                erreurs: _erreurs['absence'] is Map ? Map.from(_erreurs['absence'] as Map) : const {},
                onType: _changerTypeAbsence,
              ),
              if (_erreurs['absence'] is List)
                BandeauInfo(icone: Icons.error_outline_rounded, ton: TonPastille.rouge,
                    texte: (_erreurs['absence'] as List).join('\n')),
            ],
            if (!modification) ..._blocPieces(),
            if (_erreurs['circuit'] != null || _erreurs['pieces'] != null) ...[
              const SizedBox(height: 12),
              BandeauInfo(icone: Icons.error_outline_rounded, ton: TonPastille.rouge,
                  texte: _erreur('circuit') ?? _erreur('pieces') ?? ''),
            ],
            const SizedBox(height: 20),
            BoutonVert(
              label: modification && widget.demande!['statut'] == 'a_corriger' ? 'Soumettre à nouveau' : 'Soumettre',
              icone: Icons.send_rounded,
              chargement: _enCours,
              onPressed: () => _enregistrer(soumettre: true),
            ),
            const SizedBox(height: 8),
            OutlinedButton.icon(
              onPressed: _enCours ? null : () => _enregistrer(soumettre: false),
              icon: const Icon(Icons.save_outlined),
              label: Text(modification ? 'Enregistrer les modifications' : 'Enregistrer le brouillon'),
            ),
            if (modification) ...[
              const SizedBox(height: 6),
              Text('Les pièces justificatives se gèrent depuis la fiche de la demande (photo ou fichier).',
                  style: Theme.of(context).textTheme.bodySmall, textAlign: TextAlign.center),
            ],
          ]),
        ),
      ]),
    );
  }

  Widget _lignePiece(({FichierChoisi fichier, int? type}) p, {bool avecType = false}) => ListTile(
        dense: true,
        contentPadding: EdgeInsets.zero,
        leading: const Icon(Icons.insert_drive_file_outlined, size: 20),
        title: Text(p.fichier.nom, overflow: TextOverflow.ellipsis),
        subtitle: avecType ? Text(_libelleType(p.type)) : null,
        trailing: IconButton(
          tooltip: 'Retirer',
          icon: const Icon(Icons.close_rounded, color: AppColors.error),
          onPressed: () => setState(() => _pieces.remove(p)),
        ),
      );

  /// Pièces jointes à la création : pièces attendues à la soumission, puis autres pièces
  List<Widget> _blocPieces() {
    final attendues = _exigencesSoumission.map((e) => e['type_piece']).toSet();
    return [
      const LibelleSection('Pièces jointes'),
      for (final e in _exigencesSoumission)
        Card(
          margin: const EdgeInsets.only(bottom: 8),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(12, 6, 6, 6),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                Expanded(
                  child: Text('${e['type_piece_libelle']}${e['obligatoire'] == true ? ' *' : ' (facultative)'}',
                      style: const TextStyle(fontWeight: FontWeight.w600)),
                ),
                TextButton.icon(
                  onPressed: () => _choisirPiece(e['type_piece'] as int?),
                  icon: const Icon(Icons.attach_file_rounded, size: 18),
                  label: const Text('Joindre'),
                ),
              ]),
              for (final p in _pieces.where((p) => p.type == e['type_piece'])) _lignePiece(p),
            ]),
          ),
        ),
      for (final p in _pieces.where((p) => !attendues.contains(p.type))) _lignePiece(p, avecType: true),
      Align(
        alignment: Alignment.centerLeft,
        child: OutlinedButton.icon(
          onPressed: _autrePiece,
          icon: const Icon(Icons.add_rounded),
          label: Text(_exigencesSoumission.isEmpty ? 'Joindre une pièce' : 'Autre pièce'),
        ),
      ),
      Padding(
        padding: const EdgeInsets.only(top: 4),
        child: Text('Photo ou fichier, envoyés dès l\'enregistrement de la demande.',
            style: Theme.of(context).textTheme.bodySmall),
      ),
    ];
  }

  Widget _champ(Widget child, String? erreur) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          child,
          if (erreur != null)
            Padding(
              padding: const EdgeInsets.only(top: 4, left: 4),
              child: Text(erreur, style: TextStyle(color: Theme.of(context).colorScheme.error, fontSize: 12)),
            ),
        ]),
      );

  Widget _champDynamique(Map c) {
    final code = c['code'] as String;
    final libelle = '${c['libelle']}${c['obligatoire'] == true ? ' *' : ''}';
    final aide = (c['aide'] as String? ?? '').isEmpty ? null : c['aide'] as String;
    final erreur = _erreur(code);
    final deco = InputDecoration(labelText: libelle, helperText: aide, border: const OutlineInputBorder());
    switch (c['nature']) {
      case 'texte_long':
        return _champ(TextFormField(initialValue: '${_donnees[code] ?? ''}', minLines: 2, maxLines: 5, decoration: deco,
            onChanged: (v) => _donnees[code] = v), erreur);
      case 'entier':
      case 'montant':
        return _champ(TextFormField(
          initialValue: '${_donnees[code] ?? ''}',
          keyboardType: TextInputType.numberWithOptions(decimal: c['nature'] == 'montant'),
          decoration: deco,
          onChanged: (v) => _donnees[code] = c['nature'] == 'entier' ? int.tryParse(v) : num.tryParse(v.replaceAll(',', '.')),
        ), erreur);
      case 'booleen':
        return _champ(SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: Text(libelle),
          subtitle: aide == null ? null : Text(aide),
          value: _donnees[code] == true,
          onChanged: (v) => setState(() => _donnees[code] = v),
        ), erreur);
      case 'liste':
        final options = List<String>.from(c['options'] as List? ?? []);
        return _champ(DropdownButtonFormField<String>(
          value: options.contains(_donnees[code]) ? _donnees[code] as String : null,
          decoration: deco,
          items: [for (final o in options) DropdownMenuItem(value: o, child: Text(o))],
          onChanged: (v) => setState(() => _donnees[code] = v),
        ), erreur);
      case 'date':
      case 'datetime':
        final avecHeure = c['nature'] == 'datetime';
        final valeur = DateTime.tryParse('${_donnees[code] ?? ''}');
        return _champ(InkWell(
          onTap: () async {
            final jour = await showDatePicker(
              context: context,
              initialDate: valeur ?? DateTime.now(),
              firstDate: DateTime(2000),
              lastDate: DateTime.now().add(const Duration(days: 1095)),
            );
            if (jour == null || !mounted) return;
            var choisi = jour;
            if (avecHeure) {
              final h = await showTimePicker(context: context, initialTime: TimeOfDay.fromDateTime(valeur ?? DateTime.now()));
              if (h == null) return;
              choisi = DateTime(jour.year, jour.month, jour.day, h.hour, h.minute);
            }
            setState(() => _donnees[code] =
                avecHeure ? versIsoLocal(choisi) : DateFormat('yyyy-MM-dd').format(choisi));
          },
          child: InputDecorator(
            decoration: deco.copyWith(prefixIcon: const Icon(Icons.event_rounded)),
            isEmpty: valeur == null,
            child: Text(valeur == null ? '' : DateFormat(avecHeure ? 'dd/MM/yyyy HH:mm' : 'dd/MM/yyyy').format(valeur)),
          ),
        ), erreur);
      case 'collaborateur':
        final actuel = _collaborateurs.where((x) => x['id'] == _donnees[code]).firstOrNull;
        return _champ(DropdownButtonFormField<int>(
          value: actuel?['id'] as int?,
          isExpanded: true,
          decoration: deco,
          items: [for (final x in _collaborateurs) DropdownMenuItem(value: x['id'] as int, child: Text('${x['libelle']}'))],
          onChanged: (v) => setState(() => _donnees[code] = v),
        ), erreur);
      default:
        return _champ(TextFormField(initialValue: '${_donnees[code] ?? ''}', decoration: deco,
            onChanged: (v) => _donnees[code] = v), erreur);
    }
  }
}
