// src/app/pages/demandes/mission-form/mission-form.component.ts
//
// Saisie d'une mission (locale ou hors pays) avec l'estimation des frais
// recalculée en direct ; en lecture seule : informations et récapitulatif figé.
// L'objet `mission` est modifié en place (envoyé tel quel à l'API).

import { Component, DestroyRef, Input, OnChanges, OnInit, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Subject, debounceTime, switchMap, catchError, of } from 'rxjs';
import {
  BaremesService, Calcul, MoyenTransport, RubriqueFrais, Ville,
} from 'src/app/core/services/baremes/baremes.service';

/** ISO (avec fuseau) → valeur d'un champ datetime-local */
export function versSaisie(v: string | null | undefined): string {
  if (!v) return '';
  const d = new Date(v);
  if (Number.isNaN(d.getTime())) return v;
  const z = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${z(d.getMonth() + 1)}-${z(d.getDate())}T${z(d.getHours())}:${z(d.getMinutes())}`;
}

@Component({
  selector: 'app-mission-form',
  templateUrl: './mission-form.component.html',
})
export class MissionFormComponent implements OnInit, OnChanges {
  private readonly service = inject(BaremesService);
  private readonly destroyRef = inject(DestroyRef);

  @Input({ required: true }) mission!: Record<string, any>;
  @Input({ required: true }) typeDemande!: number;
  @Input() typeMission: 'locale' | 'hors_pays' = 'locale';
  @Input() demandeId: number | null = null;
  @Input() lectureSeule = false;
  /** Demande de groupe : chaque frais peut être « commun » (porté par un seul collaborateur) */
  @Input() groupe = false;
  /** Calcul figé (lecture seule) */
  @Input() calculFige: Calcul | null = null;
  /** Erreurs de l'API : { mission: { champ: message }, calcul: [...] } */
  @Input() erreurs: any = null;

  villes: Ville[] = [];
  calcul: Calcul | null = null;
  calculEnCours = false;
  /** Moyens et rubriques actifs pour ce type de mission (paramétrables) */
  moyens: MoyenTransport[] = [];
  rubriques: RubriqueFrais[] = [];
  private readonly recalcul$ = new Subject<void>();
  private preparee: any = null;

  ngOnInit(): void {
    this.service.villes().subscribe(v => this.villes = v);
    if (!this.lectureSeule) {
      const f = { actifs: 1, type_mission: this.typeMission };
      this.service.moyensTransport(f).subscribe(m => {
        this.moyens = m;
        // Nouvelle demande : rubriques du moyen proposé par défaut
        if (!(this.mission['frais'] as any[]).length) this.rattacherMoyen(null, this.mission['moyen_transport']);
      });
      this.service.rubriquesFrais(f).subscribe(r => {
        this.rubriques = r;
        if (!(this.mission['frais'] as any[]).length) this.rattacherMoyen(null, this.mission['moyen_transport']);
      });
    }
    this.recalcul$.pipe(
      debounceTime(400),
      switchMap(() => { this.calculEnCours = true;
        return this.service.calculer(this.typeDemande, this.mission, this.demandeId).pipe(catchError(() => of(null))); }),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe(c => { this.calcul = c; this.calculEnCours = false; });
  }

  ngOnChanges(): void {
    if (!this.mission || this.mission === this.preparee) return;
    this.preparee = this.mission;
    this.mission['trajet'] ??= 'aller_retour';
    this.mission['frais'] ??= [];
    // Aucun moyen imposé : le demandeur choisit parmi les moyens paramétrés pour ce type de mission
    this.mission['moyen_transport'] ??= null;
    this.mission['depart_le'] = versSaisie(this.mission['depart_le']);
    this.mission['retour_le'] = versSaisie(this.mission['retour_le']);
    if (!this.lectureSeule) setTimeout(() => this.changer());
  }

  // Les listes sont mémoïsées : ng-select reçoit la MÊME référence de tableau tant
  // que le filtre ne change pas. Sans cela, un nouveau tableau à chaque détection de
  // changement reconstruit les options et le clic de sélection ne « tombe » jamais.
  private _cacheDepart?: { cle: string; v: Ville[] };
  private _cacheDestination?: { cle: string; v: Ville[] };

  get villesDepart(): Ville[] {
    const pays = this.paysLocal;
    const cle = `${this.villes.length}|${pays}`;
    if (this._cacheDepart?.cle !== cle) {
      this._cacheDepart = { cle, v: pays ? this.villes.filter(v => v.pays_code === pays) : this.villes };
    }
    return this._cacheDepart.v;
  }

  /** Pays de la ville de départ (pays des missions locales) */
  get paysLocal(): string | null {
    const depart = this.villes.find(v => v.id === this.mission['ville_depart']);
    return depart?.pays_code ?? (this.villes.some(v => v.pays_code === 'CI') ? 'CI' : null);
  }

  get villesDestination(): Ville[] {
    const pays = this.paysLocal;
    const cle = `${this.villes.length}|${pays}|${this.typeMission}`;
    if (this._cacheDestination?.cle !== cle) {
      const v = !pays ? this.villes
        : this.villes.filter(x => this.typeMission === 'locale' ? x.pays_code === pays : x.pays_code !== pays);
      this._cacheDestination = { cle, v };
    }
    return this._cacheDestination.v;
  }

  // ── Moyens de transport et rubriques ──
  get moyen(): MoyenTransport | undefined { return this.moyens.find(m => m.code === this.mission['moyen_transport']); }
  get modeTransport(): string | undefined { return this.moyen?.mode_calcul; }
  rubrique(code: string): RubriqueFrais | undefined { return this.rubriques.find(r => r.code === code); }

  /** Rubriques proposées sur une ligne : actives pour le type de mission (+ celle de la ligne si désactivée depuis) */
  rubriquesLigne(f: any): { code: string; libelle: string }[] {
    const liste: { code: string; libelle: string }[] = this.rubriques.map(r => ({ code: r.code!, libelle: r.libelle }));
    return liste.some(r => r.code === f.rubrique) || !f.rubrique ? liste : [{ code: f.rubrique, libelle: f.libelle || f.rubrique }, ...liste];
  }

  /** Origine d'une ligne ajoutée automatiquement : « m:code » (moyen) ou « r:code » (rubrique) */
  libelleOrigine(origine: string): string {
    const [type, code] = [origine?.slice(0, 2), origine?.slice(2)];
    if (type === 'm:') return this.moyens.find(m => m.code === code)?.libelle ?? code;
    return this.rubrique(code)?.libelle ?? code;
  }

  /** Ajoute les rubriques rattachées (un seul niveau) absentes, marquées « ajoutée automatiquement » */
  private ajouterRattachees(ids: number[], origine: string): void {
    const frais = this.mission['frais'] as any[];
    for (const id of ids) {
      const r = this.rubriques.find(x => x.id === id);
      if (!r || frais.some(f => f.rubrique === r.code)) continue;
      // Ajoutées avec un véhicule (péage…) : communes au groupe par défaut
      frais.push({ rubrique: r.code, montant: null, devise: 'XOF', description: '', auto: true, origine, commun: origine.startsWith('m:') });
    }
  }

  /** Retire les lignes ajoutées automatiquement par une origine (non modifiées par le demandeur) */
  private retirerAuto(origine: string): void {
    const frais = this.mission['frais'] as any[];
    for (let i = frais.length - 1; i >= 0; i--) {
      const f = frais[i];
      if (f.auto && f.origine === origine && (f.montant === null || f.montant === '' || f.montant === undefined) && !f.description) {
        frais.splice(i, 1);
      }
    }
  }

  rattacherMoyen(avant: string | null, apres: string): void {
    if (!this.moyens.length || !this.rubriques.length) return;
    if (avant) this.retirerAuto(`m:${avant}`);
    const m = this.moyens.find(x => x.code === apres);
    if (m) this.ajouterRattachees(m.rattachees, `m:${m.code}`);
  }

  changerMoyen(code: string): void {
    const avant = this.mission['moyen_transport'];
    this.mission['moyen_transport'] = code;
    this.rattacherMoyen(avant, code);
    this.changer();
  }

  changerRubrique(f: any, code: string): void {
    const avant = f.rubrique;
    f.rubrique = code;
    f.auto = false;   // choisie par le demandeur
    f.origine = '';
    if (avant && !(this.mission['frais'] as any[]).some(x => x !== f && x.rubrique === avant && !x.auto)) this.retirerAuto(`r:${avant}`);
    const r = this.rubrique(code);
    if (r) this.ajouterRattachees(r.rattachees, `r:${r.code}`);
    this.changer();
  }

  get distanceReferentiel(): number | null | undefined { return this.calcul?.mission?.distance_referentiel_km; }

  libelleVille(v: Ville): string { return this.typeMission === 'hors_pays' ? `${v.libelle} (${v.pays_libelle})` : v.libelle; }

  /** Ville de destination sans tarif de transport : montant saisi avec justification */
  transportManuel(): boolean {
    if (this.modeTransport === 'saisi') return true;
    if (this.modeTransport !== 'tarif_ville') return false;
    const m = this.mission['montant_transport_manuel'];
    return (m !== null && m !== undefined && m !== '')
      || !!this.calcul?.erreurs.some(e => e.startsWith('Aucun tarif de transport'));
  }

  rechercheVille = (terme: string, v: Ville) =>
    `${v.libelle} ${v.pays_libelle}`.toLowerCase().includes(terme.toLowerCase());

  changer(): void { if (!this.lectureSeule) this.recalcul$.next(); }

  ajouterFrais(): void {
    const frais = this.mission['frais'] as any[];
    const libre = this.rubriques.find(r => !frais.some(f => f.rubrique === r.code)) ?? this.rubriques[0];
    if (!libre) return;
    const ligne = { rubrique: '', montant: null, devise: 'XOF', description: '', auto: false, origine: '' };
    frais.push(ligne);
    this.changerRubrique(ligne, libre.code!);
  }

  retirerFrais(i: number): void {
    const frais = this.mission['frais'] as any[];
    const [f] = frais.splice(i, 1);
    if (f && !f.auto && !frais.some(x => x.rubrique === f.rubrique && !x.auto)) this.retirerAuto(`r:${f.rubrique}`);
    this.changer();
  }

  /** Montant d'une rubrique au barème (forfait ou par jour) pour l'affichage */
  forfait(f: any): string {
    const r = this.rubrique(f.rubrique);
    if (!r?.tarif) return 'Aucun forfait au barème';
    const t = `${Number(r.tarif.montant).toLocaleString('fr-FR')} ${r.tarif.devise}`;
    return r.mode_montant === 'par_jour' ? `${t} × jours` : `Forfait ${t}`;
  }
  modeLigne(f: any): string { return this.rubrique(f.rubrique)?.mode_montant ?? f.mode ?? 'saisi'; }
  /** Forfait que le demandeur peut ajuster (justification obligatoire si le montant diffère du barème) */
  ajustable(f: any): boolean { return !!this.rubrique(f.rubrique)?.ajustable; }
  ajuste(f: any): boolean {
    const t = this.rubrique(f.rubrique)?.tarif;
    return f.montant !== null && f.montant !== undefined && f.montant !== '' && (!t || Number(f.montant) !== Number(t.montant));
  }

  erreur(cle: string): string | null {
    const e = this.erreurs?.mission?.[cle] ?? this.calcul?.champs?.[cle];
    return e ? (Array.isArray(e) ? e.join(' ') : String(e)) : null;
  }

  get erreursCalcul(): string[] {
    const e = this.erreurs?.calcul;
    return Array.isArray(e) ? e : [];
  }

  // ── Lecture seule ──
  libelleMoyen(): string { return this.mission['moyen_transport_libelle'] || this.mission['moyen_transport'] || '—'; }
  dateHeure(v: string): string { return v ? new Date(v).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' }) : '—'; }
}
