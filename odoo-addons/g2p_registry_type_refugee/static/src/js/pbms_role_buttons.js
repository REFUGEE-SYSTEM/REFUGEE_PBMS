/** @odoo-module **/

import { ListController } from "@web/views/list/list_controller";
import { patch } from "@web/core/utils/patch";
import { onWillStart } from "@odoo/owl";

patch(ListController.prototype, {
    setup() {
        super.setup();
        if (this.permissions) {
            this.permissions.canCreateProgramRole = false;
            this.permissions.canCreateEnrollmentCycle = false;
            this.permissions.canCreateDisbursementCycle = false;
        }
        onWillStart(async () => {
            if (!this.permissions || !this.user) {
                return;
            }
            const [
                canEditProgram,
                isProgramAdmin,
                isSuperAdmin,
                canEditEnrolment,
                canOperateEnrolment,
                canEditDisbursement,
                canOperateDisbursement,
            ] = await Promise.all([
                this.user.hasGroup("g2p_pbms.group_program_editor"),
                this.user.hasGroup("g2p_pbms.group_program_administration"),
                this.user.hasGroup("g2p_pbms.group_program_super_administration"),
                this.user.hasGroup("g2p_pbms.group_enrolment_editor"),
                this.user.hasGroup("g2p_pbms.group_enrolment_operation"),
                this.user.hasGroup("g2p_pbms.group_disbursement_editor"),
                this.user.hasGroup("g2p_pbms.group_disbursement_operation"),
            ]);

            const canCreateProgram = Boolean(
                canEditProgram || isProgramAdmin || isSuperAdmin
            );
            this.permissions.canCreateProgramRole = canCreateProgram;
            this.permissions.canCreateProgram = canCreateProgram;
            this.permissions.canCreateEnrollmentCycle = Boolean(
                canEditEnrolment || canOperateEnrolment || isProgramAdmin || isSuperAdmin
            );
            this.permissions.canCreateDisbursementCycle = Boolean(
                canEditDisbursement || canOperateDisbursement || isProgramAdmin || isSuperAdmin
            );
        });
    },
});
