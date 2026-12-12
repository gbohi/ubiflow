// src/app/pages/demandes/absences/constater-absence.component.ts
//
// Constat d'absence par le N+1, les RH ou les détenteurs d'une responsabilité
// autorisée (paramétrage « Absences ») : absence injustifiée, abandon de
// poste… Le constat est soumis au circuit de sa catégorie ; le salarié en est
// notifié et peut le régulariser dans le délai paramétré sur le type.

import { Component, OnInit, inject } from '@angular/core';
import { Router } from '@angular/router';
import { ToastrService } from 'ngx-toastr';
import { AbsencesService, TypeAbsence } from 'src/app/core/services/absences/absences.service';

@Component({ selector: 'app-constater-absence', templateUrl: './constater-absence.component.html' })
export class ConstaterAbsenceComponent implements OnInit {
  private readonly service = inject(AbsencesService);
  private readonly router = inject(Router);
  private readonly toastr = inject(ToastrService);

  salaries: { id: number; nom: string; matricule: string }[] = [];
  types: TypeAbsence[] = [];
  salarie: number | null = null;
  categorie: number | null = null;
  absence: Record<string, any> = {};
  erreurs: any = null;
  message = '';
  envoi = false;
  chargement = true;

  ngOnInit(): void {
    this.service.constatables().subscribe({ next: s => { this.salaries = s; this.chargement = false; }, error: () => this.chargement = false });
    this.service.types({ mode_saisie: 'constat', actifs: true }).subscribe(t => {
      this.types = t;
      const cats = [...new Set(t.map(x => x.categorie))];
      if (cats.length === 1) this.categorie = cats[0];
    });
  }

  get categories(): { id: number; libelle: string }[] {
    const vues = new Map<number, string>();
    this.types.forEach(t => t.categorie && vues.set(t.categorie, t.categorie_libelle ?? ''));
    return [...vues].map(([id, libelle]) => ({ id, libelle }));
  }

  envoyer(): void {
    if (!this.salarie) { this.message = 'Choisissez le collaborateur.'; return; }
    this.envoi = true; this.message = ''; this.erreurs = null;
    this.service.constater(this.salarie, this.absence).subscribe({
      next: d => { this.toastr.success(`Constat ${d.reference} enregistré et transmis.`); this.router.navigate(['/demandes', d.id]); },
      error: e => { this.envoi = false; this.erreurs = e?.champs; this.message = e?.message || 'Enregistrement impossible.'; },
    });
  }
}
