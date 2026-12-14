import { MenuItem } from "./menu.model";

import { GESTIONNAIRES, ROLES_RH, ROLES_STATISTIQUES } from "../../core/helpers/roles";

const ADMIN_WORKFLOW = ['super_admin', 'admin', 'admin_workflow'];
const JOURNAL = ['super_admin', 'admin', 'controleur'];
const TRESORERIE = ['super_admin', 'admin', 'comptable', 'admin_finances'];
const FINANCES = ['super_admin', 'admin', 'admin_finances', 'comptable', 'controleur'];


export const MENU: MenuItem[] = [
    { id: 1, label: 'MENUITEMS.MENU.TEXT', isTitle: true },
    { id: 2, label: 'MENUITEMS.ACCUEIL.TEXT', icon: 'ri-home-4-line', link: '/' },
    { id: 9, label: 'Tableaux de bord', icon: 'ri-dashboard-3-line', link: '/tableaux-de-bord' },
    { id: 8, label: 'Statistiques', icon: 'ri-pie-chart-2-line', link: '/statistiques', roles: ROLES_STATISTIQUES },
    { id: 10, label: 'Mes demandes', icon: 'ri-file-list-3-line', link: '/demandes', actifSur: ['/demandes'] },
    { id: 11, label: 'Nouvelle demande', icon: 'ri-add-circle-line', link: '/demandes/nouvelle' },
    { id: 12, label: 'À valider', icon: 'ri-checkbox-multiple-line', link: '/validations' },
    { id: 13, label: 'Délégations', icon: 'ri-user-shared-line', link: '/delegations' },
    { id: 40, module: 'absences', label: 'Absences', isTitle: true },
    { id: 41, module: 'absences', label: 'Mes absences', icon: 'ri-calendar-check-line', link: '/absences' },
    { id: 42, module: 'absences', label: 'Calendrier des absences', icon: 'ri-calendar-2-line', link: '/absences/calendrier' },
    { id: 44, module: 'absences', label: 'Jours d\'absence', icon: 'ri-list-unordered', link: '/absences/par-salarie' },
    { id: 43, module: 'absences', label: 'Suivi des absences', icon: 'ri-user-settings-line', link: '/absences/suivi', roles: ROLES_RH },
    { id: 15, label: 'Trésorerie', isTitle: true, roles: TRESORERIE },
    { id: 16, label: 'À payer', icon: 'ri-wallet-3-line', link: '/tresorerie/a-payer', roles: TRESORERIE },
    { id: 18, label: 'Clôtures à contrôler', icon: 'ri-task-line', link: '/tresorerie/clotures', roles: [...TRESORERIE, 'controleur'] },
    { id: 17, label: 'Reversements', icon: 'ri-arrow-go-back-line', link: '/tresorerie/reversements', roles: TRESORERIE },
    { id: 20, label: 'Administration', isTitle: true, roles: [...new Set([...GESTIONNAIRES, ...ADMIN_WORKFLOW, ...JOURNAL, ...FINANCES, ...ROLES_RH])] },
    { id: 21, label: 'Types de demande', icon: 'ri-file-settings-line', link: '/parametres/types-demande', roles: ADMIN_WORKFLOW },
    { id: 22, label: 'Circuits de validation', icon: 'ri-git-merge-line', link: '/parametres/workflows', actifSur: ['/parametres/workflows'], roles: ADMIN_WORKFLOW },
    { id: 24, label: 'Barèmes', icon: 'ri-scales-3-line', link: '/parametres/baremes', roles: FINANCES },
    { id: 25, label: 'Lieux et distances', icon: 'ri-map-pin-line', link: '/parametres/lieux', roles: FINANCES },
    { id: 29, label: 'Transport et frais', icon: 'ri-bus-line', link: '/parametres/transport-frais', roles: FINANCES },
    { id: 30, label: 'Absences', icon: 'ri-calendar-event-line', link: '/parametres/absences', roles: ROLES_RH },
    // Les administrateurs y accèdent par « Paramètres » ; l'administrateur finances n'a que cette page
    { id: 26, label: 'Société', icon: 'ri-building-line', link: '/parametres/societe', roles: ['admin_finances'], sansRoles: GESTIONNAIRES },
    { id: 23, label: "Journal d'activité", icon: 'ri-history-line', link: '/parametres/journal', roles: JOURNAL },
    {
        // Accueil des paramètres : cartes par thème, filtrées selon le rôle
        id: 175,
        label: 'MENUITEMS.PARAMETRES.TEXT',
        icon: 'ri-settings-3-line',
        link: '/parametres/accueil',
        actifSur: ['/parametres'],
        roles: GESTIONNAIRES
    },
]
