/** @odoo-module **/

/*
 * Smart in-place auto-refresh & UI state preservation for Process Monitoring tab.
 * - Preserves expanded step details and "For IT support" toggle in memory + sessionStorage.
 * - Avoids redraws when payload (excluding last_updated) is unchanged.
 * - Patches changed steps in place without replacing <details> elements.
 * - Preserves scroll position and focus; skips refresh while selecting text or pointer is down.
 */
(function () {
    const INTERVAL_MS = 10000;
    const TONE_STYLES = {
        success: { fg: "#15803d", bg: "#dcfce7", bd: "#86efac", icon: "\u2713" },
        warning: { fg: "#b45309", bg: "#fef3c7", bd: "#fcd34d", icon: "\u23f3" },
        danger: { fg: "#b91c1c", bg: "#fee2e2", bd: "#fca5a5", icon: "!" },
        muted: { fg: "#475569", bg: "#f1f5f9", bd: "#cbd5e1", icon: "\u2022" },
    };

    const memoryState = {};
    let lastSignatureByCycle = {};
    let pointerDownInside = false;
    let isApplyingState = false;
    let timerId = null;

    function getCycleKey(root) {
        return (root && root.getAttribute("data-cycle-id")) || "default";
    }

    function readState(cycleKey) {
        if (memoryState[cycleKey]) {
            return memoryState[cycleKey];
        }
        try {
            const raw = window.sessionStorage.getItem("pm_state_" + cycleKey);
            if (raw) {
                const parsed = JSON.parse(raw);
                if (parsed && typeof parsed === "object") {
                    memoryState[cycleKey] = {
                        steps: parsed.steps && typeof parsed.steps === "object" ? parsed.steps : {},
                        itSupport: Boolean(parsed.itSupport),
                    };
                    return memoryState[cycleKey];
                }
            }
        } catch (_err) {
            // Ignore storage errors (private mode / quota / disabled)
        }
        memoryState[cycleKey] = { steps: {}, itSupport: false };
        return memoryState[cycleKey];
    }

    function writeState(cycleKey, st) {
        memoryState[cycleKey] = st;
        try {
            window.sessionStorage.setItem("pm_state_" + cycleKey, JSON.stringify(st));
        } catch (_err) {
            // Ignore storage errors
        }
    }

    function applyState(root) {
        if (!root) {
            return;
        }
        const st = readState(getCycleKey(root));
        isApplyingState = true;
        try {
            root.querySelectorAll(".pm-step[data-step-key]").forEach(function (stepEl) {
                const key = stepEl.getAttribute("data-step-key");
                const det = stepEl.querySelector("details.pm-details");
                if (det && key) {
                    const shouldOpen = Boolean(st.steps[key]);
                    if (det.open !== shouldOpen) {
                        det.open = shouldOpen;
                    }
                }
            });
            const itDet = root.querySelector("details.pm-it-support[data-it-support='1']");
            if (itDet) {
                const shouldOpenIt = Boolean(st.itSupport);
                if (itDet.open !== shouldOpenIt) {
                    itDet.open = shouldOpenIt;
                }
            }
        } finally {
            isApplyingState = false;
        }
    }

    function hasSelectionInside(root) {
        try {
            const sel = window.getSelection();
            if (!sel || sel.isCollapsed) {
                return false;
            }
            return (
                (sel.anchorNode && root.contains(sel.anchorNode)) ||
                (sel.focusNode && root.contains(sel.focusNode))
            );
        } catch (_err) {
            return false;
        }
    }

    function captureScrollAndFocus(root) {
        const scrollTargets = [];
        let el = root.parentElement;
        while (el) {
            if (el.scrollHeight > el.clientHeight) {
                scrollTargets.push({ el: el, top: el.scrollTop, left: el.scrollLeft });
            }
            el = el.parentElement;
        }
        let focusDesc = null;
        const active = document.activeElement;
        if (active && root.contains(active)) {
            const step = active.closest(".pm-step[data-step-key]");
            if (step && active.matches("summary")) {
                focusDesc = { type: "step-summary", key: step.getAttribute("data-step-key") };
            } else if (active.closest("details.pm-it-support") && active.matches("summary")) {
                focusDesc = { type: "it-summary" };
            }
        }
        return {
            winX: window.scrollX || window.pageXOffset || 0,
            winY: window.scrollY || window.pageYOffset || 0,
            scrollTargets: scrollTargets,
            focusDesc: focusDesc,
        };
    }

    function restoreScrollAndFocus(root, snap) {
        if (!snap) {
            return;
        }
        snap.scrollTargets.forEach(function (t) {
            t.el.scrollTop = t.top;
            t.el.scrollLeft = t.left;
        });
        window.scrollTo(snap.winX, snap.winY);
        if (snap.focusDesc && root) {
            let target = null;
            if (snap.focusDesc.type === "step-summary") {
                target = root.querySelector(
                    ".pm-step[data-step-key='" + snap.focusDesc.key + "'] details.pm-details > summary"
                );
            } else if (snap.focusDesc.type === "it-summary") {
                target = root.querySelector("details.pm-it-support > summary");
            }
            if (target && typeof target.focus === "function") {
                target.focus({ preventScroll: true });
            }
        }
    }

    function payloadSignature(payload) {
        return JSON.stringify({
            steps: payload.steps || [],
            end_report: payload.end_report || {},
        });
    }

    function updateTableBody(tbody, rows) {
        if (!tbody) {
            return;
        }
        tbody.textContent = "";
        (rows || []).forEach(function (r) {
            const tr = document.createElement("tr");
            const td1 = document.createElement("td");
            td1.textContent = String(r.info || "");
            const td2 = document.createElement("td");
            td2.textContent = String(r.meaning || "");
            const td3 = document.createElement("td");
            const strong = document.createElement("strong");
            strong.textContent = String(r.value || "");
            td3.appendChild(strong);
            if (r.copy_value) {
                const btn = document.createElement("button");
                btn.type = "button";
                btn.className = "pm-copy-btn";
                btn.textContent = "Copy";
                btn.addEventListener("click", function () {
                    if (navigator.clipboard) {
                        navigator.clipboard.writeText(String(r.copy_value));
                    }
                });
                td3.appendChild(document.createTextNode(" "));
                td3.appendChild(btn);
            }
            tr.appendChild(td1);
            tr.appendChild(td2);
            tr.appendChild(td3);
            tbody.appendChild(tr);
        });
    }

    function patchStepInPlace(stepEl, st) {
        const tone = TONE_STYLES[st.tone] || TONE_STYLES.muted;
        const dot = stepEl.querySelector(".pm-dot");
        if (dot) {
            dot.style.color = tone.fg;
            dot.style.background = tone.bg;
            dot.style.borderColor = tone.bd;
            dot.textContent = tone.icon;
        }
        const chip = stepEl.querySelector(".pm-chip");
        if (chip) {
            chip.style.color = tone.fg;
            chip.style.background = tone.bg;
            chip.style.borderColor = tone.bd;
            chip.textContent = String(st.status || "");
        }
        const right = stepEl.querySelector(".pm-head-right");
        if (right) {
            right.textContent = String(st.key_numbers || "");
        }
        const sum = stepEl.querySelector(".pm-summary");
        if (sum) {
            sum.textContent = String(st.summary || "");
        }
        const tm = stepEl.querySelector(".pm-time");
        if (tm) {
            tm.textContent = String(st.time_display || "");
        }
        const nxt = stepEl.querySelector(".pm-next");
        if (st.next_hint) {
            if (nxt) {
                nxt.innerHTML = "";
                const b = document.createElement("strong");
                b.textContent = "Next: ";
                nxt.appendChild(b);
                nxt.appendChild(document.createTextNode(String(st.next_hint)));
            }
        } else if (nxt) {
            nxt.remove();
        }
        const tables = stepEl.querySelectorAll(".pm-tbl tbody");
        if (tables.length >= 2) {
            updateTableBody(tables[0], st.received_rows || []);
            updateTableBody(tables[1], st.sent_rows || []);
        }
        const tl = stepEl.querySelector(".pm-tl");
        if (tl) {
            tl.textContent = "";
            (st.timeline || []).forEach(function (item) {
                const li = document.createElement("li");
                li.textContent = String(item);
                tl.appendChild(li);
            });
        }
    }

    function updateLastUpdatedText(root, lastUpdated) {
        const text = String(lastUpdated || "Not yet recorded");
        const span = root.querySelector(".pm-last-updated");
        if (span) {
            span.textContent = text;
        }
        const fieldSpan = document.querySelector("[name='monitoring_last_updated'] span, span[name='monitoring_last_updated']");
        if (fieldSpan) {
            fieldSpan.textContent = text;
        }
    }

    function applyPayloadToDom(root, payload) {
        if (!root || !payload || !Array.isArray(payload.steps)) {
            return;
        }
        const cycleKey = getCycleKey(root);
        const newSig = payloadSignature(payload);
        const prevSig = lastSignatureByCycle[cycleKey];

        updateLastUpdatedText(root, payload.last_updated);
        if (prevSig === newSig) {
            return;
        }

        const snap = captureScrollAndFocus(root);
        payload.steps.forEach(function (st) {
            const stepEl = root.querySelector(".pm-step[data-step-key='" + st.key + "']");
            if (stepEl) {
                patchStepInPlace(stepEl, st);
            }
        });
        const endEl = root.querySelector(".pm-end");
        if (endEl && payload.end_report && Array.isArray(payload.end_report.sentences)) {
            endEl.querySelectorAll("p").forEach(function (p) {
                p.remove();
            });
            payload.end_report.sentences.forEach(function (s) {
                const p = document.createElement("p");
                p.style.margin = "4px 0";
                p.textContent = String(s);
                endEl.appendChild(p);
            });
        }
        lastSignatureByCycle[cycleKey] = newSig;
        applyState(root);
        restoreScrollAndFocus(root, snap);
    }

    function getWizardId(root) {
        const attr = root && root.getAttribute("data-wizard-id");
        if (attr && /^\d+$/.test(attr)) {
            return attr;
        }
        const m = window.location.hash.match(/(?:^|[#&])id=(\d+)/);
        return m ? m[1] : null;
    }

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

    async function refreshNow(forceCheck) {
        const root = document.querySelector("[data-pm-root='1']");
        if (!root) {
            return false;
        }
        if (!forceCheck && (!isMonitoringVisible() || pointerDownInside || hasSelectionInside(root))) {
            return false;
        }
        const wizardId = getWizardId(root);
        if (!wizardId) {
            const btn = document.querySelector(".pm-refresh-btn");
            if (btn && !btn.disabled) {
                btn.click();
            }
            return true;
        }
        try {
            const resp = await window.fetch("/pbms/monitoring/" + wizardId, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ jsonrpc: "2.0", method: "call", params: { force_refresh: true } }),
            });
            if (!resp.ok) {
                return false;
            }
            const data = await resp.json();
            const payload = data && data.result;
            if (payload && !payload.error) {
                applyPayloadToDom(root, payload);
                return true;
            }
        } catch (_err) {
            // Keep existing DOM intact if network/timeout occurs
        }
        return false;
    }

    // Track expander open/close events (toggle does not bubble, so use capture=true)
    document.addEventListener(
        "toggle",
        function (ev) {
            if (isApplyingState) {
                return;
            }
            const target = ev.target;
            if (!target || typeof target.matches !== "function") {
                return;
            }
            const root = target.closest("[data-pm-root='1']");
            if (!root) {
                return;
            }
            const cycleKey = getCycleKey(root);
            const st = readState(cycleKey);
            if (target.matches("details.pm-details")) {
                const stepEl = target.closest(".pm-step[data-step-key]");
                if (stepEl) {
                    st.steps[stepEl.getAttribute("data-step-key")] = Boolean(target.open);
                    writeState(cycleKey, st);
                }
            } else if (target.matches("details.pm-it-support[data-it-support='1']")) {
                st.itSupport = Boolean(target.open);
                writeState(cycleKey, st);
            }
        },
        true
    );

    document.addEventListener("pointerdown", function (ev) {
        if (ev.target && ev.target.closest && ev.target.closest("[data-pm-root='1']")) {
            pointerDownInside = true;
        }
    });
    document.addEventListener("pointerup", function () {
        pointerDownInside = false;
    });
    document.addEventListener("pointercancel", function () {
        pointerDownInside = false;
    });

    // Re-apply saved state if Odoo re-renders the HTML field (e.g. via "Refresh now" button)
    const observer = new MutationObserver(function () {
        const root = document.querySelector("[data-pm-root='1']");
        if (root) {
            applyState(root);
        }
    });
    if (document.body) {
        observer.observe(document.body, { childList: true, subtree: true });
    }

    if (!timerId) {
        timerId = window.setInterval(function () {
            refreshNow(false);
        }, INTERVAL_MS);
    }

    window.__pmRefreshController = {
        applyState: applyState,
        applyPayloadToDom: applyPayloadToDom,
        refreshNow: refreshNow,
        hasSelectionInside: hasSelectionInside,
        readState: readState,
    };
})();
