
(function () {
    "use strict";

    const REFRESH_INTERVAL = 15000;

    const ACTIVITY_REFRESH_INTERVALS = Object.freeze({
        "24h": 60 * 1000,
        "7d": 2 * 60 * 1000,
        "30d": 5 * 60 * 1000,
        "90d": 5 * 60 * 1000,
        "6m": 15 * 60 * 1000,
        "1y": 15 * 60 * 1000,
        "3y": null,
        "5y": null,
        "all": null,
        "custom": null
    });

    let activityChart = null;
    let activityData = null;
    let activityChartType = "bar";
    let activityExpanded = false;
    let activityPreviousFocus = null;

    let activityController = null;
    let activityRequestId = 0;
    let activitySelectionPending = false;
    let lastActivityAttempt = 0;

    let activitySelection = {
        range: "24h",
        start: "",
        end: ""
    };

    let refreshTimer = null;
    let refreshInProgress = false;
    let lastActivityRefresh = Date.now();
    let refreshController = null;

    function destroyActivityChart() {
        if (activityChart) {
            activityChart.destroy();
            activityChart = null;
        }
    }

    function setActivityState(message, isError = false) {
        const element = document.getElementById(
            "server-status-activity-state"
        );

        if (!element) {
            return;
        }

        element.textContent = message;
        element.classList.toggle("refresh-error", isError);
    }

    function updateActivityMetadata(activity) {
        const granularity = activity.granularity || "hour";

        const description = document.getElementById(
            "server-status-activity-description"
        );

        const averageLabel = document.getElementById(
            "server-status-activity-average-label"
        );

        const peakLabel = document.getElementById(
            "server-status-activity-peak-label"
        );

        const canvas = document.getElementById(
            "server-status-activity-chart"
        );

        const start = activity.start
            .replace("T", " ")
            .slice(0, 16);

        const end = activity.end
            .replace("T", " ")
            .slice(0, 16);

        if (description) {
            description.textContent =
                start + " — " + end + " UTC"
                + " · " + activity.points + " intervals"
                + " · Grouped by " + granularity;
        }

        if (averageLabel) {
            averageLabel.textContent =
                "Average / " + granularity;
        }

        if (peakLabel) {
            peakLabel.textContent =
                "Peak / " + granularity;
        }

        if (canvas) {
            canvas.setAttribute(
                "aria-label",
                "Number of submissions created per "
                + granularity + " in UTC"
            );
        }
    }

    function initializeActivityChart() {
        const canvas = document.getElementById(
            "server-status-activity-chart"
        );

        const dataElement = document.getElementById(
            "server-status-activity-data"
        );

        const errorElement = document.getElementById(
            "server-status-chart-error"
        );

        if (!canvas || !dataElement) {
            return;
        }

        destroyActivityChart();

        try {
            if (typeof Chart === "undefined") {
                throw new Error("Chart.js is not available");
            }

            activityData = JSON.parse(dataElement.textContent);
            const activity = activityData;

            updateActivityMetadata(activity);

            activityChart = new Chart(canvas.getContext("2d"), {
                type: activityChartType,

                data: {
                    labels: activity.labels,
                    datasets: [{
                        label: "Submissions",
                        data: activity.counts,
                        backgroundColor: activityChartType === "line"
                            ? "rgba(54, 112, 190, 0.08)"
                            : "rgba(54, 112, 190, 0.65)",
                        borderColor: "rgba(54, 112, 190, 1)",
                        borderWidth: activityChartType === "line"
                            ? 2
                            : 1,

                        fill: activityChartType === "line",
                        lineTension: 0,
                        pointRadius: activity.counts.length > 60
                            ? 0
                            : 2,
                        pointHoverRadius: 4
                    }]
                },

                options: {
                    responsive: true,
                    maintainAspectRatio: false,

                    animation: {
                        duration: 0
                    },

                    legend: {
                        display: false
                    },

                    layout: {
                        padding: {
                            top: 8,
                            right: 8
                        }
                    },

                    scales: {
                        xAxes: [{
                            gridLines: {
                                display: false
                            },

                            ticks: {
                                autoSkip: true,
                                maxTicksLimit: 12,
                                maxRotation: 0,
                                fontSize: 10,
                                fontColor: "#64748b"
                            }
                        }],

                        yAxes: [{
                            ticks: {
                                beginAtZero: true,
                                precision: 0,
                                maxTicksLimit: 6,
                                fontSize: 11,
                                fontColor: "#64748b"
                            },

                            gridLines: {
                                color: "rgba(148, 163, 184, 0.15)",
                                drawBorder: false
                            }
                        }]
                    },

                    tooltips: {
                        callbacks: {
                            title: function (items) {
                                if (!items.length) {
                                    return "";
                                }
                                const timestamp =
                                    activityData.timestamps[items[0].index];
                                switch (activityData.granularity) {
                                    case "year":
                                        return timestamp.slice(0, 4);

                                    case "month":
                                        return timestamp.slice(0, 7);

                                    case "week":
                                        return "Week starting "
                                            + timestamp.slice(0, 10)
                                            + " (UTC)";

                                    case "day":
                                        return timestamp.slice(0, 10) + " UTC";

                                    default:
                                        return timestamp
                                            .replace("T", " ")
                                            .slice(0, 16) + " UTC";
                                }
                            },
                            label: function (item) {
                                return item.yLabel + " submissions";
                            }
                        }
                    }
                }
            });

            if (errorElement) {
                errorElement.hidden = true;
            }

        } catch (error) {
            console.error(
                "Unable to initialize submission activity chart:",
                error
            );

            if (errorElement) {
                errorElement.hidden = false;
            }
        }
    }

    function updateActivityChart(activity) {
        activityData = activity;
        updateActivityMetadata(activity);

        const dataElement = document.getElementById(
            "server-status-activity-data"
        );

        if (dataElement) {
            dataElement.textContent = JSON.stringify(activity);
        }

        const metrics = {
            "server-status-activity-total": activity.total,
            "server-status-activity-average": activity.average,
            "server-status-activity-peak": activity.peak
        };

        Object.keys(metrics).forEach(function (id) {
            const element = document.getElementById(id);

            if (element) {
                element.textContent = metrics[id];
            }
        });

        if (!activityChart) {
            initializeActivityChart();
            return;
        }

        activityChart.data.labels = activity.labels;
        activityChart.data.datasets[0].data = activity.counts;
        activityChart.data.datasets[0].pointRadius = activity.counts.length > 60 ? 0 : 2;
        activityChart.update(0);
    }

    function getActivityRefreshInterval() {
        return ACTIVITY_REFRESH_INTERVALS[
            activitySelection.range
        ] ?? null;
    }


    function shouldAutoRefreshActivity() {
        if (
            !isAutoRefreshEnabled()
            || document.hidden
            || activityController
            || activitySelectionPending
        ) {
            return false;
        }

        const interval = getActivityRefreshInterval();

        if (interval === null) {
            return false;
        }

        const lastRefresh = Math.max(
            lastActivityRefresh,
            lastActivityAttempt
        );

        return Date.now() - lastRefresh >= interval;
    }

    async function refreshActivityChart(selection = activitySelection) {
        const requestId = ++activityRequestId;

        lastActivityAttempt = Date.now();

        if (activityController) {
            activityController.abort();
        }

        const controller = new AbortController();
        activityController = controller;

        const requestedSelection = {
            ...selection
        };

        activitySelection = requestedSelection;
        updateActivityRefreshPolicy();
        const url = new URL(window.location.href);

        url.searchParams.set("partial", "activity");
        url.searchParams.set(
            "activity_range",
            requestedSelection.range
        );
        url.searchParams.delete("page");
        url.searchParams.delete("include_activity");
        url.searchParams.delete("status");
        url.searchParams.delete("stuck_only");
        url.searchParams.delete("activity_start");
        url.searchParams.delete("activity_end");

        if (requestedSelection.range === "custom") {
            url.searchParams.set(
                "activity_start",
                requestedSelection.start
            );

            url.searchParams.set(
                "activity_end",
                requestedSelection.end
            );
        }

        setActivityState("Loading activity...");

        const requestTimeout = setTimeout(function () {
            controller.abort();
        }, 30000);

        try {
            const response = await fetch(url.toString(), {
                method: "GET",
                credentials: "same-origin",
                cache: "no-store",

                headers: {
                    "Accept": "application/json",
                    "X-Requested-With": "XMLHttpRequest"
                },

                signal: controller.signal
            });

            if (response.redirected) {
                throw new Error(
                    "Session expired or unexpected redirect"
                );
            }

            const contentType =
                response.headers.get("content-type") || "";

            if (!contentType.includes("application/json")) {
                throw new Error("Unexpected response format");
            }

            const data = await response.json();

            if (!response.ok || !data.success) {
                throw new Error(
                    data.error || "HTTP error " + response.status
                );
            }

            const activity = data.submission_activity;

            if (
                !activity
                || activity.range !== requestedSelection.range
                || !Array.isArray(activity.labels)
                || !Array.isArray(activity.timestamps)
                || !Array.isArray(activity.counts)
                || activity.labels.length !== activity.counts.length
                || activity.timestamps.length !== activity.counts.length
            ) {
                throw new Error("Invalid activity payload");
            }

            if (requestId !== activityRequestId) {
                return;
            }

            updateActivityChart(activity);

            lastActivityRefresh = Date.now();

            const updatedAt = new Date(
                data.updated_at
            ).toLocaleTimeString();

            setActivityState(
                "Last updated: " + updatedAt
            );

        } catch (error) {
            if (requestId !== activityRequestId) {
                return;
            }

            console.error(
                "Unable to refresh submission activity:",
                error
            );

            const message = error.name === "AbortError"
                ? "Activity request timed out"
                : error.message;

            setActivityState(
                message + " — showing previous activity",
                true
            );

        } finally {
            clearTimeout(requestTimeout);

            if (activityController === controller) {
                activityController = null;
            }
        }
    }

    function updateActivityRefreshPolicy() {
        const element = document.getElementById(
            "server-status-activity-refresh-policy"
        );

        if (!element) {
            return;
        }

        const interval = getActivityRefreshInterval();

        if (activitySelectionPending) {
            element.textContent =
                "Custom range pending";

            return;
        }

        if (interval === null) {
            element.textContent =
                "Manual refresh only";

            return;
        }

        element.textContent =
            "Auto-refresh interval: "
            + interval / 60000
            + " min";
    }

    function initializeActivityControls() {
        const range = document.getElementById(
            "server-status-activity-range"
        );

        const custom = document.getElementById(
            "server-status-activity-custom"
        );

        const start = document.getElementById(
            "server-status-activity-start"
        );

        const end = document.getElementById(
            "server-status-activity-end"
        );

        const apply = document.getElementById(
            "server-status-activity-apply"
        );

        if (!range || !custom || !start || !end || !apply) {
            return;
        }

        const today = new Date()
            .toISOString()
            .slice(0, 10);

        const defaultStart = new Date();

        defaultStart.setUTCDate(
            defaultStart.getUTCDate() - 29
        );

        start.value = defaultStart
            .toISOString()
            .slice(0, 10);

        end.value = today;

        start.max = today;
        end.max = today;

        range.value = activitySelection.range;
        custom.hidden = range.value !== "custom";
        updateActivityRefreshPolicy();

        range.addEventListener("change", function () {
            const isCustom = range.value === "custom";

            custom.hidden = !isCustom;
            activitySelectionPending = isCustom;
            updateActivityRefreshPolicy();

            if (isCustom) {
                if (activityController) {
                    activityRequestId++;
                    activityController.abort();
                    activityController = null;
                }

                setActivityState(
                    "Select dates and apply the custom range"
                );

                return;
            }

            refreshActivityChart({
                range: range.value,
                start: "",
                end: ""
            });
        });

        function markCustomRangePending() {
            activitySelectionPending = true;
            updateActivityRefreshPolicy();

            if (activityController) {
                activityRequestId++;
                activityController.abort();
                activityController = null;
            }

            setActivityState(
                "Apply the custom range to update activity"
            );
        }

        start.addEventListener(
            "change",
            markCustomRangePending
        );

        end.addEventListener(
            "change",
            markCustomRangePending
        );

        apply.addEventListener("click", function () {
            const today = new Date()
                .toISOString()
                .slice(0, 10);

            start.max = today;
            end.max = today;

            if (!start.value || !end.value) {
                setActivityState(
                    "Start and end dates are required",
                    true
                );

                return;
            }

            if (start.value > end.value) {
                setActivityState(
                    "Start date must not exceed end date",
                    true
                );

                return;
            }

            if (start.value > today || end.value > today) {
                setActivityState(
                    "Dates must not be in the future",
                    true
                );

                return;
            }

            activitySelectionPending = false;

            refreshActivityChart({
                range: "custom",
                start: start.value,
                end: end.value
            });
        });
    }

    function initializeChartToggle() {
        const toggle = document.getElementById(
            "server-status-chart-toggle"
        );

        const content = document.getElementById(
            "server-status-chart-content"
        );

        if (!toggle || !content) {
            return;
        }

        toggle.addEventListener("click", function () {
            const expanded =
                toggle.getAttribute("aria-expanded") === "true";

            content.hidden = expanded;

            toggle.setAttribute(
                "aria-expanded",
                String(!expanded)
            );

            const icon = toggle.querySelector("i.icon");

            if (icon) {
                icon.classList.toggle("up", !expanded);
                icon.classList.toggle("down", expanded);
            }

            if (!expanded && activityChart) {
                activityChart.resize();
            }
        });
    }

    function initializeChartTypeControls() {
        const barButton = document.getElementById(
            "server-status-chart-bar"
        );

        const lineButton = document.getElementById(
            "server-status-chart-line"
        );

        if (!barButton || !lineButton) {
            return;
        }

        function changeChartType(type) {
            if (activityChartType === type) {
                return;
            }

            activityChartType = type;

            const isBar = type === "bar";

            barButton.classList.toggle("active", isBar);
            lineButton.classList.toggle("active", !isBar);

            barButton.setAttribute(
                "aria-pressed",
                String(isBar)
            );

            lineButton.setAttribute(
                "aria-pressed",
                String(!isBar)
            );

            initializeActivityChart();
        }

        barButton.addEventListener("click", function () {
            changeChartType("bar");
        });

        lineButton.addEventListener("click", function () {
            changeChartType("line");
        });
    }

    function setRefreshState(message, isError = false) {
        const element = document.getElementById(
            "server-status-refresh-state"
        );

        if (!element) {
            return;
        }

        element.textContent = message;

        element.classList.toggle(
            "refresh-error",
            isError
        );
    }

    function initializeChartExpansion() {
        const panel = document.getElementById(
            "server-status-activity-panel"
        );

        const button = document.getElementById(
            "server-status-chart-expand"
        );

        const toggle = document.getElementById(
            "server-status-chart-toggle"
        );

        const content = document.getElementById(
            "server-status-chart-content"
        );

        if (!panel || !button || !toggle || !content) {
            return;
        }

        function setExpanded(expanded) {
            if (activityExpanded === expanded) {
                return;
            }
            activityExpanded = expanded;

            if (expanded) {
                activityPreviousFocus = document.activeElement;
                if (content.hidden) {
                    toggle.click();
                }
            }

            panel.classList.toggle(
                "server-status-activity-expanded",
                expanded
            );

            document.body.classList.toggle(
                "server-status-chart-open",
                expanded
            );

            button.setAttribute(
                "aria-pressed",
                String(expanded)
            );

            const label = expanded
                ? "Reduce activity chart"
                : "Expand activity chart";
            button.setAttribute("aria-label", label);
            button.title = label;

            toggle.disabled = expanded;
            const icon = button.querySelector("i.icon");

            if (icon) {
                icon.classList.toggle("expand", !expanded);
                icon.classList.toggle("compress", expanded);
            }

            if (expanded) {
                panel.setAttribute("role", "dialog");
                panel.setAttribute("aria-modal", "true");
                panel.setAttribute(
                    "aria-label",
                    "Submission activity"
                );
                button.focus();

            } else {
                panel.removeAttribute("role");
                panel.removeAttribute("aria-modal");
                panel.removeAttribute("aria-label");
                if (activityPreviousFocus) {
                    activityPreviousFocus.focus();
                    activityPreviousFocus = null;
                }
            }

            requestAnimationFrame(function () {
                if (activityChart) {
                    activityChart.resize();
                }
            });
        }

        button.addEventListener("click", function () {
            setExpanded(!activityExpanded);
        });

        document.addEventListener("keydown", function (event) {
            if (!activityExpanded) {
                return;
            }

            if (event.key === "Escape") {
                event.preventDefault();
                setExpanded(false);
                return;
            }

            if (event.key !== "Tab") {
                return;
            }

            const focusable = Array.from(
                panel.querySelectorAll(
                    'button:not([disabled]), select:not([disabled]), '
                    + 'input:not([disabled]), a[href]'
                )
            ).filter(function (element) {
                return element.getClientRects().length > 0;
            });

            if (!focusable.length) {
                event.preventDefault();
                return;
            }

            const first = focusable[0];
            const last = focusable[focusable.length - 1];

            if (!panel.contains(document.activeElement)) {
                event.preventDefault();
                first.focus();

            } else if (
                event.shiftKey
                && document.activeElement === first
            ) {
                event.preventDefault();
                last.focus();

            } else if (
                !event.shiftKey
                && document.activeElement === last
            ) {
                event.preventDefault();
                first.focus();
            }
        });
    }

    function isAutoRefreshEnabled() {
        const checkbox = document.getElementById(
            "server-status-auto-refresh"
        );

        return Boolean(checkbox && checkbox.checked);
    }

    function stopRefreshTimer() {
        if (refreshTimer !== null) {
            clearTimeout(refreshTimer);
            refreshTimer = null;
        }
    }

    function scheduleRefresh() {
        stopRefreshTimer();

        if (
            !isAutoRefreshEnabled()
            || document.hidden
            || refreshInProgress
        ) {
            return;
        }

        refreshTimer = setTimeout(function () {
            refreshServerStatus();
        }, REFRESH_INTERVAL);
    }

    async function refreshServerStatus(forceActivity = false) {
        if (refreshInProgress || document.hidden) {
            return;
        }

        stopRefreshTimer();

        refreshInProgress = true;

        const refreshButton = document.getElementById(
            "server-status-refresh"
        );

        const counters = document.getElementById(
            "server-status-counters"
        );

        const results = document.getElementById(
            "server-status-results"
        );

        if (refreshButton) {
            refreshButton.disabled = true;
            refreshButton.classList.add("loading");
        }

        setRefreshState("Refreshing...");

        const url = new URL(window.location.href);

        url.searchParams.set("partial", "1");
        url.searchParams.delete("include_activity");

        refreshController = new AbortController();

        const requestTimeout = setTimeout(function () {
            refreshController.abort();
        }, 30000);

        try {
            const response = await fetch(url.toString(), {
                method: "GET",
                credentials: "same-origin",
                cache: "no-store",

                headers: {
                    "Accept": "application/json",
                    "X-Requested-With": "XMLHttpRequest"
                },

                signal: refreshController.signal
            });

            if (response.redirected) {
                throw new Error(
                    "Session expired or unexpected redirect"
                );
            }

            if (!response.ok) {
                throw new Error(
                    "HTTP error " + response.status
                );
            }

            const contentType =
                response.headers.get("content-type") || "";

            if (!contentType.includes("application/json")) {
                throw new Error("Unexpected response format");
            }

            const data = await response.json();

            if (
                typeof data.counters_html !== "string"
                || typeof data.results_html !== "string"
            ) {
                throw new Error("Invalid response payload");
            }

            if (counters) {
                counters.innerHTML = data.counters_html;
            }

            if (results) {
                const previousContainer = results.querySelector(
                    ".server-status-table-container"
                );

                const scrollLeft = previousContainer
                    ? previousContainer.scrollLeft
                    : 0;

                results.innerHTML = data.results_html;

                const newContainer = results.querySelector(
                    ".server-status-table-container"
                );

                if (newContainer) {
                    newContainer.scrollLeft = scrollLeft;
                }
            }

            const shouldRefreshActivity = (
                forceActivity
                || shouldAutoRefreshActivity()
            );

            if (
                shouldRefreshActivity
                && !activityController
                && !activitySelectionPending
                && !document.hidden
            ) {
                refreshActivityChart();
            }

            // Synchronize the URL if the requested page
            // no longer exists.
            const currentUrl = new URL(window.location.href);

            if (currentUrl.searchParams.has("page")) {
                currentUrl.searchParams.set(
                    "page",
                    String(data.page)
                );

                window.history.replaceState(
                    window.history.state,
                    "",
                    currentUrl.toString()
                );
            }

            const updatedAt = new Date(
                data.updated_at
            ).toLocaleTimeString();

            if (!isAutoRefreshEnabled()) {
                setRefreshState(
                    "Auto-refresh disabled · Last updated: " + updatedAt
                );
            } else if (document.hidden) {
                setRefreshState(
                    "Auto-refresh paused · Last updated: " + updatedAt
                );
            } else {
                setRefreshState(
                    "Last updated: " + updatedAt
                );
            }

        } catch (error) {
            console.error(
                "Unable to refresh submission status:",
                error
            );

            setRefreshState(
                "Refresh failed — showing previous data",
                true
            );

        } finally {
            clearTimeout(requestTimeout);

            refreshController = null;
            refreshInProgress = false;

            if (refreshButton) {
                refreshButton.disabled = false;
                refreshButton.classList.remove("loading");
            }

            scheduleRefresh();
        }
    }

    function initializeRefreshButton() {
        const refreshButton = document.getElementById(
            "server-status-refresh"
        );

        if (!refreshButton) {
            return;
        }

        refreshButton.addEventListener("click", function () {
            refreshServerStatus(true);
        });
    }

    function initializeAutoRefresh() {
        const checkbox = document.getElementById(
            "server-status-auto-refresh"
        );

        if (!checkbox) {
            return;
        }

        checkbox.addEventListener("change", function () {
            if (checkbox.checked) {
                setRefreshState("Auto-refresh enabled");
                refreshServerStatus();
            } else {
                stopRefreshTimer();
                setRefreshState("Auto-refresh disabled");
            }
        });

        document.addEventListener(
            "visibilitychange",
            function () {
                if (document.hidden) {
                    stopRefreshTimer();

                    if (isAutoRefreshEnabled()) {
                        setRefreshState("Auto-refresh paused");
                    }

                    return;
                }

                if (isAutoRefreshEnabled()) {
                    refreshServerStatus();
                }
            }
        );

        window.addEventListener("pagehide", function () {
            stopRefreshTimer();

            if (refreshController) {
                refreshController.abort();
            }

            if (activityController) {
                activityRequestId++;
                activityController.abort();
            }
        });
    }

    function initialize() {
        initializeActivityChart();
        initializeActivityControls();
        initializeChartToggle();
        initializeChartTypeControls();
        initializeChartExpansion();
        initializeRefreshButton();
        initializeAutoRefresh();
        updateActivityRefreshPolicy();
    }
    if (document.readyState === "loading") {
        document.addEventListener(
            "DOMContentLoaded",
            initialize
        );
    } else {
        initialize();
    }

})();
