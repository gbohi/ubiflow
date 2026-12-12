// src/app/pages/demandes/absences/suivi-rh.component.ts
//
// Suivi RH des absences :
//  - Soldes : compteurs de chaque salarié, mouvements, ajustement motivé ;
//  - Reprise : import Excel des soldes existants (contrôle puis enregistrement) ;
//  - Export paie : absences de la période au format Excel ;
//  - Statistiques : taux d'absentéisme et répartitions.

import { Component, OnInit, ViewChild, inject } from '@angular/core';
import { ModalDirective } from 'ngx-bootstrap/modal';
import { ToastrService } from 'ngx-toastr';
import {
  AbsencesService, Mouvement, ResultatReprise, SoldesSalaries, Statistiques,
} from 'src/app/core/services/absences/absences.service';
import { enregistrerFichier } from 'src/app/core/services/demandes/demandes.service';
import { OrganisationService } from 'src/app/core/services/organisation/organisation.service';
import { nombreFr } from './mes-absences.component';

type Salarie = SoldesSalaries['salaries'][number];
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

@Component({ selector: 'app-suivi-rh-absences', templateUrl: './suivi-rh.component.html' })
export class SuiviRhComponent implements OnInit {
  private readonly service = inject(AbsencesService);
  private readonly organisation = inject(OrganisationService);
  private readonly toastr = inject(ToastrService);
  @ViewChild('ficheModal') ficheModal?: ModalDirective;

  readonly nombre = nombreFr;
  onglet: 'soldes' | 'reprise' | 'paie' | 'stats' = 'soldes';
  departements: any[] = [];
  /** Gestion des soldes activée (onglets Soldes et Reprise) */
  soldesActifs = true;

  // Soldes
  soldes?: SoldesSalaries;
  recherche = '';
  chargement = false;
  salarie?: Salarie;
  mouvements: Mouvement[] = [];
  ajustement = { compteur: '', jours: '', motif: '' };
  erreurAjustement = '';
  envoi = false;

  // Reprise
  fichier: File | null = null;
  resultat?: ResultatReprise;
  erreurReprise = '';

  // Paie et statistiques
  du = iso(new Date(new Date().getFullYear(), new Date().getMonth(), 1));
  au = iso(new Date(new Date().getFullYear(), new Date().getMonth() + 1, 0));
  departement: number | null = null;
  enValidation = false;
  stats?: Statistiques;

  ngOnInit(): void {
    this.organisation.departementsTous().subscribe(d => this.departements = d);
    this.service.referentiel().subscribe(r => {
      this.soldesActifs = r.soldes_actifs;
      if (r.soldes_actifs) this.chargerSoldes(); else this.onglet = 'paie';
    });
  }

  // ── Soldes ──
  chargerSoldes(): void {
    this.chargement = true;
    this.service.soldesSalaries(this.recherche.trim()).subscribe({
      next: s => { this.soldes = s; this.chargement = false; },
      error: () => this.chargement = false,
    });
  }

  ouvrir(s: Salarie): void {
    this.salarie = s;
    this.ajustement = { compteur: this.soldes?.compteurs[0]?.code ?? '', jours: '', motif: '' };
    this.erreurAjustement = '';
    this.mouvements = [];
    this.service.mouvements({ user: s.id }).subscribe(m => this.mouvements = m);
    this.ficheModal?.show();
  }

  ajuster(): void {
    if (!this.salarie) return;
    this.envoi = true; this.erreurAjustement = '';
    this.service.ajuster({ user: this.salarie.id, ...this.ajustement }).subscribe({
      next: solde => {
        this.envoi = false;
        this.salarie!.soldes[solde.compteur] = solde;
        this.ajustement.jours = ''; this.ajustement.motif = '';
        this.toastr.success('Ajustement enregistré.');
        this.service.mouvements({ user: this.salarie!.id }).subscribe(m => this.mouvements = m);
      },
      error: e => { this.envoi = false; this.erreurAjustement = e?.message || 'Ajustement impossible.'; },
    });
  }

  get lignesSoldes(): any[] {
    return (this.soldes?.salaries ?? []).map(s => {
      const l: any = { matricule: s.matricule, nom: s.nom, departement: s.departement };
      this.soldes!.compteurs.forEach(c => l[c.code] = s.soldes[c.code] ? Number(s.soldes[c.code].disponible) : null);
      return l;
    });
  }
  get colonnesSoldes(): any[] {
    return [{ libelle: 'Matricule', champ: 'matricule' }, { libelle: 'Salarié', champ: 'nom' }, { libelle: 'Département', champ: 'departement' },
            ...(this.soldes?.compteurs ?? []).map(c => ({ libelle: `${c.libelle} (disponible)`, champ: c.code }))];
  }

  // ── Reprise ──
  telechargerModele(): void {
    this.service.modeleReprise().subscribe(b => enregistrerFichier(b, 'reprise_soldes_absences.xlsx'));
  }
  choisirFichier(ev: Event): void {
    this.fichier = (ev.target as HTMLInputElement).files?.[0] ?? null;
    this.resultat = undefined; this.erreurReprise = '';
  }
  importer(enregistrer: boolean): void {
    if (!this.fichier) return;
    this.envoi = true; this.erreurReprise = '';
    this.service.reprise(this.fichier, enregistrer).subscribe({
      next: r => {
        this.envoi = false; this.resultat = r;
        if (r.enregistre) { this.toastr.success(`${r.lignes.length} solde(s) repris.`); this.chargerSoldes(); }
      },
      error: e => { this.envoi = false; this.erreurReprise = e?.message || 'Import impossible.'; },
    });
  }

  // ── Paie ──
  exporterPaie(): void {
    this.envoi = true;
    this.service.exportPaie(this.du, this.au, this.departement, this.enValidation).subscribe({
      next: b => { this.envoi = false; enregistrerFichier(b, `absences_paie_${this.du}_${this.au}.xlsx`); },
      error: e => { this.envoi = false; this.toastr.error(typeof e === 'string' ? e : 'Export impossible.'); },
    });
  }

  // ── Statistiques ──
  chargerStats(): void {
    this.envoi = true;
    this.service.statistiques(this.du, this.au, this.departement).subscribe({
      next: s => { this.envoi = false; this.stats = s; },
      error: e => { this.envoi = false; this.toastr.error(typeof e === 'string' ? e : 'Calcul impossible.'); },
    });
  }
  lignesStat(l: any[]): any[] { return l.map(x => ({ ...x, jours: Number(x.jours), part: Number(x.part), taux: x.taux !== undefined ? Number(x.taux) : undefined })); }
  readonly colonnesStat = [
    { libelle: 'Libellé', champ: 'libelle' }, { libelle: 'Jours', champ: 'jours' }, { libelle: 'Absences', champ: 'nombre' },
    { libelle: 'Part (%)', champ: 'part' },
  ] as any[];
  readonly colonnesMois = [
    { libelle: 'Mois', champ: 'libelle' }, { libelle: 'Jours', champ: 'jours' }, { libelle: "Taux d'absentéisme (%)", champ: 'taux' },
  ] as any[];
  readonly colonnesMouvements = [
    { libelle: 'Date', champ: 'date', format: 'date' }, { libelle: 'Compteur', champ: 'compteur_libelle' },
    { libelle: 'Mouvement', champ: 'nature_libelle' }, { libelle: 'Jours', champ: 'jours' }, { libelle: 'Motif', champ: 'motif' },
    { libelle: 'Demande', champ: 'demande_reference' }, { libelle: 'Auteur', champ: 'auteur_nom' },
  ] as any[];
  get lignesMouvements(): any[] { return this.mouvements.map(m => ({ ...m, jours: Number(m.jours) })); }
}
