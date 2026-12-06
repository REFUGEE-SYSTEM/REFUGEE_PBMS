from odoo import http
from odoo.http import request

from ..models.process_monitoring_helper import assert_no_pii_in_payload


class ProcessMonitoringController(http.Controller):
    @http.route("/pbms/monitoring/<int:wizard_id>", type="json", auth="user", methods=["POST"])
    def get_monitoring_data(self, wizard_id: int, force_refresh: bool = False):
        wiz = request.env["g2p.bgtask.summary.wizard"].browse(wizard_id)
        wiz.check_access_rights("read")
        wiz.check_access_rule("read")
        if not wiz.exists():
            return {"error": "Cycle summary not found"}
        payload = wiz.get_monitoring_payload(force_refresh=bool(force_refresh))
        assert_no_pii_in_payload(payload)
        return payload
