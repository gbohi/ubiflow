import { NgModule } from '@angular/core';
import { CanActivateFn, Router, RouterModule, Routes } from '@angular/router';
import { inject } from '@angular/core';
import { catchError, map, of } from 'rxjs';
import { AbsencesService } from 'src/app/core/services/absences/absences.service';

import { MesDemandesComponent } from './mes-demandes/mes-demandes.component';
import { NouvelleDemandeComponent } from './nouvelle-demande/nouvelle-demande.component';
import { DemandeDetailComponent } from './demande-detail/demande-detail.component';
import { AValiderComponent } from './a-valider/a-valider.component';
import { DelegationsComponent } from './delegations/delegations.component';
import { APayerComponent } from './a-payer/a-payer.component';
import { ReversementsComponent } from './reversements/reversements.component';
import { CloturesComponent } from './clotures/clotures.component';
import { PreferencesComponent } from './preferences/preferences.component';
import { MesAbsencesComponent } from './absences/mes-absences.component';
import { CalendrierAbsencesComponent } from './absences/calendrier-absences.component';
import { ConstaterAbsenceComponent } from './absences/constater-absence.component';
import { SuiviRhComponent } from './absences/suivi-rh.component';
import { RecapAbsencesComponent } from './absences/recap-absences.component';
import { ROLES_RH } from 'src/app/core/helpers/roles';
import { RoleGuard } from 'src/app/core/guards/role.guard';
import { ROLES_TRESORERIE } from 'src/app/core/services/tresorerie/tresorerie.service';

/** Pages du module Absences : inaccessibles (retour à l'accueil) quand le module est désactivé */
const moduleAbsences: CanActivateFn = () => {
  const router = inject(Router);
  return inject(AbsencesService).referentiel().pipe(
    map(r => r.module_actif ? true : router.createUrlTree(['/'])),
    catchError(() => of(true)),
  );
};

// Module monté à la racine des pages (voir pages-routing) : adresses /demandes, /validations, /delegations
const routes: Routes = [
  { path: 'demandes', component: MesDemandesComponent, title: 'Mes demandes | UbiFlow' },
  { path: 'demandes/nouvelle', component: NouvelleDemandeComponent, title: 'Nouvelle demande | UbiFlow' },
  { path: 'demandes/:id', component: DemandeDetailComponent, title: 'Demande | UbiFlow' },
  { path: 'absences', component: MesAbsencesComponent, canActivate: [moduleAbsences], title: 'Mes absences | UbiFlow' },
  { path: 'absences/calendrier', component: CalendrierAbsencesComponent, canActivate: [moduleAbsences], title: 'Calendrier des absences | UbiFlow' },
  { path: 'absences/par-salarie', component: RecapAbsencesComponent, canActivate: [moduleAbsences],
    title: 'Absences par salarié | UbiFlow' },
  { path: 'absences/constater', component: ConstaterAbsenceComponent, canActivate: [moduleAbsences], title: 'Constater une absence | UbiFlow' },
  { path: 'absences/suivi', component: SuiviRhComponent, canActivate: [moduleAbsences, RoleGuard], data: { roles: ROLES_RH },
    title: 'Suivi des absences | UbiFlow' },
  { path: 'validations', component: AValiderComponent, title: 'À valider | UbiFlow' },
  { path: 'notifications/preferences', component: PreferencesComponent, title: 'Préférences de notification | UbiFlow' },
  { path: 'delegations', component: DelegationsComponent, title: 'Délégations | UbiFlow' },
  { path: 'tresorerie/a-payer', component: APayerComponent, canActivate: [RoleGuard], data: { roles: ROLES_TRESORERIE },
    title: 'À payer | UbiFlow' },
  { path: 'tresorerie/clotures', component: CloturesComponent, canActivate: [RoleGuard],
    data: { roles: [...ROLES_TRESORERIE, 'controleur'] }, title: 'Clôtures à contrôler | UbiFlow' },
  { path: 'tresorerie/reversements', component: ReversementsComponent, canActivate: [RoleGuard],
    data: { roles: ROLES_TRESORERIE }, title: 'Reversements | UbiFlow' },
];

@NgModule({
  imports: [RouterModule.forChild(routes)],
  exports: [RouterModule],
})
export class DemandesRoutingModule {}
