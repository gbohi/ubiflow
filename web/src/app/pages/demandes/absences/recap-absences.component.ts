// src/app/pages/demandes/absences/recap-absences.component.ts
//
// Absences par salarié : total des jours d'absence sur la période, avec
// filtres ; un clic sur un salarié ouvre la liste de ses absences.
// RH : tous les salariés ; N+1 : son équipe (en cascade) ; salarié : lui-même.
// Jours comptés sur la période, en jours ouvrables (absence à cheval découpée).

import { Component, OnInit, ViewChild, inject } from '@angular/core';
import { ModalDirective } from 'ngx-bootstrap/modal';
import {
  AbsencesService, CategorieAbsence, FiltresRecap, LigneRecap, RecapSalarie, Recapitulatif, Referentiel, TypeAbsence,
} from 'src/app/core/services/absences/absences.service';
import { OrganisationService } from 'src/app/core/services/organisation/organisation.service';
import { nombreFr } from './mes-absences.component';

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

@Component({ selector: 'app-recap-absences', templateUrl: './recap-absences.component.html' })
export class RecapAbsencesComponent implements OnInit {
  private readonly service = inject(AbsencesService);
  private readonly organisation = inject(OrganisationService);
  @ViewChild('detailModal') detailModal?: ModalDirective;

  readonly nombre = nombreFr;
  filtres: FiltresRecap = {
    du: iso(new Date(new Date().getFullYear(), new Date().getMonth(), 1)),
    au: iso(new Date(new Date().getFullYear(), new Date().getMonth() + 1, 0)),
    departement: null, categorie: null, type_absence: '', remuneration: '', search: '', en_validation: false, tous: false,
  };
  ref?: Referentiel;
  categories: CategorieAbsence[] = [];
  types: TypeAbsence[] = [];
  departements: any[] = [];
  recap?: Recapitulatif;
  detail?: RecapSalarie;
  chargement = false;
  erreur = '';
  tri: { champ: keyof LigneRecap; sens: 1 | -1 } = { champ: 'jours', sens: -1 };

  ngOnInit(): void {
    this.service.referentiel().subscribe(r => this.ref = r);
    this.service.categories(true).subscribe(c => this.categories = c);
    this.service.types({ actifs: true }).subscribe(t => this.types = t);
    this.charger();
  }

  get typesFiltres(): TypeAbsence[] {
    return this.filtres.categorie ? this.types.filter(t => t.categorie === this.filtres.categorie) : this.types;
  }
  changerCategorie(): void {
    if (this.filtres.type_absence && !this.typesFiltres.some(t => t.code === this.filtres.type_absence)) this.filtres.type_absence = '';
    this.charger();
  }

  charger(): void {
    this.chargement = true; this.erreur = '';
    this.service.recapitulatif(this.filtres).subscribe({
      next: r => {
        this.recap = r; this.chargement = false;
        if (r.portee !== 'soi' && !this.departements.length) this.organisation.departementsTous().subscribe(d => this.departements = d);
        // Salarié : sa propre liste directement
        if (r.portee === 'soi') this.service.recapitulatifSalarie(r.lignes[0]?.id ?? 0, this.filtres).subscribe({
          next: d => this.detail = d, error: () => this.detail = undefined });
      },
      error: e => { this.chargement = false; this.erreur = typeof e === 'string' ? e : 'Chargement impossible.'; },
    });
  }

  reinitialiser(): void {
    Object.assign(this.filtres, { departement: null, categorie: null, type_absence: '', remuneration: '', search: '',
                                  en_validation: false, tous: false });
    this.charger();
  }

  ouvrir(l: LigneRecap): void {
    this.detail = undefined;
    this.detailModal?.show();
    this.service.recapitulatifSalarie(l.id, this.filtres).subscribe(d => this.detail = d);
  }

  trier(champ: keyof LigneRecap): void {
    this.tri = { champ, sens: this.tri.champ === champ ? (this.tri.sens === 1 ? -1 : 1) : (champ === 'nom' || champ === 'departement' ? 1 : -1) };
  }
  get lignes(): LigneRecap[] {
    const { champ, sens } = this.tri;
    const num = ['jours', 'en_validation', 'non_remuneres', 'nombre'].includes(champ);
    return [...(this.recap?.lignes ?? [])].sort((a, b) => {
      const x = a[champ], y = b[champ];
      return sens * (num ? Number(x ?? 0) - Number(y ?? 0) : String(x ?? '').localeCompare(String(y ?? ''), 'fr'));
    });
  }

  get titre(): string {
    return this.recap?.portee === 'rh' ? 'Absences par salarié' : this.recap?.portee === 'equipe' ? 'Absences de mon équipe' : 'Mes jours d\'absence';
  }

  // ── Exports ──
  get lignesExport(): any[] {
    return this.lignes.map(l => ({ ...l, jours: Number(l.jours), en_validation: Number(l.en_validation),
                                   non_remuneres: l.non_remuneres === null ? null : Number(l.non_remuneres) }));
  }
  get colonnesExport(): any[] {
    return [{ libelle: 'Matricule', champ: 'matricule' }, { libelle: 'Salarié', champ: 'nom' }, { libelle: 'Département', champ: 'departement' },
            { libelle: 'Absences', champ: 'nombre' }, { libelle: 'Jours ouvrables', champ: 'jours' },
            { libelle: 'Dont en validation', champ: 'en_validation' },
            ...(this.recap?.paie ? [{ libelle: 'Dont non rémunérés', champ: 'non_remuneres' }] : [])];
  }
  get lignesDetailExport(): any[] {
    return (this.detail?.absences ?? []).map(a => ({ ...a, jours_periode: Number(a.jours_periode), duree: Number(a.duree),
                                                     non_remuneres: a.non_remuneres === null ? null : Number(a.non_remuneres) }));
  }
  get colonnesDetailExport(): any[] {
    return [{ libelle: 'Référence', champ: 'reference' }, { libelle: 'Absence', champ: 'libelle' },
            { libelle: 'Début', champ: 'debut', format: 'date' }, { libelle: 'Fin', champ: 'fin', format: 'date' },
            { libelle: 'Durée', champ: 'duree' }, { libelle: 'Unité', champ: 'unite_libelle' },
            { libelle: 'Jours sur la période', champ: 'jours_periode' }, { libelle: 'Statut', champ: 'statut_libelle' },
            ...(this.detail?.paie ? [{ libelle: 'Rémunération', champ: 'remuneration' }, { libelle: 'Jours non rémunérés', champ: 'non_remuneres' }] : [])];
  }
}
