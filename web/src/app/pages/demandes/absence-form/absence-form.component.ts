// src/app/pages/demandes/absence-form/absence-form.component.ts
//
// Saisie d'une absence (famille « absence ») : type de la catégorie, dates,
// demi-journées si le paramétrage et le type l'autorisent, motif. Le serveur
// calcule la durée et contrôle les règles du type pendant la saisie
// (/absences/calculer/) : rien de ces règles n'est codé ici.

import { Component, DestroyRef, EventEmitter, Input, OnChanges, OnInit, Output, SimpleChanges, inject } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { Subject, catchError, debounceTime, of, switchMap } from 'rxjs';
import {
  AbsencesService, ParametresAbsence, Referentiel, ResultatAbsence, TypeAbsence,
} from 'src/app/core/services/absences/absences.service';

@Component({
  selector: 'app-absence-form',
  templateUrl: './absence-form.component.html',
})
export class AbsenceFormComponent implements OnInit, OnChanges {
  private readonly service = inject(AbsencesService);
  private readonly destroyRef = inject(DestroyRef);

  @Input({ required: true }) absence!: Record<string, any>;
  @Input({ required: true }) categorie!: number;
  @Input() demandeId: number | null = null;
  /** Demande pour un collaborateur : ses règles et son solde */
  @Input() demandeur: number | null = null;
  @Input() erreurs: any = null;
  /** « demande » (saisie par le salarié) ou « constat » (absence constatée par le N+1 ou les RH) */
  @Input() modeSaisie = 'demande';
  /** Type choisi (pour la pièce justificative attendue et l'objet de la demande) */
  @Output() typeChange = new EventEmitter<TypeAbsence | null>();

  types: TypeAbsence[] = [];
  ref?: Referentiel;
  parametres?: ParametresAbsence;
  resultat: ResultatAbsence | null = null;
  calcul = false;
  private readonly recalcul$ = new Subject<void>();

  ngOnInit(): void {
    this.service.referentiel().subscribe(r => this.ref = r);
    this.service.parametres().subscribe(p => this.parametres = p);
    this.recalcul$.pipe(
      debounceTime(300),
      switchMap(() => {
        this.calcul = true;
        return this.service.calculer(this.categorie, this.absence, this.demandeId, this.demandeur, this.modeSaisie).pipe(catchError(() => of(null)));
      }),
      takeUntilDestroyed(this.destroyRef),
    ).subscribe(r => { this.calcul = false; this.resultat = r; });
  }

  ngOnChanges(ch: SimpleChanges): void {
    if (ch['categorie']) {
      this.service.types({ categorie: this.categorie, actifs: true, mode_saisie: this.modeSaisie }).subscribe(t => {
        this.types = t;
        if (!t.find(x => x.code === this.absence['type_absence'])) this.absence['type_absence'] = t.length === 1 ? t[0].code : '';
        this.changerType();
      });
    }
    if (ch['demandeur'] && !ch['demandeur'].firstChange) this.recalculer();
  }

  get type(): TypeAbsence | null { return this.types.find(t => t.code === this.absence['type_absence']) ?? null; }
  get fixe(): boolean { return this.type?.mode_duree === 'fixe' && !!this.type?.duree; }
  get demiJournees(): boolean { return !!this.parametres?.demi_journees && !!this.type?.demi_journee; }

  changerType(): void {
    if (!this.demiJournees) { delete this.absence['debut_moment']; delete this.absence['fin_moment']; }
    this.typeChange.emit(this.type);
    this.recalculer();
  }

  recalculer(): void { if (this.categorie) this.recalcul$.next(); }

  erreurChamp(cle: string): string | null {
    const e = this.erreurs?.absence?.[cle] ?? this.resultat?.champs?.[cle];
    return e ? (Array.isArray(e) ? e.join(' ') : String(e)) : null;
  }
  get erreursGlobales(): string[] {
    const e = this.erreurs?.absence;
    return Array.isArray(e) ? e : [];
  }

  nombre(v: string | number | null | undefined): string {
    if (v === null || v === undefined || v === '') return '';
    return String(Number(v)).replace('.', ',');
  }
}
