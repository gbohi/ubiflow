// src/app/pages/parametres/transport-frais/transport-frais.component.ts
//
// Moyens de transport et rubriques de frais des missions (paramétrables) :
// règle de calcul, missions concernées, rubriques ajoutées automatiquement
// (rattachements sur un seul niveau, supprimables par le demandeur).
// Écriture : administrateurs et administration financière.

import { Component, OnInit, ViewChild, inject } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { ModalDirective } from 'ngx-bootstrap/modal';
import { ToastrService } from 'ngx-toastr';
import {
  BaremesService, CLASSEMENTS_NOTE, MISSIONS_CONCERNEES, MODES_CALCUL, MODES_MONTANT, MoyenTransport, RubriqueFrais,
} from 'src/app/core/services/baremes/baremes.service';
import { messageErreur } from 'src/app/core/services/organisation/organisation.service';
import { TokenStorageService } from 'src/app/core/services/token-storage.service';
import { aUnRole } from 'src/app/core/helpers/roles';
import { ColonneExport } from 'src/app/shared/export-liste/export-liste.component';

type Onglet = 'moyens' | 'rubriques';

@Component({
  selector: 'app-transport-frais',
  templateUrl: './transport-frais.component.html',
})
export class TransportFraisComponent implements OnInit {
  private readonly service = inject(BaremesService);
  private readonly toast = inject(ToastrService);
  private readonly tokens = inject(TokenStorageService);
  private readonly route = inject(ActivatedRoute);

  readonly modesCalcul = MODES_CALCUL;
  readonly modesMontant = MODES_MONTANT;
  readonly missions = MISSIONS_CONCERNEES;
  readonly classements = CLASSEMENTS_NOTE;
  readonly ecriture: boolean;

  onglet: Onglet = 'moyens';
  moyens: MoyenTransport[] = [];
  rubriques: RubriqueFrais[] = [];

  @ViewChild('ficheModal', { static: false }) ficheModal?: ModalDirective;
  ficheMoyen: MoyenTransport = this.moyenVide();
  ficheRubrique: RubriqueFrais = this.rubriqueVide();
  erreurs: any = null;
  enCours = false;

  constructor() {
    this.ecriture = aUnRole(this.tokens.getUser(), ['super_admin', 'admin', 'admin_finances']);
  }

  ngOnInit(): void {
    if (this.route.snapshot.queryParamMap.get('onglet') === 'rubriques') this.onglet = 'rubriques';
    this.charger();
  }

  charger(): void {
    this.service.moyensTransport().subscribe(m => this.moyens = m);
    this.service.rubriquesFrais().subscribe(r => { this.rubriques = r; this._choix = undefined; });
  }

  private moyenVide(): MoyenTransport {
    return { libelle: '', mode_calcul: 'tarif_ville', missions: 'locale', infos_vehicule: false, rattachees: [], actif: true, ordre: 100 };
  }
  private rubriqueVide(): RubriqueFrais {
    return { libelle: '', mode_montant: 'saisi', missions: 'toutes', classement_note: 'divers', ajustable: false, rattachees: [], actif: true, ordre: 100 };
  }

  // Mémoïsé pour ng-select (même référence tant que la fiche ne change pas)
  private _choix?: { cle: string; v: RubriqueFrais[] };
  get rubriquesRattachables(): RubriqueFrais[] {
    const exclue = this.onglet === 'rubriques' ? this.ficheRubrique.id ?? 0 : 0;
    const cle = `${this.rubriques.length}|${exclue}`;
    if (this._choix?.cle !== cle) this._choix = { cle, v: this.rubriques.filter(r => r.id !== exclue) };
    return this._choix.v;
  }

  libelle(liste: { code: string; libelle: string }[], code: string): string { return liste.find(x => x.code === code)?.libelle ?? code; }

  // ── Export de l'onglet affiché ──
  get titreExport(): string { return this.onglet === 'moyens' ? 'Moyens de transport' : 'Rubriques de frais'; }
  get lignesExport(): any[] {
    return this.onglet === 'moyens'
      ? this.moyens.map(m => ({ ...m, rattachees_txt: (m.rattachees_libelles ?? []).join(', ') }))
      : this.rubriques.map(r => ({ ...r, rattachees_txt: (r.rattachees_libelles ?? []).join(', '),
                                   tarif_txt: r.tarif ? `${r.tarif.montant} ${r.tarif.devise}` : '' }));
  }
  get colonnesExport(): ColonneExport[] {
    const communes: ColonneExport[] = [{ libelle: 'Missions', champ: 'missions_libelle' },
      { libelle: 'Ajoute automatiquement', champ: 'rattachees_txt' }, { libelle: 'Actif', champ: 'actif', format: 'oui_non' }];
    return this.onglet === 'moyens'
      ? [{ libelle: 'Moyen de transport', champ: 'libelle' }, { libelle: 'Calcul', champ: 'mode_calcul_libelle' },
         { libelle: 'Infos véhicule', champ: 'infos_vehicule', format: 'oui_non' }, ...communes]
      : [{ libelle: 'Rubrique', champ: 'libelle' }, { libelle: 'Montant', champ: 'mode_montant_libelle' },
         { libelle: 'Forfait en vigueur', champ: 'tarif_txt' }, { libelle: 'Note de frais', champ: 'classement_note_libelle' }, ...communes];
  }

  nouveau(objet?: MoyenTransport | RubriqueFrais): void {
    this.erreurs = null;
    if (this.onglet === 'moyens') this.ficheMoyen = objet ? { ...(objet as MoyenTransport), rattachees: [...objet.rattachees] } : this.moyenVide();
    else this.ficheRubrique = objet ? { ...(objet as RubriqueFrais), rattachees: [...objet.rattachees] } : this.rubriqueVide();
    this._choix = undefined;
    this.ficheModal?.show();
  }

  enregistrer(): void {
    if (this.enCours) return;
    this.enCours = true;
    this.erreurs = null;
    const requete = this.onglet === 'moyens' ? this.service.enregistrerMoyen(this.ficheMoyen)
                                              : this.service.enregistrerRubrique(this.ficheRubrique);
    (requete as any).subscribe({
      next: () => { this.enCours = false; this.ficheModal?.hide(); this.toast.success('Enregistré.'); this.charger(); },
      error: (e: any) => { this.enCours = false; this.erreurs = e?.champs ?? null; this.toast.error(messageErreur(e, 'Vérifiez la saisie.')); },
    });
  }

  supprimer(o: MoyenTransport | RubriqueFrais): void {
    if (!confirm(`Supprimer « ${o.libelle} » ? (impossible s'il est déjà utilisé : désactivez-le alors)`)) return;
    const req = this.onglet === 'moyens' ? this.service.supprimerMoyen(o.id!) : this.service.supprimerRubrique(o.id!);
    req.subscribe({ next: () => { this.toast.success('Supprimé.'); this.charger(); }, error: e => this.toast.error(messageErreur(e)) });
  }

  erreur(cle: string): string | null {
    const e = this.erreurs?.[cle];
    return e ? (Array.isArray(e) ? e.join(' ') : String(e)) : null;
  }
}
