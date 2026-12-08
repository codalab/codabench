
(function () {
    "use strict";

    const REFRESH_INTERVAL = 15000;
    const ACTIVITY_REFRESH_INTERVAL = 60000;

    let activityChart = null;
    let activityData = null;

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

            activityChart = new Chart(canvas.getContext("2d"), {
                type: "bar",

                data: {
                    labels: activity.labels,

                    datasets: [{
                        label: "Submissions",
                        data: activity.counts,
                        backgroundColor: "rgba(54, 112, 190, 0.65)",
                        borderColor: "rgba(54, 112, 190, 1)",
                        borderWidth: 1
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

                                return timestamp
                                    .replace("T", " ")
                                    .slice(0, 16) + " UTC";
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

        activityChart.update(0);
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

        const includeActivity = (
            forceActivity
            || Date.now() - lastActivityRefresh
                >= ACTIVITY_REFRESH_INTERVAL
        );

        const url = new URL(window.location.href);

        url.searchParams.set("partial", "1");

        if (includeActivity) {
            url.searchParams.set("include_activity", "1");
        } else {
            url.searchParams.delete("include_activity");
        }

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

            if (data.submission_activity) {
                updateActivityChart(data.submission_activity);
                lastActivityRefresh = Date.now();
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

            setRefreshState(
                "Last updated: " + updatedAt
            );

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
        });
    }

    function initialize() {
        initializeActivityChart();
        initializeChartToggle();
        initializeRefreshButton();
        initializeAutoRefresh();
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
