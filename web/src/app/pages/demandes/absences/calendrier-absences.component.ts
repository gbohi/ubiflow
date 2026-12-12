// src/app/pages/demandes/absences/calendrier-absences.component.ts
//
// Calendrier des absences du mois : une ligne par personne visible (son
// équipe selon le paramétrage, tout le monde pour les RH), une colonne par
// jour ; demi-journées, jours non ouvrables et fériés distingués. Les
// absences en cours de validation sont hachurées. Sert à planifier ses
// absences en voyant celles de l'équipe.

import { Component, OnInit, inject } from '@angular/core';
import { AbsenceCalendrier, AbsencesService, Calendrier, Referentiel } from 'src/app/core/services/absences/absences.service';
import { OrganisationService } from 'src/app/core/services/organisation/organisation.service';

interface Jour { date: string; num: number; lettre: string; ouvrable: boolean; ferie: string; aujourdhui: boolean; }
interface Cellule { absence: AbsenceCalendrier | null; matin: boolean; apresMidi: boolean; }

const LETTRES = ['D', 'L', 'M', 'M', 'J', 'V', 'S'];
const MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

@Component({
  selector: 'app-calendrier-absences',
  templateUrl: './calendrier-absences.component.html',
  styles: [`
    .cal-wrap { overflow-x: auto; }
    .cal { border-collapse: separate; border-spacing: 0; font-size: 12px; min-width: 100%; }
    .cal th, .cal td { border-bottom: 1px solid var(--bs-border-color-translucent); text-align: center; padding: 0; }
    .cal .nom { position: sticky; left: 0; background: var(--bs-body-bg); text-align: left; padding: 4px 10px; min-width: 190px; z-index: 1; white-space: nowrap; }
    .cal .j { width: 28px; min-width: 28px; height: 34px; }
    .cal .ko { background: #eef1f5; }
    .cal .auj { box-shadow: inset 0 0 0 2px var(--bs-primary); }
    .cal .moi .nom { font-weight: 600; }
    .demi { display: flex; height: 22px; margin: 0 1px; border-radius: 3px; overflow: hidden; cursor: default; }
    .demi > span { flex: 1; }
    .attente > span, .pastille.attente { background-image: repeating-linear-gradient(45deg, rgba(255,255,255,.6) 0 3px, transparent 3px 6px); }
    .pastille { display: inline-block; width: 12px; height: 12px; border-radius: 3px; vertical-align: -2px; }
  `],
})
export class CalendrierAbsencesComponent implements OnInit {
  private readonly service = inject(AbsencesService);
  private readonly organisation = inject(OrganisationService);

  mois = new Date(new Date().getFullYear(), new Date().getMonth(), 1);
  donnees?: Calendrier;
  jours: Jour[] = [];
  grille: { personne: Calendrier['personnes'][number]; cellules: Cellule[] }[] = [];
  legende: { libelle: string; couleur: string }[] = [];
  departements: any[] = [];
  departement: number | null = null;
  ref?: Referentiel;
  chargement = false;

  ngOnInit(): void {
    this.service.referentiel().subscribe(r => {
      this.ref = r;
      if (r.est_rh) this.organisation.departementsTous().subscribe(d => this.departements = d);
    });
    this.charger();
  }

  get titre(): string { return `${MOIS[this.mois.getMonth()]} ${this.mois.getFullYear()}`; }

  decaler(n: number): void {
    this.mois = new Date(this.mois.getFullYear(), this.mois.getMonth() + n, 1);
    this.charger();
  }
  aujourdhui(): void { this.mois = new Date(new Date().getFullYear(), new Date().getMonth(), 1); this.charger(); }

  charger(): void {
    const fin = new Date(this.mois.getFullYear(), this.mois.getMonth() + 1, 0);
    this.chargement = true;
    this.service.calendrier(iso(this.mois), iso(fin), this.departement).subscribe({
      next: c => { this.donnees = c; this.construire(c, fin); this.chargement = false; },
      error: () => this.chargement = false,
    });
  }

  private construire(c: Calendrier, fin: Date): void {
    const feries = new Map(c.feries.map(f => [f.date, f.libelle]));
    const auj = iso(new Date());
    this.jours = [];
    for (let d = new Date(this.mois); d <= fin; d.setDate(d.getDate() + 1)) {
      const lundi0 = (d.getDay() + 6) % 7;
      const date = iso(d);
      this.jours.push({ date, num: d.getDate(), lettre: LETTRES[d.getDay()], ouvrable: c.jours_ouvrables.includes(lundi0),
                        ferie: feries.get(date) ?? '', aujourdhui: date === auj });
    }
    this.grille = c.personnes.map(p => ({
      personne: p,
      cellules: this.jours.map(j => {
        const a = c.absences.find(x => x.user === p.id && x.debut <= j.date && j.date <= x.fin) ?? null;
        return { absence: a, matin: !!a && !(a.debut === j.date && a.debut_moment === 'apres_midi'),
                 apresMidi: !!a && !(a.fin === j.date && a.fin_moment === 'midi') };
      }),
    }));
    const vues = new Map<string, string>();
    c.absences.forEach(a => vues.set(a.categorie_libelle, a.couleur || '#1565c0'));
    this.legende = [...vues].map(([libelle, couleur]) => ({ libelle, couleur }));
  }

  infobulle(a: AbsenceCalendrier, nom: string): string {
    const n = (v: string) => String(Number(v)).replace('.', ',');
    return `${nom} — ${a.libelle} : du ${a.debut.split('-').reverse().join('/')} au ${a.fin.split('-').reverse().join('/')}`
      + (a.duree ? ` (${n(a.duree)} ${a.unite_libelle.toLowerCase()}(s))` : '') + ` · ${a.statut_libelle}`;
  }
  enAttente(a: AbsenceCalendrier): boolean { return a.statut === 'en_validation'; }
}
