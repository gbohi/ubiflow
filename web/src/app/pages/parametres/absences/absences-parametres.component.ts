// src/app/pages/parametres/absences/absences-parametres.component.ts
//
// Paramètres › Absences, sur trois niveaux : catégories (chacune avec son
// circuit de validation), types d'absence (toutes leurs règles), compteurs ;
// plus les paramètres généraux (semaine, demi-journées, gestionnaires RH,
// constat des absences). Écriture : administrateurs et gestionnaires RH.

import { Component, OnInit, ViewChild, inject } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { ModalDirective } from 'ngx-bootstrap/modal';
import { ToastrService } from 'ngx-toastr';
import {
  AbsencesService, CategorieAbsence, Choix, CompteurAbsence, ParametresAbsence, Referentiel, TypeAbsence,
} from 'src/app/core/services/absences/absences.service';
import { DemandesService } from 'src/app/core/services/demandes/demandes.service';
import { OrganisationService, messageErreur } from 'src/app/core/services/organisation/organisation.service';
import { TokenStorageService } from 'src/app/core/services/token-storage.service';
import { aUnRole } from 'src/app/core/helpers/roles';
import { ColonneExport } from 'src/app/shared/export-liste/export-liste.component';

type Onglet = 'categories' | 'types' | 'compteurs' | 'general';

export const JOURS = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche'];

@Component({
  selector: 'app-absences-parametres',
  templateUrl: './absences-parametres.component.html',
})
export class AbsencesParametresComponent implements OnInit {
  private readonly service = inject(AbsencesService);
  private readonly demandes = inject(DemandesService);
  private readonly organisation = inject(OrganisationService);
  private readonly toast = inject(ToastrService);
  private readonly tokens = inject(TokenStorageService);
  private readonly route = inject(ActivatedRoute);

  readonly jours = JOURS;
  ecriture = false;
  readonly circuits: boolean;

  onglet: Onglet = 'categories';
  ref?: Referentiel;
  categories: CategorieAbsence[] = [];
  types: TypeAbsence[] = [];
  compteurs: CompteurAbsence[] = [];
  parametres?: ParametresAbsence;
  /** Activation enregistrée (module, soldes) : un changement modifie les menus */
  private activation = '';
  typesPieces: { id: number; libelle: string }[] = [];
  responsabilites: { id: number; libelle: string }[] = [];
  filtreCategorie: number | null = null;
  recherche = '';

  @ViewChild('ficheModal', { static: false }) ficheModal?: ModalDirective;
  ficheCategorie: CategorieAbsence = this.categorieVide();
  ficheType: TypeAbsence = this.typeVide();
  ficheCompteur: CompteurAbsence = this.compteurVide();
  erreurs: any = null;
  enCours = false;

  constructor() {
    this.circuits = aUnRole(this.tokens.getUser(), ['super_admin', 'admin', 'admin_workflow']);
  }

  ngOnInit(): void {
    const o = this.route.snapshot.queryParamMap.get('onglet') as Onglet | null;
    if (o && ['categories', 'types', 'compteurs', 'general'].includes(o)) this.onglet = o;
    this.service.referentiel().subscribe(r => { this.ref = r; this.ecriture = r.peut_parametrer; });
    this.demandes.typesPieces().subscribe((t: any[]) => this.typesPieces = t);
    this.organisation.responsabilites().subscribe(r => this.responsabilites = r as any);
    this.charger();
  }

  charger(): void {
    this.service.categories().subscribe(c => this.categories = c);
    this.service.types().subscribe(t => this.types = t);
    this.service.compteurs().subscribe(c => this.compteurs = c);
    this.service.parametres().subscribe(p => { this.parametres = p; this.activation = `${p.module_actif}/${p.soldes_actifs}`; });
  }

  get typesFiltres(): TypeAbsence[] {
    const q = this.recherche.trim().toLowerCase();
    return this.types.filter(t => (!this.filtreCategorie || t.categorie === this.filtreCategorie)
      && (!q || t.libelle.toLowerCase().includes(q) || t.code.includes(q)));
  }

  libelle(liste: Choix[] | undefined, code: string): string { return liste?.find(x => x.code === code)?.libelle ?? code; }

  // ── Valeurs par défaut d'une nouvelle fiche (modifiables ensuite) ──
  private categorieVide(): CategorieAbsence {
    return { code: '', libelle: '', description: '', icone: 'ri-calendar-event-line', ordre: 100, actif: true, couleur: '#1565c0' };
  }
  private typeVide(): TypeAbsence {
    return {
      code: '', libelle: '', categorie: this.filtreCategorie, description: '', reference_reglementaire: '', mode_duree: 'libre',
      duree: null, unite: 'ouvrable', demi_journee: true, compteur: null, remuneration: 'maintenue', taux_remuneration: null,
      anciennete_min_mois: 0, public: 'tous', justificatif: 'aucun', type_piece: null, moment_justificatif: 'avant',
      delai_justificatif_jours: null, delai_prevenance_jours: 0, a_posteriori: false, delai_a_posteriori_jours: null,
      validation_hierarchique: true, validation_rh: true, confidentiel: false, visible_calendrier: true, mode_saisie: 'demande', regularisable: false,
      delai_regularisation_jours: null, actif: true, ordre: 100,
    };
  }
  private compteurVide(): CompteurAbsence {
    return {
      code: '', libelle: '', mode: 'dotation', droit: 0, unite: 'ouvrable', periode: 'civile', mois_debut: 1,
      anciennete_min_mois: 0, report_autorise: false, report_max: null, solde_negatif_autorise: false, date_debut: null,
      actif: true, ordre: 100, majorations: [],
    };
  }

  // ── Export de l'onglet affiché ──
  get titreExport(): string {
    return { categories: "Catégories d'absence", types: "Types d'absence", compteurs: "Compteurs d'absence", general: 'Absences' }[this.onglet];
  }
  get lignesExport(): any[] {
    if (this.onglet === 'categories') return this.categories.map(c => ({ ...c, circuit: c.circuit_publie ? `Version ${c.circuit_publie.numero}` : 'Aucun' }));
    if (this.onglet === 'compteurs') return this.compteurs.map(c => ({ ...c, majorations_txt: c.majorations.map(m => `${m.anciennete_annees} ans : +${m.jours}`).join(', ') }));
    return this.typesFiltres.map(t => ({ ...t, duree_txt: t.duree ? `${t.duree} ${t.unite_libelle}` : '' }));
  }
  get colonnesExport(): ColonneExport[] {
    if (this.onglet === 'categories') return [{ libelle: 'Code', champ: 'code' }, { libelle: 'Catégorie', champ: 'libelle' },
      { libelle: 'Types', champ: 'nombre_types' }, { libelle: 'Circuit publié', champ: 'circuit' }, { libelle: 'Active', champ: 'actif', format: 'oui_non' }];
    if (this.onglet === 'compteurs') return [{ libelle: 'Code', champ: 'code' }, { libelle: 'Compteur', champ: 'libelle' },
      { libelle: 'Mode', champ: 'mode_libelle' }, { libelle: 'Droit', champ: 'droit' }, { libelle: 'Unité', champ: 'unite_libelle' },
      { libelle: 'Période', champ: 'periode_libelle' }, { libelle: 'Report', champ: 'report_autorise', format: 'oui_non' },
      { libelle: 'Majorations', champ: 'majorations_txt' }];
    return [{ libelle: 'Catégorie', champ: 'categorie_libelle' }, { libelle: 'Code', champ: 'code' }, { libelle: 'Type', champ: 'libelle' },
      { libelle: 'Durée', champ: 'mode_duree_libelle' }, { libelle: 'Jours', champ: 'duree_txt' }, { libelle: 'Compteur', champ: 'compteur_libelle' },
      { libelle: 'Rémunération', champ: 'remuneration_libelle' }, { libelle: 'Justificatif', champ: 'justificatif_libelle' },
      { libelle: 'Pièce', champ: 'type_piece_libelle' }, { libelle: 'Validation N+1', champ: 'validation_hierarchique', format: 'oui_non' },
      { libelle: 'Validation RH', champ: 'validation_rh', format: 'oui_non' }, { libelle: 'Confidentiel', champ: 'confidentiel', format: 'oui_non' },
      { libelle: 'Saisie', champ: 'mode_saisie_libelle' }, { libelle: 'Actif', champ: 'actif', format: 'oui_non' }];
  }

  // ── Fiches ──
  nouveau(objet?: any): void {
    this.erreurs = null;
    if (this.onglet === 'categories') this.ficheCategorie = objet ? { ...objet } : this.categorieVide();
    else if (this.onglet === 'types') this.ficheType = objet ? { ...objet } : this.typeVide();
    else this.ficheCompteur = objet ? { ...objet, majorations: objet.majorations.map((m: any) => ({ ...m })) } : this.compteurVide();
    this.ficheModal?.show();
  }

  ajouterMajoration(): void { this.ficheCompteur.majorations.push({ anciennete_annees: 5, jours: 1 }); }
  retirerMajoration(i: number): void { this.ficheCompteur.majorations.splice(i, 1); }

  enregistrer(): void {
    if (this.enCours) return;
    this.enCours = true;
    this.erreurs = null;
    const req: any = this.onglet === 'categories' ? this.service.enregistrerCategorie(this.ficheCategorie)
      : this.onglet === 'types' ? this.service.enregistrerType(this.ficheType)
      : this.service.enregistrerCompteur(this.ficheCompteur);
    req.subscribe({
      next: () => { this.enCours = false; this.ficheModal?.hide(); this.toast.success('Enregistré.'); this.charger(); },
      error: (e: any) => { this.enCours = false; this.erreurs = e?.champs ?? null; this.toast.error(messageErreur(e, 'Vérifiez la saisie.')); },
    });
  }

  supprimer(o: { id?: number; libelle: string }): void {
    if (!confirm(`Supprimer « ${o.libelle} » ? (impossible s'il est déjà utilisé : désactivez-le alors)`)) return;
    const req = this.onglet === 'categories' ? this.service.supprimerCategorie(o.id!)
      : this.onglet === 'types' ? this.service.supprimerType(o.id!) : this.service.supprimerCompteur(o.id!);
    req.subscribe({ next: () => { this.toast.success('Supprimé.'); this.charger(); }, error: e => this.toast.error(messageErreur(e)) });
  }

  // ── Paramètres généraux ──
  basculerJour(liste: 'jours_ouvrables' | 'jours_ouvres', j: number): void {
    if (!this.parametres || !this.ecriture) return;
    const l = this.parametres[liste];
    this.parametres[liste] = l.includes(j) ? l.filter(x => x !== j) : [...l, j].sort();
  }

  enregistrerParametres(): void {
    if (!this.parametres || this.enCours) return;
    this.enCours = true;
    this.erreurs = null;
    this.service.enregistrerParametres(this.parametres).subscribe({
      next: p => {
        this.enCours = false;
        const changement = `${p.module_actif}/${p.soldes_actifs}` !== this.activation;
        this.activation = `${p.module_actif}/${p.soldes_actifs}`;
        this.parametres = p;
        this.service.oublierReferentiel();
        this.toast.success(changement ? 'Paramètres enregistrés. Les menus seront mis à jour au prochain chargement de la page.'
                                      : 'Paramètres enregistrés.');
      },
      error: (e: any) => { this.enCours = false; this.erreurs = e?.champs ?? null; this.toast.error(messageErreur(e, 'Vérifiez la saisie.')); },
    });
  }

  erreur(cle: string): string | null {
    const e = this.erreurs?.[cle];
    return e ? (Array.isArray(e) ? e.join(' ') : String(e)) : null;
  }
}
