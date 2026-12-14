// src/app/core/services/absences/absences.service.ts
//
// API du module Absences : catégories (types de demande de la famille
// « absence », chacune avec son circuit), types d'absence et leurs règles,
// compteurs, paramètres généraux, calcul pendant la saisie, soldes.
// Les listes de choix viennent du serveur (/absences/referentiel/).

import { Injectable } from '@angular/core';
import { HttpClient, HttpContext, HttpParams } from '@angular/common/http';
import { Observable, shareReplay } from 'rxjs';
import { ERREURS_DETAILLEES } from 'src/app/core/helpers/error.interceptor';
import { environment } from 'src/environments/environment';

export interface Choix { code: string; libelle: string; }
export interface Referentiel {
  unites: Choix[]; modes_duree: Choix[]; remunerations: Choix[]; publics: Choix[]; justificatifs: Choix[];
  moments: Choix[]; saisies: Choix[]; modes_compteur: Choix[]; periodes: Choix[]; natures_mouvement: Choix[];
  moments_debut: Choix[]; moments_fin: Choix[]; visibilites: Choix[]; est_rh: boolean; peut_parametrer: boolean; peut_constater: boolean;
  module_actif: boolean; soldes_actifs: boolean;
}

export interface CategorieAbsence {
  id?: number; code: string; libelle: string; description: string; icone: string; ordre: number; actif: boolean;
  prefixe_reference?: string; couleur: string; nombre_types?: number; nombre_types_demande?: number;
  circuit_publie?: { id: number; numero: number } | null; annulation_demandeur?: string[];
}

export interface TypeAbsence {
  id?: number; code: string; libelle: string; categorie: number | null; categorie_libelle?: string; description: string;
  reference_reglementaire: string; mode_duree: string; mode_duree_libelle?: string; duree: string | number | null;
  unite: string; unite_libelle?: string; demi_journee: boolean; compteur: number | null; compteur_libelle?: string;
  remuneration: string; remuneration_libelle?: string; taux_remuneration: string | number | null;
  anciennete_min_mois: number; public: string; public_libelle?: string;
  justificatif: string; justificatif_libelle?: string; type_piece: number | null; type_piece_libelle?: string;
  moment_justificatif: string; delai_justificatif_jours: number | null; delai_prevenance_jours: number;
  a_posteriori: boolean; delai_a_posteriori_jours: number | null;
  validation_hierarchique: boolean; validation_rh: boolean; confidentiel: boolean; visible_calendrier: boolean;
  mode_saisie: string; mode_saisie_libelle?: string; regularisable: boolean; delai_regularisation_jours: number | null;
  actif: boolean; ordre: number;
}

export interface Majoration { anciennete_annees: number; jours: string | number; }
export interface CompteurAbsence {
  id?: number; code: string; libelle: string; mode: string; mode_libelle?: string; droit: string | number;
  unite: string; unite_libelle?: string; periode: string; periode_libelle?: string; mois_debut: number;
  anciennete_min_mois: number; report_autorise: boolean; report_max: string | number | null;
  solde_negatif_autorise: boolean; date_debut: string | null; actif: boolean; ordre: number;
  majorations: Majoration[]; types_libelles?: string[];
}

export interface ParametresAbsence {
  jours_ouvrables: number[]; jours_ouvres: number[]; demi_journees: boolean; responsabilites_rh: number[];
  constat_par_n_plus_1: boolean; responsabilites_constat: number[]; calendrier_visibilite: string;
  calendrier_en_attente: boolean; relance_justificatif_jours: number; alerte_rh_justificatif: boolean; updated_at?: string;
  module_actif: boolean; soldes_actifs: boolean;
}

export interface Solde {
  compteur: string; libelle: string; unite: string; unite_libelle: string; periode_debut: string; periode_fin: string;
  solde: string; en_attente: string; disponible: string; ouvert: boolean;
}

export interface Mouvement {
  id: number; compteur: string; compteur_libelle: string; periode: string; date: string; nature: string; nature_libelle: string;
  jours: string; motif: string; demande: number | null; demande_reference: string | null; auteur_nom: string; cree_le: string;
}
export interface SoldesSalaries {
  compteurs: { code: string; libelle: string }[];
  salaries: { id: number; matricule: string; nom: string; departement: string; date_embauche: string | null; soldes: Record<string, Solde> }[];
}
export interface LigneReprise { ligne: number; matricule: string; compteur: string; nom?: string; solde?: string; date?: string; erreurs: string[]; }
export interface ResultatReprise { lignes: LigneReprise[]; erreurs: number; enregistre: boolean; }
export interface ARegulariser { id: number; reference: string; debut: string; fin: string; type_absence_libelle: string; limite: string; }
export interface AbsenceCalendrier {
  id: number | null; reference: string; user: number; debut: string; fin: string; debut_moment: string; fin_moment: string;
  categorie: number; categorie_libelle: string; couleur: string; icone: string; libelle: string; duree: string; unite_libelle: string;
  statut: string; statut_libelle: string;
}
export interface Calendrier {
  du: string; au: string; rh: boolean; visibilite: string; jours_ouvrables: number[];
  personnes: { id: number; nom: string; matricule: string; departement: string; moi: boolean }[];
  absences: AbsenceCalendrier[]; feries: { date: string; libelle: string }[];
}
export interface LigneStat { libelle: string; jours: string; nombre: number; part: string; }
export interface Statistiques {
  du: string; au: string; unite: string; effectif: number; jours_ouvrables: string; jours_absence: string; salaries_absents: number;
  taux_absenteisme: string; par_categorie: LigneStat[]; par_type: LigneStat[]; par_departement: LigneStat[]; par_salarie: LigneStat[];
  par_mois: { libelle: string; jours: string; taux: string }[];
}

export interface FiltresRecap {
  du: string; au: string; departement?: number | null; categorie?: number | null; type_absence?: string;
  remuneration?: string; search?: string; en_validation?: boolean; tous?: boolean;
}
export interface LigneRecap {
  id: number; matricule: string; nom: string; departement: string; moi: boolean; nombre: number; jours: string;
  en_validation: string; non_remuneres: string | null;
}
export interface Recapitulatif {
  du: string; au: string; unite: string; portee: 'rh' | 'equipe' | 'soi'; paie: boolean; lignes: LigneRecap[];
  total: { salaries: number; nombre: number; jours: string };
}
export interface AbsenceRecap {
  id: number; reference: string; categorie: string; libelle: string; confidentiel: boolean; debut: string; fin: string;
  debut_moment: string; fin_moment: string; duree: string; unite_libelle: string; jours_periode: string;
  remuneration: string; non_remuneres: string | null; constat: boolean; statut: string; statut_libelle: string;
}
export interface RecapSalarie {
  salarie: { id: number; matricule: string; nom: string; departement: string };
  du: string; au: string; paie: boolean; absences: AbsenceRecap[]; total: string;
}

export interface ResultatAbsence {
  absence: any | null; erreurs: string[]; signalements: string[]; solde: Solde | null; champs: Record<string, string>;
}

const detaille = () => ({ context: new HttpContext().set(ERREURS_DETAILLEES, true) });

@Injectable({ providedIn: 'root' })
export class AbsencesService {
  private readonly api = `${environment.apiUrl}/api/api`;
  private referentiel$?: Observable<Referentiel>;

  constructor(private http: HttpClient) {}

  /** Après un changement des paramètres (module, soldes) : relire le référentiel */
  oublierReferentiel(): void { this.referentiel$ = undefined; }

  referentiel(): Observable<Referentiel> {
    return this.referentiel$ ??= this.http.get<Referentiel>(`${this.api}/absences/referentiel/`).pipe(shareReplay(1));
  }

  categories(actifs = false): Observable<CategorieAbsence[]> {
    return this.http.get<CategorieAbsence[]>(`${this.api}/categories-absence/`, { params: actifs ? { actifs: 1 } : {} });
  }
  enregistrerCategorie(c: CategorieAbsence): Observable<CategorieAbsence> {
    return c.id ? this.http.patch<CategorieAbsence>(`${this.api}/categories-absence/${c.id}/`, c, detaille())
                : this.http.post<CategorieAbsence>(`${this.api}/categories-absence/`, c, detaille());
  }
  supprimerCategorie(id: number) { return this.http.delete(`${this.api}/categories-absence/${id}/`); }

  types(filtres: { categorie?: number; actifs?: boolean; mode_saisie?: string } = {}): Observable<TypeAbsence[]> {
    let p = new HttpParams();
    if (filtres.categorie) p = p.set('categorie', filtres.categorie);
    if (filtres.actifs) p = p.set('actifs', 1);
    if (filtres.mode_saisie) p = p.set('mode_saisie', filtres.mode_saisie);
    return this.http.get<TypeAbsence[]>(`${this.api}/types-absence/`, { params: p });
  }
  enregistrerType(t: TypeAbsence): Observable<TypeAbsence> {
    return t.id ? this.http.put<TypeAbsence>(`${this.api}/types-absence/${t.id}/`, t, detaille())
                : this.http.post<TypeAbsence>(`${this.api}/types-absence/`, t, detaille());
  }
  supprimerType(id: number) { return this.http.delete(`${this.api}/types-absence/${id}/`); }

  compteurs(): Observable<CompteurAbsence[]> { return this.http.get<CompteurAbsence[]>(`${this.api}/compteurs-absence/`); }
  enregistrerCompteur(c: CompteurAbsence): Observable<CompteurAbsence> {
    return c.id ? this.http.put<CompteurAbsence>(`${this.api}/compteurs-absence/${c.id}/`, c, detaille())
                : this.http.post<CompteurAbsence>(`${this.api}/compteurs-absence/`, c, detaille());
  }
  supprimerCompteur(id: number) { return this.http.delete(`${this.api}/compteurs-absence/${id}/`); }

  parametres(): Observable<ParametresAbsence> { return this.http.get<ParametresAbsence>(`${this.api}/absences/parametres/`); }
  enregistrerParametres(p: ParametresAbsence): Observable<ParametresAbsence> {
    return this.http.put<ParametresAbsence>(`${this.api}/absences/parametres/`, p, detaille());
  }

  calculer(categorie: number, absence: any, demande?: number | null, demandeur?: number | null,
           modeSaisie?: string): Observable<ResultatAbsence> {
    return this.http.post<ResultatAbsence>(`${this.api}/absences/calculer/`,
      { categorie, absence, demande: demande ?? undefined, demandeur: demandeur ?? undefined, mode_saisie: modeSaisie });
  }

  soldes(user?: number): Observable<Solde[]> {
    return this.http.get<Solde[]>(`${this.api}/absences/soldes/`, { params: user ? { user } : {} });
  }

  // ── Compteurs (partie C) ──
  mouvements(f: { user?: number; compteur?: string } = {}): Observable<Mouvement[]> {
    let p = new HttpParams();
    if (f.user) p = p.set('user', f.user);
    if (f.compteur) p = p.set('compteur', f.compteur);
    return this.http.get<Mouvement[]>(`${this.api}/absences/mouvements/`, { params: p });
  }
  ajuster(a: { user: number; compteur: string; jours: string | number; motif: string }): Observable<Solde> {
    return this.http.post<Solde>(`${this.api}/absences/ajustements/`, a, detaille());
  }
  soldesSalaries(search = ''): Observable<SoldesSalaries> {
    return this.http.get<SoldesSalaries>(`${this.api}/absences/soldes-salaries/`, { params: search ? { search } : {} });
  }
  modeleReprise(): Observable<Blob> { return this.http.get(`${this.api}/absences/reprise/`, { responseType: 'blob' }); }
  reprise(fichier: File, enregistrer: boolean): Observable<ResultatReprise> {
    const f = new FormData();
    f.append('fichier', fichier);
    f.append('enregistrer', enregistrer ? '1' : '0');
    return this.http.post<ResultatReprise>(`${this.api}/absences/reprise/`, f, detaille());
  }

  // ── Constats, calendrier, paie, statistiques (partie D) ──
  constatables(): Observable<{ id: number; nom: string; matricule: string }[]> {
    return this.http.get<any[]>(`${this.api}/absences/constats/`);
  }
  constater(salarie: number, absence: any): Observable<{ id: number; reference: string }> {
    return this.http.post<any>(`${this.api}/absences/constats/`, { salarie, absence }, detaille());
  }
  aRegulariser(): Observable<ARegulariser[]> { return this.http.get<ARegulariser[]>(`${this.api}/absences/a-regulariser/`); }
  calendrier(du: string, au: string, departement?: number | null): Observable<Calendrier> {
    return this.http.get<Calendrier>(`${this.api}/absences/calendrier/`, { params: { du, au, ...(departement ? { departement } : {}) } });
  }
  exportPaie(du: string, au: string, departement?: number | null, enValidation = false): Observable<Blob> {
    return this.http.get(`${this.api}/absences/export-paie/`, { responseType: 'blob',
      params: { du, au, ...(departement ? { departement } : {}), ...(enValidation ? { en_validation: 1 } : {}) } });
  }
  recapitulatif(f: FiltresRecap): Observable<Recapitulatif> {
    return this.http.get<Recapitulatif>(`${this.api}/absences/recapitulatif/`, { params: this.paramsRecap(f) });
  }
  recapitulatifSalarie(id: number, f: FiltresRecap): Observable<RecapSalarie> {
    return this.http.get<RecapSalarie>(`${this.api}/absences/recapitulatif/${id}/`, { params: this.paramsRecap(f) });
  }
  private paramsRecap(f: FiltresRecap): HttpParams {
    let p = new HttpParams().set('du', f.du).set('au', f.au);
    if (f.departement) p = p.set('departement', f.departement);
    if (f.categorie) p = p.set('categorie', f.categorie);
    if (f.type_absence) p = p.set('type_absence', f.type_absence);
    if (f.remuneration) p = p.set('remuneration', f.remuneration);
    if (f.search?.trim()) p = p.set('search', f.search.trim());
    if (f.en_validation) p = p.set('en_validation', 1);
    if (f.tous) p = p.set('tous', 1);
    return p;
  }
  statistiques(du: string, au: string, departement?: number | null): Observable<Statistiques> {
    return this.http.get<Statistiques>(`${this.api}/absences/statistiques/`, { params: { du, au, ...(departement ? { departement } : {}) } });
  }
}
