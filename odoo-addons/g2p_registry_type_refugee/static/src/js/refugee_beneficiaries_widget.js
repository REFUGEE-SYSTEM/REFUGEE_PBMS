/** @odoo-module **/

import { _t } from "@web/core/l10n/translation";
import { patch } from "@web/core/utils/patch";
import { useService } from "@web/core/utils/hooks";
import { useState } from "@odoo/owl";
import { G2PBeneficiariesComponent } from "@g2p_registry_addon/js/beneficiaries_widget";

patch(G2PBeneficiariesComponent.prototype, {
    setup() {
        super.setup();
        this.notification = useService("notification");
        this.refugeeState = useState({
            searchText: "",
            gender: "",
            legalStatus: "",
            eligibilityFilter: "all",
            selectedMap: {},
            busy: false,
            summary: { total: 0, eligible: 0, ineligible: 0, duplicates: 0 },
            filterOptions: { genders: [], legal_statuses: [] },
            validationBanner: null,
        });
    },

    _getRecordKey(record) {
        return String(record.internal_record_id || record.functional_record_id || "");
    },

    get selectedRecordIds() {
        return Object.keys(this.refugeeState.selectedMap).filter(
            (k) => this.refugeeState.selectedMap[k]
        );
    },

    get areAllPageSelected() {
        if (!this.state.records || !this.state.records.length) {
            return false;
        }
        return this.state.records.every((r) => !!this.refugeeState.selectedMap[this._getRecordKey(r)]);
    },

    isRecordSelected(record) {
        return !!this.refugeeState.selectedMap[this._getRecordKey(record)];
    },

    toggleSelectRecord(record) {
        const key = this._getRecordKey(record);
        if (!key) {
            return;
        }
        this.refugeeState.selectedMap[key] = !this.refugeeState.selectedMap[key];
    },

    toggleSelectAllOnPage() {
        const selectAll = !this.areAllPageSelected;
        for (const rec of this.state.records || []) {
            const key = this._getRecordKey(rec);
            if (key) {
                this.refugeeState.selectedMap[key] = selectAll;
            }
        }
    },

    onRefugeeSearchKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            this.searchRegistrants();
        }
    },

    async resetRefugeeFilters() {
        this.refugeeState.searchText = "";
        this.refugeeState.gender = "";
        this.refugeeState.legalStatus = "";
        this.refugeeState.eligibilityFilter = "all";
        this.refugeeState.selectedMap = {};
        this.refugeeState.validationBanner = null;
        await this.searchRegistrants();
    },

    async _fetchRecords() {
        if (this.state.target_registry !== "refugees") {
            return await super._fetchRecords();
        }
        if (!this.props.record || !this.props.record.resId) {
            return;
        }
        this.refugeeState.busy = true;
        try {
            const payload = {
                search_text: this.refugeeState.searchText,
                gender: this.refugeeState.gender,
                legal_status: this.refugeeState.legalStatus,
                eligibility_filter: this.refugeeState.eligibilityFilter,
                odoo_domain: this.getEvaluatedDomain(),
                page: this.state.page,
                page_size: this.state.pageSize || 20,
            };
            const result = await this.orm.call(
                "g2p.bgtask.summary.wizard",
                "search_enrolment_beneficiaries",
                [this.props.record.resId, payload],
                {}
            );
            this.state.records = (result && result.records) || [];
            this.state.totalCount = (result && result.total_count) || 0;
            this.state.totalPages = (result && result.total_pages) || 1;
            this.state.page = (result && result.page) || this.state.page;
            if (result && result.summary) {
                this.refugeeState.summary = result.summary;
            }
            if (result && result.filter_options) {
                this.refugeeState.filterOptions = result.filter_options;
            }
        } finally {
            this.refugeeState.busy = false;
        }
    },

    async validateSelectedEligibility() {
        if (!this.props.record || !this.props.record.resId || this.refugeeState.busy) {
            return;
        }
        const idsToCheck = this.selectedRecordIds.length
            ? this.selectedRecordIds
            : (this.state.records || []).map((r) => this._getRecordKey(r)).filter(Boolean);
        if (!idsToCheck.length) {
            this.notification.add(_t("No beneficiaries to validate on the current view."), {
                type: "warning",
            });
            return;
        }
        this.refugeeState.busy = true;
        try {
            const res = await this.orm.call(
                "g2p.bgtask.summary.wizard",
                "validate_selected_beneficiaries",
                [this.props.record.resId, idsToCheck],
                {}
            );
            this.refugeeState.validationBanner = res;
            const notifType =
                res && (res.ineligible_count > 0 || res.duplicate_count > 0) ? "warning" : "success";
            this.notification.add(
                `${_t("Validated")} ${res.checked_count}: ${res.eligible_count} ${_t("eligible")}, ${res.ineligible_count} ${_t("ineligible")}, ${res.duplicate_count} ${_t("duplicates")}`,
                { type: notifType }
            );
        } finally {
            this.refugeeState.busy = false;
        }
    },

    async exportBeneficiariesCsv() {
        if (!this.props.record || !this.props.record.resId || this.refugeeState.busy) {
            return;
        }
        this.refugeeState.busy = true;
        try {
            const payload = {
                search_text: this.refugeeState.searchText,
                gender: this.refugeeState.gender,
                legal_status: this.refugeeState.legalStatus,
                eligibility_filter: this.refugeeState.eligibilityFilter,
                odoo_domain: this.getEvaluatedDomain(),
                selected_ids: this.selectedRecordIds,
            };
            const res = await this.orm.call(
                "g2p.bgtask.summary.wizard",
                "export_enrolment_beneficiaries_csv",
                [this.props.record.resId, payload],
                {}
            );
            if (!res || !res.csv_content) {
                this.notification.add(_t("No beneficiary records matched export criteria."), {
                    type: "warning",
                });
                return;
            }
            const blob = new Blob([res.csv_content], { type: "text/csv;charset=utf-8;" });
            const url = URL.createObjectURL(blob);
            const anchor = document.createElement("a");
            anchor.setAttribute("href", url);
            anchor.setAttribute("download", res.filename || "refugee_beneficiaries.csv");
            document.body.appendChild(anchor);
            anchor.click();
            document.body.removeChild(anchor);
            URL.revokeObjectURL(url);
            this.notification.add(
                `${_t("Exported")} ${res.row_count} ${_t("beneficiary row(s) to CSV.")}`,
                { type: "success" }
            );
        } finally {
            this.refugeeState.busy = false;
        }
    },
});
