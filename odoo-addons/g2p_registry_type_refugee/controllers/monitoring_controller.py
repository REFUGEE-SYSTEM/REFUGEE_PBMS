from odoo import http
from odoo.http import request

from ..models.final_report_helper import assert_final_report_clean, render_final_report_html
from ..models.process_monitoring_helper import assert_no_pii_in_payload

_PDF_FOOTER_HTML = (
    "<!doctype html><html><body style='font-size:10px;color:#64748b;text-align:right;"
    "font-family:Arial,Helvetica,sans-serif;margin:0;padding:0 14mm;'>"
    "Page <span class='page'></span> of <span class='topage'></span>"
    "<script>"
    "var v={};var p=document.location.search.substring(1).split('&');"
    "for(var i=0;i<p.length;i++){var q=p[i].split('=',2);v[q[0]]=decodeURIComponent(q[1]||'');}"
    "var a=document.getElementsByClassName('page');for(var j=0;j<a.length;j++)a[j].textContent=v.page||'1';"
    "var b=document.getElementsByClassName('topage');for(var k=0;k<b.length;k++)b[k].textContent=v.topage||'1';"
    "</script></body></html>"
)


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

    def _load_final_report(self, wizard_id: int):
        wiz = request.env["g2p.bgtask.summary.wizard"].browse(wizard_id)
        wiz.check_access_rights("read")
        wiz.check_access_rule("read")
        if not wiz.exists():
            return None
        return wiz.get_final_report_payload(force_refresh=False)

    @http.route("/pbms/final-report/<int:wizard_id>", type="http", auth="user", methods=["GET"])
    def view_final_report_html(self, wizard_id: int, **kwargs):
        payload = self._load_final_report(wizard_id)
        if not payload:
            return request.not_found()
        html_doc = render_final_report_html(payload, include_toolbar=True)
        assert_final_report_clean(payload, html_doc)
        return request.make_response(
            html_doc,
            headers=[("Content-Type", "text/html; charset=utf-8")],
        )

    @http.route("/pbms/final-report/<int:wizard_id>/pdf", type="http", auth="user", methods=["GET"])
    def download_final_report_pdf(self, wizard_id: int, **kwargs):
        payload = self._load_final_report(wizard_id)
        if not payload:
            return request.not_found()
        html_doc = render_final_report_html(payload, include_toolbar=False)
        assert_final_report_clean(payload, html_doc)
        pdf_bytes = request.env["ir.actions.report"]._run_wkhtmltopdf(
            [html_doc],
            footer=_PDF_FOOTER_HTML,
            specific_paperformat_args={
                "data-report-margin-top": 12,
                "data-report-margin-bottom": 16,
                "data-report-header-spacing": 5,
            },
        )
        filename = payload.get("filename") or "Final_Report.pdf"
        return request.make_response(
            pdf_bytes,
            headers=[
                ("Content-Type", "application/pdf"),
                ("Content-Disposition", f'attachment; filename="{filename}"'),
                ("Content-Length", str(len(pdf_bytes))),
            ],
        )
