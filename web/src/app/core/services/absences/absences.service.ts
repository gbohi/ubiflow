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
  moments_debut: Choix[]; moments_fin: Choix[]; est_rh: boolean; peut_parametrer: boolean;
}

export interface CategorieAbsence {
  id?: number; code: string; libelle: string; description: string; icone: string; ordre: number; actif: boolean;
  prefixe_reference?: string; couleur: string; nombre_types?: number;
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
  validation_hierarchique: boolean; validation_rh: boolean; confidentiel: boolean;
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
  constat_par_n_plus_1: boolean; responsabilites_constat: number[]; updated_at?: string;
}

export interface Solde {
  compteur: string; libelle: string; unite: string; unite_libelle: string; periode_debut: string; periode_fin: string;
  solde: string; en_attente: string; disponible: string; ouvert: boolean;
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

  calculer(categorie: number, absence: any, demande?: number | null, demandeur?: number | null): Observable<ResultatAbsence> {
    return this.http.post<ResultatAbsence>(`${this.api}/absences/calculer/`,
      { categorie, absence, demande: demande ?? undefined, demandeur: demandeur ?? undefined });
  }

  soldes(user?: number): Observable<Solde[]> {
    return this.http.get<Solde[]>(`${this.api}/absences/soldes/`, { params: user ? { user } : {} });
  }
}
