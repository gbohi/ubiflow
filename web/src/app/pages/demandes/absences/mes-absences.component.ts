// src/app/pages/demandes/absences/mes-absences.component.ts
//
// Mes absences : soldes de mes compteurs (solde, en attente, disponible),
// historique de leurs mouvements, absences constatées à régulariser, accès
// au calendrier de l'équipe et, si j'y suis autorisé, au constat d'absence.

import { Component, OnInit, inject } from '@angular/core';
import { AbsencesService, ARegulariser, Mouvement, Referentiel, Solde } from 'src/app/core/services/absences/absences.service';

export function nombreFr(v: string | number | null | undefined): string {
  if (v === null || v === undefined || v === '') return '';
  return String(Number(v)).replace('.', ',');
}

@Component({ selector: 'app-mes-absences', templateUrl: './mes-absences.component.html' })
export class MesAbsencesComponent implements OnInit {
  private readonly service = inject(AbsencesService);
  readonly nombre = nombreFr;
  soldes: Solde[] = [];
  mouvements: Mouvement[] = [];
  compteur = '';
  aRegulariser: ARegulariser[] = [];
  ref?: Referentiel;
  chargement = true;

  ngOnInit(): void {
    this.service.aRegulariser().subscribe(a => this.aRegulariser = a);
    this.service.referentiel().subscribe(r => {
      this.ref = r;
      if (!r.soldes_actifs) { this.chargement = false; return; }   // gestion des soldes désactivée
      this.service.soldes().subscribe({
        next: s => { this.soldes = s; this.chargement = false; this.choisir(s[0]?.compteur ?? ''); },
        error: () => this.chargement = false,
      });
    });
  }

  choisir(code: string): void {
    this.compteur = code;
    if (code) this.service.mouvements({ compteur: code }).subscribe(m => this.mouvements = m);
  }

  get lignesExport(): any[] { return this.mouvements.map(m => ({ ...m, jours: Number(m.jours) })); }
  readonly colonnesExport = [
    { libelle: 'Date', champ: 'date', format: 'date' }, { libelle: 'Mouvement', champ: 'nature_libelle' },
    { libelle: 'Jours', champ: 'jours' }, { libelle: 'Motif', champ: 'motif' }, { libelle: 'Demande', champ: 'demande_reference' },
  ] as any[];
}
