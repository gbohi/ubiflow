// src/app/pages/demandes/nouvelle-demande/nouvelle-demande.component.ts
//
// Nouvelle demande : choix du type, saisie, enregistrement en brouillon
// (la soumission se fait depuis la fiche, après vérification du circuit).

import { Component, OnInit, inject } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { ToastrService } from 'ngx-toastr';
import { DemandesService, TypeDemande, iconeType, teinteType } from 'src/app/core/services/demandes/demandes.service';
import { messageErreur } from 'src/app/core/services/organisation/organisation.service';
import { ContenuDemande } from '../champs-demande/champs-demande.component';
import { TokenStorageService } from 'src/app/core/services/token-storage.service';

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

  ngOnInit(): void {
    this.service.beneficiaires().subscribe({ next: b => {
      const u = this.tokens.getUser();
      this.moi = u?.id ?? null;
      // L'initiateur peut s'inclure dans un groupe
      this.collaborateurs = b.collaborateurs.length && this.moi
        ? [{ id: this.moi, nom: `${u.prenom ?? ''} ${u.nom ?? ''}`.trim() + ' (moi)', matricule: u.username ?? '' }, ...b.collaborateurs]
        : [];
    }, error: () => {} });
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

  get piecesSoumission() { return (this.type?.exigences ?? []).filter(e => e.moment === 'soumission'); }
  get piecesPlusTard() { return (this.type?.exigences ?? []).filter(e => e.moment !== 'soumission'); }

  momentPiece(e: { moment: string; etape_code?: string }): string {
    return ({ cloture: 'à la clôture de la mission', paiement: 'fournie par la comptabilité au paiement',
              etape: 'demandée pendant la validation' } as Record<string, string>)[e.moment] ?? e.moment;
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
    if (soumettre && !confirm(`Soumettre ${n > 1 ? `les ${n} demandes` : 'la demande'} pour validation ? Votre étape du circuit sera validée automatiquement.`)) return;
    this.enCours = true;
    this.erreurs = null;
    this.service.creerPourAutrui({
      type_demande: this.type.id!, objet: this.contenu.objet, montant_demande: this.contenu.montant_demande,
      donnees: this.contenu.donnees, ...(this.estMission ? { mission: this.mission } : {}),
      beneficiaires: this.beneficiaires, porteur_frais: this.groupe && this.estMission ? this.porteurFrais : null, soumettre,
    }).subscribe({
      next: r => {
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

  /** Crée le brouillon ; avec soumettre=true, le soumet aussitôt. */
  enregistrer(soumettre = false): void {
    if (!this.type || this.enCours) return;
    if (this.pourAutrui) { this.enregistrerPourAutrui(soumettre); return; }
    if (soumettre && !confirm('Soumettre la demande pour validation ? Elle ne sera plus modifiable, sauf retour pour correction.')) return;
    this.enCours = true;
    this.erreurs = null;
    this.service.creer({ type_demande: this.type.id!, objet: this.contenu.objet, montant_demande: this.contenu.montant_demande,
                         donnees: this.contenu.donnees, ...(this.estMission ? { mission: this.mission } : {}),
                         ...(this.avecParent ? { demande_parent: this.parent } : {}) }).subscribe({
      next: d => {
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
