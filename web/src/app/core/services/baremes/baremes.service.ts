// src/app/core/services/baremes/baremes.service.ts
//
// API du lot 3 : barèmes datés (per diem, tarifs, forfait, taux de change),
// paramètres système, lieux (pays, villes, distances), calcul des missions.

import { Injectable } from '@angular/core';
import { HttpClient, HttpContext, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { ERREURS_DETAILLEES } from 'src/app/core/helpers/error.interceptor';
import { environment } from 'src/environments/environment';

export type CodeBareme = 'per-diem' | 'kilometrique' | 'transport-ville' | 'rubriques' | 'taux-change';

export interface LigneBareme {
  id?: number; date_effet: string; motif: string; modifie_par_nom?: string | null; modifie_le?: string;
  montant?: string; devise?: string; taux?: string; type_mission?: string; type_mission_libelle?: string;
  categorie?: number | null; categorie_libelle?: string; ville?: number; ville_libelle?: string;
  moyen?: number | null; moyen_libelle?: string; rubrique?: number; rubrique_libelle?: string;
  precedente?: { id: number; date_effet: string; valeur: string; devise: string } | null;
  en_vigueur?: boolean; supprimable?: boolean;
}

export interface ParametreSysteme {
  devise_reference: string; taille_max_piece_mo: number; modifiable_devise?: boolean;
  raison_sociale?: string; adresse?: string; ville?: string; pays?: string; logo?: string | null;
  telephone?: string; fax?: string; centre_impots?: string; regime_imposition?: string;
  formulaires?: Record<string, Record<string, string>>; jours_ouvres?: number[];
  canal_email?: boolean; canal_push?: boolean; email_configure?: boolean; push_configure?: boolean;
}
export interface JourFerie { id?: number; date: string; libelle: string; }
export interface Pays { id?: number; code_iso: string; libelle: string; devise_usuelle: string; actif: boolean; nb_villes?: number; }
export interface Ville { id?: number; libelle: string; pays: number; pays_libelle?: string; pays_code?: string; actif: boolean; latitude?: number | string | null; longitude?: number | string | null; }
export interface Distance { id?: number; ville_a: number; ville_b: number; ville_a_libelle?: string; ville_b_libelle?: string; km: number; }

export interface LigneRecap {
  rubrique: string; libelle: string; base: string | null; unite: string; tarif: string | null; devise: string;
  taux: string | null; montant: string; montant_ref: string | null; signalement: string;
}
export interface Calcul {
  lignes: LigneRecap[]; total_ref: string; devise_reference?: string; nombre_jours?: number | null;
  erreurs: string[]; signalements: string[]; date_baremes?: string; categorie?: string | null;
  recalcul?: { ancien_total_ref: string | null; date_baremes: string };
  mission?: any; champs?: Record<string, string>;
}

/** Moyen de transport paramétrable (Paramètres › Transport et frais) */
export interface MoyenTransport {
  id?: number; code?: string; libelle: string; mode_calcul: 'kilometrique' | 'tarif_ville' | 'aucun' | 'saisi';
  mode_calcul_libelle?: string; missions: 'toutes' | 'locale' | 'hors_pays'; missions_libelle?: string;
  infos_vehicule: boolean; rattachees: number[]; rattachees_libelles?: string[]; actif: boolean; ordre: number;
}
/** Rubrique de frais paramétrable */
export interface RubriqueFrais {
  id?: number; code?: string; libelle: string; mode_montant: 'saisi' | 'forfait' | 'par_jour'; mode_montant_libelle?: string;
  missions: 'toutes' | 'locale' | 'hors_pays'; missions_libelle?: string; classement_note: 'hotel' | 'transport' | 'divers';
  /** Forfait que le demandeur peut ajuster, avec justification */
  ajustable?: boolean;
  classement_note_libelle?: string; rattachees: number[]; rattachees_libelles?: string[]; actif: boolean; ordre: number;
  tarif?: { montant: string; devise: string; date_effet: string } | null;
}
export const MODES_CALCUL = [
  { code: 'kilometrique', libelle: 'Au kilomètre (véhicule personnel déclaré)' },
  { code: 'tarif_ville', libelle: 'Tarif de la ville de destination' },
  { code: 'saisi', libelle: 'Montant saisi par le demandeur (avec justification)' },
  { code: 'aucun', libelle: 'Aucune indemnité de transport' },
];
export const MODES_MONTANT = [
  { code: 'saisi', libelle: 'Montant saisi par le demandeur' },
  { code: 'forfait', libelle: 'Forfait du barème' },
  { code: 'par_jour', libelle: 'Forfait du barème × nombre de jours' },
];
export const MISSIONS_CONCERNEES = [
  { code: 'toutes', libelle: 'Toutes les missions' }, { code: 'locale', libelle: 'Missions locales' },
  { code: 'hors_pays', libelle: 'Missions hors pays' },
];
export const CLASSEMENTS_NOTE = [
  { code: 'hotel', libelle: 'Hôtel' }, { code: 'transport', libelle: 'Transport' }, { code: 'divers', libelle: 'Divers' },
];

const detaille = () => ({ context: new HttpContext().set(ERREURS_DETAILLEES, true) });

@Injectable({ providedIn: 'root' })
export class BaremesService {
  private readonly api = `${environment.apiUrl}/api/api`;

  constructor(private http: HttpClient) {}

  private params(v: Record<string, any>): HttpParams {
    let p = new HttpParams();
    for (const [k, x] of Object.entries(v)) if (x !== undefined && x !== null && x !== '') p = p.set(k, String(x));
    return p;
  }

  // ── Barèmes ───────────────────────────────────────────────
  lignes(code: CodeBareme, filtres: Record<string, any> = {}): Observable<LigneBareme[]> {
    return this.http.get<LigneBareme[]>(`${this.api}/baremes/${code}/`, { params: this.params(filtres) });
  }
  ajouter(code: CodeBareme, l: Partial<LigneBareme>): Observable<LigneBareme> {
    return this.http.post<LigneBareme>(`${this.api}/baremes/${code}/`, l, detaille());
  }
  supprimer(code: CodeBareme, id: number) { return this.http.delete(`${this.api}/baremes/${code}/${id}/`); }

  parametres(): Observable<ParametreSysteme> { return this.http.get<ParametreSysteme>(`${this.api}/parametres-systeme/`); }
  enregistrerParametres(p: Partial<ParametreSysteme>): Observable<ParametreSysteme> {
    return this.http.patch<ParametreSysteme>(`${this.api}/parametres-systeme/`, p, detaille());
  }

  envoyerLogo(fichier: File): Observable<ParametreSysteme> {
    const f = new FormData();
    f.append('logo', fichier);
    return this.http.patch<ParametreSysteme>(`${this.api}/parametres-systeme/`, f, detaille());
  }

  joursFeries(annee?: number): Observable<JourFerie[]> {
    return this.http.get<JourFerie[]>(`${this.api}/jours-feries/`, { params: this.params({ annee }) });
  }
  ajouterJourFerie(j: JourFerie): Observable<JourFerie> { return this.http.post<JourFerie>(`${this.api}/jours-feries/`, j, detaille()); }
  supprimerJourFerie(id: number) { return this.http.delete(`${this.api}/jours-feries/${id}/`); }

  // ── Lieux ─────────────────────────────────────────────────
  pays(tous = false): Observable<Pays[]> { return this.http.get<Pays[]>(`${this.api}/pays/`, { params: this.params({ tous: tous ? 1 : '' }) }); }
  enregistrerPays(p: Pays): Observable<Pays> {
    return p.id ? this.http.patch<Pays>(`${this.api}/pays/${p.id}/`, p, detaille()) : this.http.post<Pays>(`${this.api}/pays/`, p, detaille());
  }
  villes(f: { pays?: number; pays_code?: string; exclure_pays_code?: string; tous?: number } = {}): Observable<Ville[]> {
    return this.http.get<Ville[]>(`${this.api}/villes/`, { params: this.params(f) });
  }
  enregistrerVille(v: Ville): Observable<Ville> {
    return v.id ? this.http.patch<Ville>(`${this.api}/villes/${v.id}/`, v, detaille()) : this.http.post<Ville>(`${this.api}/villes/`, v, detaille());
  }
  supprimerVille(id: number) { return this.http.delete(`${this.api}/villes/${id}/`); }
  distances(ville?: number): Observable<Distance[]> {
    return this.http.get<Distance[]>(`${this.api}/distances/`, { params: this.params({ ville }) });
  }
  enregistrerDistance(d: Distance): Observable<Distance> {
    return d.id ? this.http.patch<Distance>(`${this.api}/distances/${d.id}/`, d, detaille())
                : this.http.post<Distance>(`${this.api}/distances/`, d, detaille());
  }
  supprimerDistance(id: number) { return this.http.delete(`${this.api}/distances/${id}/`); }

  // ── Moyens de transport et rubriques de frais ─────────────
  moyensTransport(f: { actifs?: number; type_mission?: string } = {}): Observable<MoyenTransport[]> {
    return this.http.get<MoyenTransport[]>(`${this.api}/moyens-transport/`, { params: this.params(f) });
  }
  enregistrerMoyen(m: MoyenTransport): Observable<MoyenTransport> {
    return m.id ? this.http.patch<MoyenTransport>(`${this.api}/moyens-transport/${m.id}/`, m, detaille())
                : this.http.post<MoyenTransport>(`${this.api}/moyens-transport/`, m, detaille());
  }
  supprimerMoyen(id: number) { return this.http.delete(`${this.api}/moyens-transport/${id}/`); }
  rubriquesFrais(f: { actifs?: number; type_mission?: string } = {}): Observable<RubriqueFrais[]> {
    return this.http.get<RubriqueFrais[]>(`${this.api}/rubriques-frais/`, { params: this.params(f) });
  }
  enregistrerRubrique(r: RubriqueFrais): Observable<RubriqueFrais> {
    return r.id ? this.http.patch<RubriqueFrais>(`${this.api}/rubriques-frais/${r.id}/`, r, detaille())
                : this.http.post<RubriqueFrais>(`${this.api}/rubriques-frais/`, r, detaille());
  }
  supprimerRubrique(id: number) { return this.http.delete(`${this.api}/rubriques-frais/${id}/`); }

  // ── Calcul des missions ───────────────────────────────────
  calculer(typeDemande: number, mission: any, demande?: number | null): Observable<Calcul> {
    return this.http.post<Calcul>(`${this.api}/missions/calculer/`, { type_demande: typeDemande, mission, demande: demande ?? null });
  }
}
