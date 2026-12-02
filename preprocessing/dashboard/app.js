/* Standalone EEG dashboard (display only, opened from disk; no backend).
   Draws the dashboard from ../../shared/eeg_data.js (window.EEG_DATA) with the shared
   renderer ../../shared/eeg_dashboard.js (window.EEGDashboard), and follows the address
   bar: #overview, or #p/<recording>. index.html loads both of those before this file. */
(function () {
    const dashboard = window.EEGDashboard;
    dashboard.mount({
        root: document.body,
        page: document.getElementById("page"),
        tabs: document.getElementById("tabs"),
        meta: document.getElementById("meta"),
        tooltip: document.getElementById("tooltip"),
    });
    window.addEventListener("hashchange", () => { dashboard.route(); window.scrollTo(0, 0); });
})();
