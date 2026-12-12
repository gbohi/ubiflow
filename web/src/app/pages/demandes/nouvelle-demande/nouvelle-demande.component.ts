// src/app/pages/demandes/nouvelle-demande/nouvelle-demande.component.ts
//
// Nouvelle demande : choix du type, saisie, pièces jointes, enregistrement en
// brouillon ou soumission. Les pièces sont envoyées juste après la création du
// brouillon, avant la soumission (les pièces obligatoires sont ainsi présentes).

import { Component, OnInit, inject } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { ActivatedRoute, Router } from '@angular/router';
import { ToastrService } from 'ngx-toastr';
import { DemandesService, ExigencePiece, TypeDemande, TypePiece, iconeType, teinteType } from 'src/app/core/services/demandes/demandes.service';
import { messageErreur } from 'src/app/core/services/organisation/organisation.service';
import { ContenuDemande } from '../champs-demande/champs-demande.component';
import { TokenStorageService } from 'src/app/core/services/token-storage.service';
import { ARegulariser, AbsencesService, TypeAbsence } from 'src/app/core/services/absences/absences.service';

@Component({
  selector: 'app-nouvelle-demande',
  templateUrl: './nouvelle-demande.component.html',
})
export class NouvelleDemandeComponent implements OnInit {
  private readonly service = inject(DemandesService);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly toast = inject(ToastrService);
  private readonly tokens = inject(TokenStorageService);

  readonly icone = iconeType;
  readonly teinte = teinteType;
  types: TypeDemande[] = [];
  type: TypeDemande | null = null;
  contenu: ContenuDemande = { objet: '', montant_demande: null, devise: 'XOF', donnees: {} };
  mission: Record<string, any> = {};
  absence: Record<string, any> = {};
  typeAbsence: TypeAbsence | null = null;
  /** Absence constatée que la demande régularise (lien « Régulariser » de Mes absences) */
  regularisation: ARegulariser | null = null;
  /** Catégories d'absence ouvertes à la demande (une catégorie de seuls constats n'est pas proposée) */
  private categoriesDemandables: Set<number> | null = null;
  private readonly absences = inject(AbsencesService);
  /** Demande à laquelle rattacher la nouvelle (frais complémentaires, annulation) */
  parents: any[] = [];
  parent: number | null = null;
  private parentDemande: number | null = null;
  erreurs: any = null;
  enCours = false;
  chargement = true;

  // ── Demande initiée pour autrui (N+1 pour son équipe, DG et DAF pour tous) ──
  collaborateurs: { id: number; nom: string; matricule: string }[] = [];
  pourAutrui = false;
  beneficiaires: number[] = [];
  porteurFrais: number | null = null;
  private moi: number | null = null;

  // ── Pièces jointes choisies avant la création (envoyées après l'enregistrement) ──
  readonly formats = '.pdf,.jpg,.jpeg,.png,.webp,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.odt,.ods';
  typesPieces: TypePiece[] = [];
  pieces: { fichier: File; type_piece: number | null }[] = [];
  typeAutre: number | null = null;

  ngOnInit(): void {
    this.service.typesPieces().subscribe({ next: t => this.typesPieces = t.filter(x => x.actif), error: () => {} });
    this.service.beneficiaires().subscribe({ next: b => {
      const u = this.tokens.getUser();
      this.moi = u?.id ?? null;
      // L'initiateur peut s'inclure dans un groupe
      this.collaborateurs = b.collaborateurs.length && this.moi
        ? [{ id: this.moi, nom: `${u.prenom ?? ''} ${u.nom ?? ''}`.trim() + ' (moi)', matricule: u.username ?? '' }, ...b.collaborateurs]
        : [];
    }, error: () => {} });
    this.absences.categories(true).subscribe({
      next: c => this.categoriesDemandables = new Set(c.filter(x => (x.nombre_types_demande ?? 1) > 0).map(x => x.id!)),
      error: () => {},
    });
    this.service.types().subscribe({
      next: t => {
        this.types = t.filter(x => x.circuit_publie);
        this.chargement = false;
        const q = this.route.snapshot.queryParamMap;
        const id = Number(q.get('type'));
        this.parentDemande = Number(q.get('parent')) || null;
        const choisi = this.types.find(x => x.id === id || (!!q.get('code') && x.code === q.get('code')))
          ?? (this.types.length === 1 ? this.types[0] : null);
        if (choisi) this.choisir(choisi);
        const reg = Number(q.get('regularise'));
        if (reg) this.absences.aRegulariser().subscribe(r => {
          this.regularisation = r.find(x => x.id === reg) ?? null;
          if (!this.regularisation) this.toast.warning("Cette absence constatée n'est plus régularisable.");
          else if (this.estAbsence) this.absence = this.saisieRegularisation();
        });
      },
      error: e => { this.chargement = false; this.toast.error(messageErreur(e)); },
    });
  }

  /** Changement de type depuis le formulaire (la saisie propre à l'ancien type est abandonnée) */
  changerType(id: number): void {
    const t = this.types.find(x => x.id === id);
    if (t && t.id !== this.type?.id) {
      const objet = this.contenu.objet;
      this.choisir(t);
      this.contenu.objet = objet;
    }
  }

  choisir(t: TypeDemande): void {
    this.type = t;
    this.erreurs = null;
    this.contenu = { objet: '', montant_demande: null, devise: 'XOF', donnees: {} };
    this.objetAuto = '';
    this.mission = {};
    this.absence = t.famille === 'absence' ? this.saisieRegularisation() : {};
    this.typeAbsence = null;
    this.parents = [];
    this.parent = null;
    if (this.avecParent) {
      this.service.parentsPossibles(t.id!).subscribe(p => {
        this.parents = p;
        this.parent = p.find(x => x.id === this.parentDemande)?.id ?? (p.length === 1 ? p[0].id : null);
        this.objetDepuisParent();
      });
    }
  }

  /** Exemple du champ Objet, selon le type */
  get exempleObjet(): string {
    return ({
      MLO: "Ex. : Audit de l'agence de Bouaké", MHP: 'Ex. : Séminaire régional à Dakar',
      FRC: 'Ex. : Déjeuner avec la direction de la société X', PAI: 'Ex. : Facture de maintenance des climatiseurs',
      RMB: 'Ex. : Taxi aéroport au retour de mission', FCM: 'Ex. : Prolongation de la mission de 2 jours',
      ANN: 'Ex. : Mission reportée par le client',
    } as Record<string, string>)[this.type?.code ?? ''] ?? 'Résumez la demande en quelques mots';
  }

  private objetAuto = '';

  /** Annulation, frais complémentaires : objet proposé d'après la demande choisie (modifiable) */
  objetDepuisParent(): void {
    const p = this.parents.find(x => x.id === this.parent);
    if (!p || (this.contenu.objet && this.contenu.objet !== this.objetAuto)) return;
    const prefixe = this.type?.code === 'ANN' ? 'Annulation' : this.type?.code === 'FCM' ? 'Frais complémentaires' : '';
    if (!prefixe) return;
    this.objetAuto = `${prefixe} — ${p.objet}`.slice(0, 255);
    this.contenu.objet = this.objetAuto;
  }

  get piecesSoumission(): ExigencePiece[] {
    const exigees = (this.type?.exigences ?? []).filter(e => e.moment === 'soumission');
    const p = this.pieceAbsence;
    return p && !exigees.some(e => e.type_piece === p.type_piece) ? [...exigees, p] : exigees;
  }

  /** Justificatif à joindre à la demande, selon les règles du type d'absence choisi */
  private _pieceAbsence?: { cle: string; v: ExigencePiece | null };
  get pieceAbsence(): ExigencePiece | null {
    const t = this.typeAbsence;
    const cle = t ? `${t.id}|${t.justificatif}|${t.moment_justificatif}|${t.type_piece}` : '';
    if (this._pieceAbsence?.cle !== cle) {
      this._pieceAbsence = { cle, v: t && t.justificatif !== 'aucun' && t.moment_justificatif === 'avant' && t.type_piece
        ? { id: -1, type_demande: this.type!.id!, type_piece: t.type_piece, type_piece_libelle: t.type_piece_libelle,
            moment: 'soumission', etape_code: '', obligatoire: t.justificatif === 'obligatoire' } : null };
    }
    return this._pieceAbsence.v;
  }

  get estAbsence(): boolean { return this.type?.famille === 'absence'; }
  /** Bénéficiaire unique d'une demande pour autrui : ses règles et son solde dans l'aperçu */
  get demandeurAbsence(): number | null { return this.pourAutrui && this.beneficiaires.length === 1 ? this.beneficiaires[0] : null; }

  /** L'objet suit le type d'absence tant qu'il n'a pas été modifié (catégorie seule si le type est confidentiel) */
  changerTypeAbsence(t: TypeAbsence | null): void {
    this.typeAbsence = t;
    if (this.contenu.objet && this.contenu.objet !== this.objetAuto) return;
    this.objetAuto = t ? (t.confidentiel ? this.type?.libelle ?? '' : t.libelle) : '';
    this.contenu.objet = this.objetAuto;
  }

  /** Données propres à la famille du type (mission, absence) */
  private get specifiques(): Record<string, any> {
    return this.estMission ? { mission: this.mission } : this.estAbsence ? { absence: this.absence } : {};
  }

  /** Cartes du choix du type : demandes, puis catégories d'absence */
  get typesDemandes(): TypeDemande[] { return this.types.filter(t => t.famille !== 'absence'); }
  get typesAbsences(): TypeDemande[] {
    return this.types.filter(t => t.famille === 'absence' && (!this.categoriesDemandables || this.categoriesDemandables.has(t.id!)));
  }

  /** Saisie initiale d'une régularisation : dates du constat et lien vers lui */
  private saisieRegularisation(): Record<string, any> {
    const r = this.regularisation;
    return r ? { regularise: r.id, debut: r.debut, fin: r.fin } : {};
  }
  abandonnerRegularisation(): void {
    this.regularisation = null;
    delete this.absence['regularise'];
  }
  get piecesPlusTard() { return (this.type?.exigences ?? []).filter(e => e.moment !== 'soumission'); }

  momentPiece(e: { moment: string; etape_code?: string }): string {
    return ({ cloture: 'à la clôture de la mission', paiement: 'fournie par la comptabilité au paiement',
              etape: 'demandée pendant la validation' } as Record<string, string>)[e.moment] ?? e.moment;
  }

  /** Ajoute les fichiers choisis (pour une pièce attendue ou une autre pièce) ; formats refusés signalés */
  choisirFichiers(evt: Event, typePiece: number | null): void {
    const champ = evt.target as HTMLInputElement;
    const extensions = this.formats.split(',');
    for (const fichier of Array.from(champ.files ?? [])) {
      const ext = '.' + (fichier.name.split('.').pop() ?? '').toLowerCase();
      if (!extensions.includes(ext)) { this.toast.warning(`${fichier.name} : format non accepté (PDF, images, documents Office).`); continue; }
      this.pieces.push({ fichier, type_piece: typePiece });
    }
    champ.value = '';
  }
  retirerPiece(p: { fichier: File; type_piece: number | null }): void { this.pieces = this.pieces.filter(x => x !== p); }
  piecesDe(e: ExigencePiece) { return this.pieces.filter(p => p.type_piece === e.type_piece); }
  get autresPieces() {
    const attendues = this.piecesSoumission.map(e => e.type_piece);
    return this.pieces.filter(p => !attendues.includes(p.type_piece as number));
  }
  libelleTypePiece(id: number | null): string { return this.typesPieces.find(t => t.id === id)?.libelle ?? 'Sans type'; }
  taille(octets: number): string {
    return octets >= 1048576 ? `${(octets / 1048576).toFixed(1).replace('.', ',')} Mo` : `${Math.max(1, Math.round(octets / 1024))} Ko`;
  }
  /** Pièces obligatoires à la soumission qui n'ont pas encore de fichier */
  get piecesManquantes(): ExigencePiece[] { return this.piecesSoumission.filter(e => e.obligatoire && !this.piecesDe(e).length); }

  /** Envoie les pièces choisies sur une demande ; renvoie le message d'erreur de la première qui échoue */
  private async joindre(id: number): Promise<string | null> {
    for (const p of this.pieces) {
      try {
        await firstValueFrom(this.service.ajouterDocument(id, p.fichier, p.type_piece));
      } catch (e) {
        return `${p.fichier.name} : ${messageErreur(e)}`;
      }
    }
    return null;
  }

  get avecParent(): boolean { return !!this.type?.parametres?.['parent']; }

  libelleParent(p: any): string {
    const montant = p.montant_approuve ? ` — ${Number(p.montant_approuve).toLocaleString('fr-FR').replace(/[\u202f\s]/g, '\u00a0')} ${p.devise}` : '';
    return `${p.reference} · ${p.type_libelle} · ${p.objet}${montant}`;
  }

  get estMission(): boolean { return this.type?.famille === 'mission'; }
  get typeMission(): 'locale' | 'hors_pays' { return this.type?.parametres?.['type_mission'] ?? 'locale'; }

  get groupe(): boolean { return this.pourAutrui && this.beneficiaires.length > 1; }
  get porteursPossibles() { return this.collaborateurs.filter(c => this.beneficiaires.includes(c.id)); }
  rechercheCollaborateur = (t: string, c: { nom: string; matricule: string }) =>
    `${c.nom} ${c.matricule}`.toLowerCase().includes(t.toLowerCase());

  changerBeneficiaires(): void {
    if (!this.beneficiaires.includes(this.porteurFrais ?? -1)) this.porteurFrais = this.beneficiaires[0] ?? null;
  }

  /** Une demande par collaborateur choisi (liées par un groupe si plusieurs) */
  private enregistrerPourAutrui(soumettre: boolean): void {
    if (!this.type) return;
    if (!this.beneficiaires.length) { this.toast.warning('Choisissez au moins un collaborateur.'); return; }
    const n = this.beneficiaires.length;
    if (soumettre && !this.confirmerPieces()) return;
    if (soumettre && !confirm(`Soumettre ${n > 1 ? `les ${n} demandes` : 'la demande'} pour validation ? Votre étape du circuit sera validée automatiquement.`)) return;
    this.enCours = true;
    this.erreurs = null;
    // Avec des pièces : création en brouillon, envoi des pièces sur chaque demande, puis soumission
    const avecPieces = this.pieces.length > 0;
    this.service.creerPourAutrui({
      type_demande: this.type.id!, objet: this.contenu.objet, montant_demande: this.contenu.montant_demande,
      donnees: this.contenu.donnees, ...this.specifiques,
      beneficiaires: this.beneficiaires, porteur_frais: this.groupe && this.estMission ? this.porteurFrais : null,
      soumettre: soumettre && !avecPieces,
    }).subscribe({
      next: async r => {
        if (avecPieces) {
          for (const d of r.demandes) {
            const echec = await this.joindre(d.id);
            if (echec) { d.erreur = `pièce non jointe (${echec})`; continue; }
            if (soumettre) {
              try {
                const s = await firstValueFrom(this.service.soumettre(d.id));
                d.reference = s.reference ?? null;
              } catch (e: any) { d.erreur = e?.champs ?? messageErreur(e); }
            }
          }
        }
        this.enCours = false;
        const echecs = r.demandes.filter(d => d.erreur);
        for (const d of echecs) {
          const e = d.erreur; const texte = typeof e === 'string' ? e : (e?.circuit ?? e?.calcul ?? e?.detail ?? JSON.stringify(e));
          this.toast.warning(`${d.demandeur_nom} : ${Array.isArray(texte) ? texte.join(' ') : texte} (enregistrée en brouillon)`, '', { timeOut: 10000 });
        }
        const ok = r.demandes.length - echecs.length;
        this.toast.success(soumettre ? `${ok} demande(s) soumise(s) sur ${r.demandes.length}.` : `${r.demandes.length} brouillon(s) enregistré(s).`);
        if (r.demandes.length === 1) this.router.navigate(['/demandes', r.demandes[0].id]);
        else this.router.navigate(['/demandes'], { queryParams: { vue: 'initiees' } });
      },
      error: e => { this.enCours = false; this.erreurs = e?.champs ?? null; this.toast.error(messageErreur(e, 'Vérifiez les informations saisies.')); },
    });
  }

  /** Pièce obligatoire manquante : on prévient avant de soumettre (le serveur la refuserait) */
  private confirmerPieces(): boolean {
    const m = this.piecesManquantes;
    if (!m.length) return true;
    this.toast.warning(`Pièce obligatoire à joindre avant de soumettre : ${m.map(e => e.type_piece_libelle).join(', ')}.`, '', { timeOut: 8000 });
    return false;
  }

  /** Crée le brouillon, joint les pièces choisies ; avec soumettre=true, le soumet aussitôt. */
  enregistrer(soumettre = false): void {
    if (!this.type || this.enCours) return;
    if (this.pourAutrui) { this.enregistrerPourAutrui(soumettre); return; }
    if (soumettre && !this.confirmerPieces()) return;
    if (soumettre && !confirm('Soumettre la demande pour validation ? Elle ne sera plus modifiable, sauf retour pour correction.')) return;
    this.enCours = true;
    this.erreurs = null;
    this.service.creer({ type_demande: this.type.id!, objet: this.contenu.objet, montant_demande: this.contenu.montant_demande,
                         donnees: this.contenu.donnees, ...this.specifiques,
                         ...(this.avecParent ? { demande_parent: this.parent } : {}) }).subscribe({
      next: async d => {
        const echec = this.pieces.length ? await this.joindre(d.id) : null;
        if (echec) {
          // Le brouillon existe : on l'ouvre pour rejoindre la pièce refusée
          this.toast.error(`Pièce non jointe — ${echec}`, '', { timeOut: 10000 });
          this.toast.info('La demande est enregistrée en brouillon : joignez la pièce depuis sa fiche.');
          this.router.navigate(['/demandes', d.id]);
          return;
        }
        if (!soumettre) {
          this.toast.success('Brouillon enregistré.');
          this.router.navigate(['/demandes', d.id]);
          return;
        }
        this.service.soumettre(d.id).subscribe({
          next: s => {
            this.toast.success(`Demande ${s.reference} soumise.`);
            this.router.navigate(['/demandes', d.id]);
          },
          error: e => {
            // Le brouillon existe : on l'ouvre pour corriger ce qui bloque
            const circuit = e?.champs?.circuit;
            this.toast.error(Array.isArray(circuit) ? circuit.join(' ') : messageErreur(e, 'Vérifiez les informations saisies.'));
            this.toast.info('La demande est enregistrée en brouillon.');
            this.router.navigate(['/demandes', d.id]);
          },
        });
      },
      error: e => {
        this.enCours = false;
        this.erreurs = e?.champs ?? null;
        this.toast.error(messageErreur(e, 'Vérifiez les informations saisies.'));
      },
    });
  }
}
