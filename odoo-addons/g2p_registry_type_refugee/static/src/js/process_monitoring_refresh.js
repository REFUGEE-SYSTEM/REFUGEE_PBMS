/** @odoo-module **/

/* Auto-refresh Monitoring tab every 10s while visible and focused */
(function () {
    const INTERVAL_MS = 10000;
    let timerId = null;

    function isMonitoringVisible() {
        if (document.visibilityState !== "visible" || !document.hasFocus()) {
            return false;
        }
        const root = document.querySelector("[data-pm-root='1']");
        if (!root) {
            return false;
        }
        const pane = root.closest(".tab-pane");
        if (pane && !pane.classList.contains("active")) {
            return false;
        }
        return root.offsetParent !== null;
    }

    function tick() {
        if (!isMonitoringVisible()) {
            return;
        }
        const btn = document.querySelector(".pm-refresh-btn");
        if (btn && !btn.disabled) {
            btn.click();
        }
    }

    if (!timerId) {
        timerId = window.setInterval(tick, INTERVAL_MS);
    }
})();
