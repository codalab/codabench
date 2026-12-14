<analytics>
    <h1>Analytics</h1>
    <div class="ui top no-segment bluewood inverted two column item menu analytics">
        <a class="active item" data-tab="overview">Overview</a>
        <a class="item" data-tab="storage">Storage</a>
    </div>
    <div class="ui grid">
        <div class="four wide column">
            <h3>Date Range</h3>
            <div class="ui selection dropdown" ref="date_shortcut_dropdown">
                <input type="hidden" name="range_shortcut" value="month">
                <i class="dropdown icon"></i>
                <div class="text">This Month</div>
                <div class="menu">
                    <div class="item" data-value="year">This Year</div>
                    <div class="item" data-value="month">This Month</div>
                    <div class="item" data-value="week">This Week</div>
                    <div class="item" data-value="custom">Custom</div>
                </div>
            </div>
        </div>
        <div class="four wide column">
            <h3>Chart Resolution</h3>
            <div class="ui selection dropdown" ref="chart_resolution_dropdown">
                <input type="hidden" name="resolution">
                <i class="dropdown icon"></i>
                <div class="default text">Month</div>
                <div class="menu">
                    <div class="item" data-value="month">Month</div>
                    <div class="item" data-value="week">Week</div>
                    <div class="item" data-value="day">Day</div>
                </div>
            </div>
        </div>
        <div class=" hidden four wide column" ref="start_date_selection_container">
            <h3>Start Date</h3>
            <div class="ui calendar" ref="start_calendar">
                <div class="ui input left icon">
                    <i class="calendar icon"></i>
                    <input type="text" placeholder="{ start_date_string }">
                </div>
            </div>
        </div>
        <div class="hidden four wide column" ref="end_date_selection_container">
            <h3>End Date</h3>
            <div class="ui calendar" ref="end_calendar">
                <div class="ui input left icon">
                    <i class="calendar icon"></i>
                    <input type="text" placeholder="{ end_date_string }">
                </div>
            </div>
        </div>
    </div>
    <div class="ui active tab segment" data-tab="overview">
        <div class="ui top attached tabular menu">
            <a class="active item" data-tab="competitions">Benchmarks</a>
            <a class="item" data-tab="submissions">Submissions</a>
            <a class="item" data-tab="users">Users</a>
        </div>
        <div class="ui bottom attached active tab segment" data-tab="competitions">
            <div class="ui small statistic">
                <div class="value">
                    {competitions}
                </div>
                <div class="label">
                    Benchmarks Created
                </div>
            </div>
            <div class="ui small statistic">
                <div class="value">
                    {competitions_published}
                </div>
                <div class="label">
                    Benchmarks Published
                </div>
            </div>
            <div class='chart-container'>
                <canvas class="big" ref="competition_chart"></canvas>
            </div>
        </div>
        <div class="ui bottom attached tab segment" data-tab="submissions">
            <div class="ui small statistic">
                <div class="value">
                    {submissions_made}
                </div>
                <div class="label">
                    Submissions Made
                </div>
            </div>
            <div class='chart-container'>
                <canvas class="big" ref="submission_chart"></canvas>
            </div>
        </div>
        <div class="ui bottom attached tab segment" data-tab="users">
            <div class="ui small statistic">
                <div class="value">
                    {users_total}
                </div>
                <div class="label">
                    Users Joined
                </div>
            </div>
            <div class='chart-container'>
                <canvas class="big" ref="user_chart"></canvas>
            </div>
        </div>
        <a class="ui green button" href="{ URLS.ANALYTICS_API({start_date: start_date_string, end_date: end_date_string, time_unit: time_unit, format: 'csv'}) }" download="codalab_analytics.csv">
            <i class="icon download"></i>Download as CSV
        </a>
    </div>
    <div class="ui tab segment storage" data-tab="storage">
        <div class="ui top attached tabular menu">
            <a class="item" data-tab="usage-history">Usage history</a>
            <a class="item" data-tab="competitions-usage">Competitions usage</a>
            <a class="item" data-tab="users-usage">Users usage</a>
            <a class="item" data-tab="orphan-files">Orphan files</a>
        </div>
        <div class="ui bottom attached tab segment" data-tab="usage-history">
            <analytics-storage-usage-history start_date={start_date_string} end_date={end_date_string} resolution={time_unit} is_visible={current_view=="usage-history"}></analytics-storage-usage-history>
        </div>
        <div class="ui bottom attached tab segment" data-tab="competitions-usage">
            <analytics-storage-competitions-usage start_date={start_date_string} end_date={end_date_string} resolution={time_unit} is_visible={current_view=="competitions-usage"}></analytics-storage-competitions-usage>
        </div>
        <div class="ui bottom attached tab segment" data-tab="users-usage">
            <analytics-storage-users-usage start_date={start_date_string} end_date={end_date_string} resolution={time_unit} is_visible={current_view=="users-usage"}></analytics-storage-users-usage>
        </div>
        <div class="ui bottom attached tab segment" data-tab="orphan-files">
            <h3>Orphan files scanner</h3>
            <div if={orphan_jobs_loading} class="ui info message">
                <i class="spinner loading icon"></i>
                Retrieving orphan files jobs...
            </div>
            <div if={orphan_jobs_error} class="ui negative message">
                {orphan_jobs_error}
            </div>
            <p>
                Scan managed storage objects and identify files without
                database references. This operation does not delete files.
            </p>
            <div class="ui form">
                <div class="three fields">
                    <div class="field">
                        <label>Grace period</label>
                        <input
                            type="number"
                            min="0"
                            max="3650"
                            step="1"
                            value={orphan_grace_period}
                            oninput={onOrphanGracePeriodChange}
                            disabled={orphan_scan_running || orphan_cleanup_running}
                        >
                    </div>
                    <div class="field">
                        <label>Unit</label>
                        <select
                            class="ui dropdown"
                            onchange={onOrphanGraceUnitChange}
                            disabled={orphan_scan_running || orphan_cleanup_running}
                        >
                            <option value="days" selected={orphan_grace_unit === "days"}>Days</option>
                            <option value="months" selected={orphan_grace_unit === "months"}>Months</option>
                            <option value="years" selected={orphan_grace_unit === "years"}>Years</option>
                        </select>
                    </div>
                    <div class="field">
                        <label>File type</label>
                        <select class="ui dropdown" onchange={onOrphanScanPrefixChange}
                            disabled={orphan_jobs_loading || orphan_jobs_error || orphan_scan_running || orphan_cleanup_running || orphan_scan_importing}>
                            <option value="" selected={!orphan_scan_prefix}>All file types</option>
                            <option each={prefix in orphan_allowed_prefixes} value={prefix} selected={prefix === orphan_scan_prefix}>{prefix}</option>
                        </select>
                    </div>
                </div>
                <button
                    type="button"
                    class="ui primary button {loading: orphan_scan_running, disabled: orphan_scan_running || orphan_cleanup_running}"
                    onclick={startOrphanScan}
                    disabled={
                        orphan_cancel_pending ||
                        orphan_jobs_loading ||
                        orphan_jobs_error ||
                        orphan_jobs_polling ||
                        orphan_scan_importing ||
                        orphan_scan_running ||
                        orphan_cleanup_running
                    }>
                    <i class="search icon"></i>
                    Start scan
                </button>
                <button
                    type="button"
                    class="ui button {loading: orphan_scan_importing}"
                    onclick={openOrphanScanHistory}
                    disabled={
                        orphan_cancel_pending ||
                        orphan_jobs_loading ||
                        orphan_jobs_polling ||
                        orphan_jobs_error ||
                        orphan_scan_importing ||
                        orphan_scan_running ||
                        orphan_cleanup_running
                    }>
                    <i class="history icon"></i>
                    Load scan
                </button>
            </div>
    <div class="ui segment" if={orphan_history_open}>
        <h3>Scan history</h3>
        <div class="ui form">
            <div class="two fields">
                <div class="field"><label>File type</label>
                    <select onchange={changeOrphanHistoryPrefix} disabled={orphan_history_loading || orphan_scan_importing}>
                        <option value="" selected={!orphan_history_prefix}>All scans</option>
                        <option value="all" selected={orphan_history_prefix === "all"}>Global scans</option>
                        <option each={prefix in orphan_allowed_prefixes} value={prefix} selected={prefix === orphan_history_prefix}>{prefix}</option>
                    </select>
                </div>
                <div class="field"><label>Order</label>
                    <select onchange={changeOrphanHistoryOrder} disabled={orphan_history_loading || orphan_scan_importing}>
                        <option value="-created_at" selected={orphan_history_order === "-created_at"}>Newest first</option>
                        <option value="created_at" selected={orphan_history_order === "created_at"}>Oldest first</option>
                    </select>
                </div>
            </div>
        </div>
        <div if={orphan_history_loading} class="ui info message">Loading scans...</div>
        <div if={orphan_history_error} class="ui negative message">{orphan_history_error}</div>
        <div if={!orphan_history_loading && !orphan_history_error && !orphan_history_rows.length}>No successful scans found.</div>
        <table class="ui compact celled table" if={orphan_history_rows.length}>
            <thead><tr><th>ID</th><th>Created</th><th>Scope</th><th>Grace (days)</th><th>Orphan files detected</th><th>Remaining to process</th><th>Action</th></tr></thead>
            <tbody><tr each={scan in orphan_history_rows} class="{active: scan.task_id === orphan_scan_task_id}">
                <td>{scan.id}</td><td>{formatOrphanHistoryDate(scan.created_at)}</td><td>{scan.prefix || "All file types"}</td>
                <td>{scan.grace_period_days}</td><td>{scan.original_orphaned_count}</td><td>{scan.remaining_orphaned_count}</td>
                <td><button type="button" class="ui small primary button" data-task-id={scan.task_id} onclick={loadOrphanScan} disabled={orphanActionsBlocked() || orphan_history_loading}>Load</button></td>
            </tr></tbody>
        </table>
        <button type="button" class="ui button" onclick={previousOrphanHistoryPage} disabled={!orphan_history_previous || orphan_history_loading || orphan_scan_importing}>Previous</button>
        Page {orphan_history_page} — {orphan_history_count} scans
        <button type="button" class="ui button" onclick={nextOrphanHistoryPage} disabled={!orphan_history_next || orphan_history_loading || orphan_scan_importing}>Next</button>
        <button type="button" class="ui button" onclick={closeOrphanScanHistory} disabled={orphan_scan_importing}>Close</button>
    </div>
            <div if={orphan_scan_running} class="ui info message orphan-progress-message">
                <i class="spinner loading icon"></i>
                <span>
                    {orphan_scan_status === "CANCELLING" ? "Cancellation in progress..." : "Scan in progress..."}
                    ({orphan_scan_prefix || "All file types"})
                    <span if={orphan_scan_status}>({orphan_scan_status})</span>
                </span>
                <button type="button" class="ui small red button {loading: orphan_cancel_pending}"
                    onclick={cancelOrphanJob} disabled={!canCancelOrphanJob()}>
                    <i class="stop icon"></i> Stop scan
                </button>
            </div>
            <div if={orphan_scan_status === "CANCELLED"} class="ui warning message">
                Scan cancelled. No partial scan report is available for cleanup.
            </div>
            <div if={orphan_scan_error} class="ui negative message">
                {orphan_scan_error}
            </div>
            <div if={orphan_cleanup_running} class="ui info message orphan-progress-message">
                <i class="spinner loading icon"></i>
                <span>
                    {orphan_cleanup_status === "CANCELLING" ? "Cancellation in progress..." : "Cleanup in progress..."}
                    ({orphan_active_cleanup_prefix || "All file types"})
                    <span if={orphan_cleanup_status}>({orphan_cleanup_status})</span>
                </span>
                <button type="button" class="ui small red button {loading: orphan_cancel_pending}"
                    onclick={cancelOrphanJob} disabled={!canCancelOrphanJob()}>
                    <i class="stop icon"></i> Stop cleanup
                </button>
            </div>
            <div if={orphan_cleanup_status === "CANCELLED"} class="ui warning message">
                Cleanup cancelled. Files already deleted are not restored.
            </div>
            <div if={orphan_cleanup_error} class="ui negative message">
                {orphan_cleanup_error}
            </div>
            <div if={orphan_cleanup_result}
                class="ui message {positive: orphan_cleanup_status === 'SUCCESS' && orphan_cleanup_result.failed === 0, warning: orphan_cleanup_status === 'CANCELLED' || orphan_cleanup_result.failed > 0}">
                <div class="header">{orphan_cleanup_status === "CANCELLED" ? "Partial cleanup results" : "Cleanup completed"}</div>
                <p>
                    Candidates: {orphan_cleanup_result.candidates == null ? "-" : orphan_cleanup_result.candidates} |
                    Deleted: {orphan_cleanup_result.deleted == null ? "-" : orphan_cleanup_result.deleted} |
                    Skipped: {orphan_cleanup_result.skipped == null ? "-" : orphan_cleanup_result.skipped} |
                    Failed: {orphan_cleanup_result.failed == null ? "-" : orphan_cleanup_result.failed}
                </p>
                <div if={orphan_cleanup_result.errors && orphan_cleanup_result.errors.length > 0}>
                    <h5>Errors</h5>
                    <div class="ui bulleted list">
                        <div class="item" each={error in orphan_cleanup_result.errors}>
                            <strong>{error.bucket}/{error.key}</strong>:
                            {error.error}
                        </div>
                    </div>
                </div>
            </div>
            <div if={orphan_scan_result}>
                <h4 class="ui dividing header">Scan results</h4>
                <div if={!orphan_scan_can_cleanup && getOrphanRemainingCount() > 0} class="ui warning message">Cleanup is not available for this scan.</div>
                <p><strong>Scope:</strong> {orphan_scan_result_prefix || "All file types"} &nbsp; | &nbsp;
                    <strong>Generated:</strong> {formatOrphanHistoryDate(orphan_scan_result.generated_at)} &nbsp; | &nbsp;
                    <strong>Grace period:</strong> {orphan_scan_result.grace_period_days} days</p>
                <div class="orphan-metric-grid orphan-overview-grid">
                    <div class="orphan-metric-card" each={metric in getOrphanOverview()}>
                        <div class="orphan-metric-label">{metric.label}</div>
                        <div class="orphan-metric-value">{metric.value}</div>
                        <div class="orphan-metric-note">{metric.note}</div>
                    </div>
                </div>
                <h4 class="ui dividing header">Scanned storage composition</h4>
                <div class="orphan-metric-bar" if={getOrphanOriginalSummary().scanned_size > 0}>
                    <div each={part in getOrphanComposition()} class="{part.css}" style={part.style} title={part.label + ': ' + part.ratio}></div>
                </div>
                <div class="orphan-metric-legend">
                    <span each={part in getOrphanComposition()}><i class="{part.css}"></i>{part.label}: {part.ratio}</span>
                </div>
                <table class="ui compact celled table">
                    <thead><tr><th>Category</th><th class="right aligned">Objects</th><th class="right aligned">Size</th><th class="right aligned">Share of scanned bytes</th></tr></thead>
                    <tbody><tr each={metric in getOrphanStatistics()}>
                        <td>{metric.label}</td><td class="right aligned">{metric.count}</td><td class="right aligned">{metric.size}</td><td class="right aligned">{metric.ratio}</td>
                    </tr></tbody>
                </table>
                <h4 class="ui dividing header">Storage by bucket</h4>
                <p>Bucket totals include all listed objects at scan time, including files outside the selected scope. They are not updated after cleanup.</p>
                <div class="orphan-metric-table">
                    <table class="ui compact celled table" if={getOrphanBreakdown('bucket').length}>
                        <thead><tr><th>Bucket</th><th>Total bucket size</th><th>Total objects</th><th>Scanned objects</th><th>Scanned size</th><th>Orphan files detected</th><th>Remaining to process</th><th>Deleted</th></tr></thead>
                        <tbody><tr each={metric in getOrphanBreakdown('bucket')}>
                            <td>{metric.name}</td><td>{metric.total_size}</td><td>{metric.total_count}</td><td>{metric.scanned_count}</td><td>{metric.scanned_size}</td><td>{metric.initial}</td><td>{metric.remaining}</td><td>{metric.deleted}</td>
                        </tr></tbody>
                    </table>
                    <p if={!getOrphanBreakdown('bucket').length}>Bucket metrics unavailable.</p>
                </div>
                <h4 class="ui dividing header">Storage by prefix</h4>
                <div class="orphan-metric-table">
                    <table class="ui compact celled table" if={getOrphanBreakdown('prefix').length}>
                        <thead><tr><th>Prefix</th><th>Scanned objects</th><th>Scanned size</th><th>Orphan files detected</th><th>Remaining to process</th><th>Deleted</th></tr></thead>
                        <tbody><tr each={metric in getOrphanBreakdown('prefix')}>
                            <td>{metric.name}</td><td>{metric.scanned_count}</td><td>{metric.scanned_size}</td><td>{metric.initial}</td><td>{metric.remaining}</td><td>{metric.deleted}</td>
                        </tr></tbody>
                    </table>
                    <p if={!getOrphanBreakdown('prefix').length}>Prefix metrics unavailable.</p>
                </div>
                <h4 class="ui dividing header">Cleanup outcomes</h4>
                <p>Candidate outcomes for this scan only. Deleted sizes are logical object sizes, not physical space reclaimed. Other scans may have overlapping candidates.</p>
                <div class="orphan-metric-grid">
                    <div class="orphan-metric-card" each={metric in getOrphanCleanupMetrics()}>
                        <div class="orphan-metric-label">{metric.label}</div><div class="orphan-metric-value">{metric.value}</div><div class="orphan-metric-note">{metric.note}</div>
                    </div>
                </div>
                <h4 class="ui dividing header">Scan duration</h4>
                <div class="orphan-metric-grid">
                    <div class="orphan-metric-card" each={metric in getOrphanPerformance()}>
                        <div class="orphan-metric-label">{metric.label}</div><div class="orphan-metric-value">{metric.value}</div>
                    </div>
                </div>
                <h4 class="ui dividing header">Orphan files remaining to process</h4>
                <div if={getOrphanRemainingCount() == null} class="ui warning message">Remaining candidate count unavailable. Run a new scan.</div>
                <div if={getOrphanRemainingCount() === 0}
                    class="ui positive message">
                    No remaining cleanup candidates for this scan.
                </div>
                <div if={getOrphanRemainingCount() > 0}>
                    <p>
                        Showing {orphan_scan_result.orphaned_preview.length}
                        cleanup candidates out of
                        {getOrphanRemainingCount()}.
                    </p>
                    <div class="ui form">
                        <div class="field">
                            <label>Cleanup file type</label>
                            <select class="ui dropdown" onchange={onOrphanCleanupPrefixChange} disabled={!orphan_scan_can_cleanup || orphanActionsBlocked()}>
                                <option value="" selected={!orphan_cleanup_prefix}>Select file type</option>
                                <option each={prefix in getOrphanCleanupPrefixes()} value={prefix} selected={prefix === orphan_cleanup_prefix}>{prefix}</option>
                            </select>
                        </div>
                        <button type="button" class="ui red button" onclick={startPrefixOrphanCleanup}
                            disabled={!orphan_scan_can_cleanup || orphanActionsBlocked() || !orphan_cleanup_prefix}>
                            <i class="trash icon"></i> Delete by prefix
                        </button>
                    </div>
                    <!-- Actions above the file list -->
                    <div class="orphan-cleanup-toolbar">
                        <div class="ui checkbox">
                            <input
                                type="checkbox"
                                checked={orphan_all_preview_selected}
                                onchange={toggleAllOrphanSelection}
                                disabled={!orphan_scan_can_cleanup || orphanActionsBlocked()}
                            >
                            <label>Select all displayed</label>
                        </div>
                        <span>
                            {orphan_selected_count} selected
                        </span>
                        <button
                            type="button"
                            class="ui orange button {loading: orphan_cleanup_running}"
                            onclick={startSelectedOrphanCleanup}
                            disabled={
                                !orphan_scan_can_cleanup ||
                                orphan_cancel_pending ||
                        orphan_jobs_loading ||
                                orphan_jobs_error ||
                                orphan_cleanup_running ||
                                orphan_scan_running ||
                                orphan_jobs_polling ||
                                orphan_scan_importing ||
                                orphan_selected_count === 0
                            }>
                            <i class="check square outline icon"></i>
                            Delete selected ({orphan_selected_count})
                        </button>
                        <button
                            type="button"
                            class="ui red button {loading: orphan_cleanup_running}"
                            onclick={startAllOrphanCleanup}
                            disabled={
                                !orphan_scan_can_cleanup ||
                                orphan_cancel_pending ||
                        orphan_jobs_loading ||
                                orphan_jobs_error ||
                                orphan_cleanup_running ||
                                orphan_jobs_polling ||
                                orphan_scan_importing ||
                                orphan_scan_running
                            }>
                            <i class="trash icon"></i>
                            Delete all remaining ({getOrphanRemainingCount()})
                        </button>
                    </div>
                    <table class="ui celled compact table">
                        <thead>
                            <tr>
                                <th class="collapsing">Select</th>
                                <th>Bucket</th>
                                <th>Object key</th>
                                <th>Size</th>
                                <th>Last modified</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr each={file in orphan_scan_result.orphaned_preview}>
                                <td class="collapsing">
                                    <input
                                        type="checkbox"
                                        checked={isOrphanSelected(file)}
                                        onchange={toggleOrphanSelection}
                                        data-bucket={file.bucket}
                                        data-key={file.key}
                                        disabled={!orphan_scan_can_cleanup || orphanActionsBlocked()}
                                    >
                                </td>
                                <td>{file.bucket}</td>
                                <td class="orphan-object-key">{file.key}</td>
                                <td>{orphanMetricBytes(file.size)}</td>
                                <td>{pretty_date(file.last_modified)}</td>
                            </tr>
                        </tbody>
                    </table>
                </div>
            </div>
        </div>
    </div>
    <script>
        var self = this
        /*---------------------------------------------------------------------
         Init
        ---------------------------------------------------------------------*/
        self.current_view = "overview";
        self.currentAnalyticsTab = "overview";
        self.currentStorageTab = "usage-history";
        /****** Orphan files scanner *****/
        self.orphan_cancel_pending = false;
        self.orphan_allowed_prefixes = [];
        self.orphan_scan_prefix = null;
        self.orphan_scan_result_prefix = null;
        self.orphan_cleanup_prefix = null;
        self.orphan_active_cleanup_prefix = null;
        self.orphan_last_cleanup_id = null;
        self.orphan_grace_period = 7;
        self.orphan_grace_unit = "days";
        self.orphan_scan_running = false;
        self.orphan_scan_status = null;
        self.orphan_scan_error = null;
        self.orphan_scan_result = null;
        self.orphan_scan_task_id = null;
        self.orphan_scan_poll_timer = null;
        self.orphan_scan_destroyed = false;
        self.orphan_jobs_loading = true;
        self.orphan_jobs_error = null;
        self.orphan_jobs_poll_timer = null;
        self.orphan_jobs_polling = false;
        self.orphan_last_scan = null;
        self.orphan_scan_importing = false;
        self.orphan_scan_can_cleanup = false;
        self.orphan_history_open = false;
        self.orphan_history_loading = false;
        self.orphan_history_error = null;
        self.orphan_history_rows = [];
        self.orphan_history_page = 1;
        self.orphan_history_count = 0;
        self.orphan_history_next = false;
        self.orphan_history_previous = false;
        self.orphan_history_prefix = "";
        self.orphan_history_order = "-created_at";
        /****** Orphan files cleanup *****/
        self.orphan_selected_objects = {};
        self.orphan_selected_count = 0;
        self.orphan_all_preview_selected = false;
        self.orphan_cleanup_running = false;
        self.orphan_cleanup_status = null;
        self.orphan_cleanup_error = null;
        self.orphan_cleanup_result = null;
        self.orphan_cleanup_task_id = null;
        self.orphan_cleanup_poll_timer = null;
        self.isDataReloadNeeded = {
            "overview": true,
            "storage": {
                "usageHistory": true,
                "competitionsUsage": true,
                "usersUsage": true,
            }
        };
        self.time_unit = 'month';
        let datetime = luxon.DateTime;
        self.start_date = datetime.local(datetime.local().year);
        self.end_date = datetime.local();
        self.start_date_string = self.start_date.toISODate();
        self.end_date_string = self.end_date.toISODate();
        self.colors = ["#36a2eb", "#ff6384", "#4bc0c0", "#ff9f40", "#9966ff", "#ffcd56", "#c9cbcf"];
        /****** Overview *****/
        self.competitionsChart;
        self.submissionsChart;
        self.usersChart;
        self.competitions_data;
        self.submissions_data;
        self.users_data;
        /****** Storage *****/
        self.one("mount", function () {
            // Semantic UI
            $('.tabular.menu .item', self.root).tab();
            $('.no-segment.menu .item', self.root).tab();
            self.shortcut_dropdown = $(self.refs.date_shortcut_dropdown);
            self.resolution_dropdown = $(self.refs.chart_resolution_dropdown);
            self.shortcut_dropdown.dropdown({
                onChange: function(value, text, item) {
                    if (value === 'custom') {
                        $(self.refs.start_date_selection_container).removeClass('hidden')
                        $(self.refs.end_date_selection_container).removeClass('hidden')
                    } else {
                        $(self.refs.start_date_selection_container).addClass('hidden')
                        $(self.refs.end_date_selection_container).addClass('hidden')
                        self.time_range_shortcut(value)
                    }
                }
            });
            self.resolution_dropdown.dropdown({
                onChange: function(value, text, item) {
                    self.update_chart_resolution(value)
                }
            });
            /*---------------------------------------------------------------------
             Calendar Setup
            ---------------------------------------------------------------------*/
            let general_calendar_options = {
                type: 'date',
                // Sets the format of the placeholder date string to YYYY-MM-DD
                formatter: {
                   date: function (date, settings) {
                       return datetime.fromJSDate(date).toISODate();
                   }
                },
            };
            let start_specific_options = {
                endCalendar: $(self.refs.end_calendar),
                onChange: function(date, text) {
                    self.start_date = datetime.fromJSDate(date)
                    self.start_date_string = self.start_date.toISODate();
                    self.update({start_date_string: self.start_date_string});
                    let end_date = $(self.refs.end_calendar).calendar('get date')
                    if (!!end_date && date > end_date) {
                        $(self.refs.end_calendar).calendar('set date', date, true, true);
                        toastr.error("Start date must be before end date.");
                    } else {
                        self.isDataReloadNeeded["overview"] = true;
                        Object.keys(self.isDataReloadNeeded["storage"]).forEach(v => self.isDataReloadNeeded["storage"][v] = true);
                        if (self.currentAnalyticsTab == "overview") {
                            self.update_analytics(self.start_date, self.end_date, self.time_unit);
                        }
                    }
                }
            };
            let end_specific_options = {
                startCalendar: $(self.refs.start_calendar),
                onChange: function(date, text) {
                    if (date) {
                        self.end_date = datetime.fromJSDate(date)
                        self.end_date_string = self.end_date.toISODate();
                        self.update({end_date_string: self.end_date_string});
                    }
                    self.isDataReloadNeeded["overview"] = true;
                    Object.keys(self.isDataReloadNeeded["storage"]).forEach(v => self.isDataReloadNeeded["storage"][v] = true);
                    if (self.currentAnalyticsTab == "overview") {
                        self.update_analytics(self.start_date, self.end_date, self.time_unit);
                    }
                },
            }
            let start_calendar_options = _.assign({}, general_calendar_options, start_specific_options)
            let end_calendar_options = _.assign({}, general_calendar_options, end_specific_options)
            $(self.refs.start_calendar).calendar(start_calendar_options);
            $(self.refs.end_calendar).calendar(end_calendar_options);
            /*---------------------------------------------------------------------
             Chart Setup
            ---------------------------------------------------------------------*/
            self.competitionsChart = new Chart($(self.refs.competition_chart), create_chart_config('# of Competitions'));
            self.submissionsChart = new Chart($(self.refs.submission_chart), create_chart_config('# of Submissions'));
            self.usersChart = new Chart($(self.refs.user_chart), create_chart_config('# of Users Joined'));
            /*---------------------------------------------------------------------
             Tabs
            ---------------------------------------------------------------------*/
            $('.top.menu.analytics .item').tab({'onVisible': this.onAnalyticsTabChange});
            $('.storage .top.menu .item').tab({'onVisible': this.onStorageTabChange});
            // Default selected tabs
            $('.top.menu.analytics .item').tab('change tab', 'overview');
            $('.storage .top.menu .item').tab('change tab', 'usage-history');
            /*---------------------------------------------------------------------
             Initialization
            ---------------------------------------------------------------------*/
            self.update_analytics(self.start_date, null, self.time_unit);
            self.time_range_shortcut("month");
            self.update_chart_resolution("day");
            self.restoreOrphanJobs();
        })
        self.on("unmount", function() {
            self.orphan_scan_destroyed = true;
            self.clearOrphanScanTimer();
            self.clearOrphanCleanupTimer();
            self.clearOrphanJobsTimer();
        });
        /*---------------------------------------------------------------------
         Methods
        ---------------------------------------------------------------------*/
        function create_chart_config(label) {
            return {
                type: 'line',
                data: {
                    datasets: [{
                        label: label,
                        data: null,
                        backgroundColor: 'rgba(54, 162, 235, 0.2)',
                        borderColor:'rgba(54, 162, 235, 1)',
                        borderWidth: 1,
                        lineTension: 0,
                    }],
                },
                options: {
                    scales: {
                        xAxes: [{
                            type: 'time',
                            time: {
                                unit: 'month'
                            }
                        }],
                        yAxes: [{
                            ticks: {
                                beginAtZero: true,
                                stepSize: 1,
                            }
                        }]
                    }
                }
            }
        }
        function build_chart_data(data, day_resolution, csv_format) {
            let chart_data = _.map(data, data_point => {
                let d = new Date(data_point._datefield)
                d.setDate(d.getDate() + 1)
                return {
                    x: d,
                    y: data_point.count,
                }
            })
            chart_data.sort(function(a,b) {
                return a.x - b.x
            })
            return chart_data
         }
        function update_chart(chart, data, day_resolution) {
            chart.data.datasets[0].data = build_chart_data(data, day_resolution, false)
            chart.update()
        }
        self.orphanMetricNumber = function(value, suffix) {
            if (value == null || value === "" || !Number.isFinite(Number(value))) return "N/A";
            return Number(value).toLocaleString(undefined, {maximumFractionDigits: 2}) + (suffix || "");
        };
        self.orphanMetricBytes = function(value) {
            if (value == null || value === "" || !Number.isFinite(Number(value)) || Number(value) < 0) return "N/A";
            const bytes = Number(value);
            const units = ["B", "KiB", "MiB", "GiB", "TiB", "PiB"];
            const index = bytes < 1024 ? 0 : Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
            return self.orphanMetricNumber(bytes / Math.pow(1024, index)) + " " + units[index];
        };
        self.getOrphanOriginalSummary = function() {
            const report = self.orphan_scan_result || {};
            return report.original_summary || report.summary || {};
        };
        self.orphanMetricRatio = function(value, total) {
            return value == null || total == null || Number(total) <= 0 ? "N/A" : self.orphanMetricNumber(Number(value) / Number(total) * 100, "%");
        };
        self.getOrphanRemainingCount = function() {
            const cleanup = (self.orphan_scan_result || {}).cleanup_summary || {};
            return cleanup.remaining_count == null ? null : Number(cleanup.remaining_count);
        };
        self.getOrphanOverview = function() {
            const report = self.orphan_scan_result || {};
            const initial = self.getOrphanOriginalSummary();
            const cleanup = report.cleanup_summary || {};
            const buckets = report.by_bucket || {};
            const cards = Object.keys(buckets).sort().map(function(name) {
                const row = buckets[name] || {};
                return {label: "Total bucket size — " + name, value: self.orphanMetricBytes(row.total_size), note: row.total_size == null ? "Not available — run a new scan" : self.orphanMetricNumber(row.total_count, " objects at scan time")};
            });
            if (!cards.length) cards.push({label: "Total bucket size", value: self.orphanMetricBytes(initial.total_size), note: initial.total_size == null ? "Not available — run a new scan" : self.orphanMetricNumber(initial.total_count, " objects at scan time")});
            return cards.concat([
                {label: "Scanned files", value: self.orphanMetricBytes(initial.scanned_size), note: self.orphanMetricNumber(initial.scanned_count, " files")},
                {label: "Orphan files detected", value: self.orphanMetricBytes(initial.orphaned_size), note: self.orphanMetricNumber(initial.orphaned_count, " files")},
                {label: "Orphan files deleted", value: self.orphanMetricBytes(cleanup.deleted_size), note: self.orphanMetricNumber(cleanup.deleted_count, " files")},
                {label: "Orphan files remaining to process", value: self.orphanMetricBytes(cleanup.remaining_size), note: self.orphanMetricNumber(cleanup.remaining_count, " files")}
            ]);
        };
        self.getOrphanComposition = function() {
            const initial = self.getOrphanOriginalSummary();
            return [["Referenced", "referenced", "orphan-bar-referenced"], ["Orphan files detected", "orphaned", "orphan-bar-orphaned"], ["Protected by grace period", "recent_unreferenced", "orphan-bar-recent"]].map(function(item) {
                const value = initial[item[1] + "_size"];
                const total = Number(initial.scanned_size);
                const width = total > 0 && value != null ? Math.max(0, Math.min(100, Number(value) / total * 100)) : 0;
                return {label: item[0], css: item[2], ratio: self.orphanMetricRatio(value, initial.scanned_size), style: "width:" + width + "%"};
            });
        };
        self.getOrphanStatistics = function() {
            const initial = self.getOrphanOriginalSummary();
            return [["Scanned files", "scanned"], ["Referenced files", "referenced"], ["Orphan files detected", "orphaned"], ["Protected by grace period", "recent_unreferenced"], ["Missing files", "missing"]].map(function(item) {
                const size = item[1] === "missing" ? null : initial[item[1] + "_size"];
                return {label: item[0], count: self.orphanMetricNumber(initial[item[1] + "_count"]), size: self.orphanMetricBytes(size), ratio: self.orphanMetricRatio(size, initial.scanned_size)};
            });
        };
        self.getOrphanBreakdown = function(type) {
            const report = self.orphan_scan_result || {};
            const original = report["by_" + type] || {};
            const cleanup = report["cleanup_by_" + type] || {};
            const remaining = type === "prefix" ? report.orphaned_by_prefix || {} : {};
            const names = Object.keys(Object.assign({}, original, cleanup, remaining)).sort();
            function pair(count, size) { return self.orphanMetricNumber(count) + " / " + self.orphanMetricBytes(size); }
            return names.map(function(name) {
                const a = original[name] || {}, c = cleanup[name] || {}, r = remaining[name] || {};
                return {name: name, total_size: self.orphanMetricBytes(a.total_size), total_count: self.orphanMetricNumber(a.total_count), scanned_count: self.orphanMetricNumber(a.scanned_count), scanned_size: self.orphanMetricBytes(a.scanned_size), initial: pair(a.orphaned_count, a.orphaned_size), remaining: pair(c.remaining_count == null ? r.count : c.remaining_count, c.remaining_size == null ? r.size : c.remaining_size), deleted: pair(c.deleted_count, c.deleted_size)};
            });
        };
        self.getOrphanCleanupMetrics = function() {
            const report = self.orphan_scan_result || {};
            const c = report.cleanup_summary || {};
            return [["Deleted", "deleted"], ["Skipped", "skipped"], ["Pending", "pending"], ["Failed — can retry", "failed"]].map(function(item) {
                return {label: item[0], value: self.orphanMetricBytes(c[item[1] + "_size"]), note: self.orphanMetricNumber(c[item[1] + "_count"], " objects")};
            });
        };
        self.getOrphanPerformance = function() {
            const p = (self.orphan_scan_result || {}).performance || {};
            return [{label: "Scan duration", value: self.orphanMetricNumber(p.duration_seconds, " s")}];
        };
        self.pretty_bytes = function(bytes) {
            if (bytes === null || bytes === undefined) {
                return "-";
            }
            if (bytes === 0) {
                return "0 B";
            }
            const units = ["B", "KB", "MB", "GB", "TB"];
            const index = Math.min(
                Math.floor(Math.log(bytes) / Math.log(1024)),
                units.length - 1
            );
            if (index === 0) {
                return bytes + " B";
            }
            return (bytes / Math.pow(1024, index)).toFixed(2) + " " + units[index];
        };
        self.update_analytics = function (start, end, time_unit) {
            if (!end) {
                end = datetime.local()
            }
            // Django's __range is exclusive of the end date, so it must be incremented by one day to include it.
            let date_parameters = {
                start_date: start.toISODate(),
                end_date: end.plus({day: 1}).toISODate(),
                time_unit: time_unit,
            }
            CODALAB.api.get_analytics(date_parameters)
                .done(function (data) {
                    let time_unit = data.time_unit === 'day'
                    update_chart(self.competitionsChart, data.competitions_data, time_unit)
                    update_chart(self.submissionsChart, data.submissions_data, time_unit)
                    update_chart(self.usersChart, data.users_data, time_unit)
                    self.competitions_data = data.competitions_data
                    self.submissions_data = data.submissions_data
                    self.users_data = data.users_data
                    self.update({
                        users_total: data.registered_user_count,
                        competitions: data.competition_count,
                        competitions_published: data.competitions_published_count,
                        start_date_string: data.start_date,
                        end_date_string: data.end_date,
                        submissions_made: data.submissions_made_count,
                    });
                    self.isDataReloadNeeded["overview"] = false;
                })
                .fail(function (a, b, c) {
                    toastr.error("Could not load analytics data...")
                })
        }
        self.onAnalyticsTabChange = function (tabName) {
            self.currentAnalyticsTab = tabName;
            if (tabName == "overview") {
                self.current_view = self.currentAnalyticsTab;
                self.update({current_view: self.currentAnalyticsTab});
            } else if (tabName == "storage") {
                self.current_view = self.currentStorageTab;
                self.update({current_view: self.currentStorageTab});
            }
            if (tabName == "overview" && self.isDataReloadNeeded["overview"]) {
                self.update_analytics(self.start_date, self.end_date, self.time_unit);
            }
        };
        self.onStorageTabChange = function(tabName) {
            self.currentStorageTab = tabName;
            if (self.current_view != "overview") {
                self.current_view = self.currentStorageTab;
                self.update({current_view: self.currentStorageTab});
            }
        }
        // Shortcut buttons
        self.time_range_shortcut = function(unit_selection) {
            self.end_date = datetime.local();
            let diffs = {
                month: {months: 1},
                week: {days: 6},
                year: {years: 1},
            }
            self.start_date = self.end_date.minus(diffs[unit_selection]);
            self.shortcut_dropdown.dropdown('set selected', unit_selection);
            self.time_unit = 'day';
            self.start_date_string = self.start_date.toISODate();
            self.end_date_string = self.end_date.toISODate();
            if (unit_selection !== 'year') {
                self.resolution_dropdown.dropdown('set selected', 'day');
            } else {
                self.time_unit = 'month';
                self.resolution_dropdown.dropdown('set selected', 'month');
            }
            self.update({start_date_string: self.start_date_string, end_date_string: self.end_date_string, time_unit: self.time_unit});
            self.isDataReloadNeeded["overview"] = true;
            Object.keys(self.isDataReloadNeeded["storage"]).forEach(v => self.isDataReloadNeeded["storage"][v] = true);
            if (self.currentAnalyticsTab == "overview") {
                self.update_analytics(self.start_date, self.end_date, self.time_unit);
            }
        }
        // Chart Units (Months, Weeks, Days)
        self.update_chart_resolution = function(unit_selection) {
            self.time_unit = unit_selection;
            self.update({time_unit: self.time_unit});
            self.resolution_dropdown.dropdown('set selected', unit_selection);
            self.competitionsChart.options.scales.xAxes[0].time.unit = unit_selection;
            self.submissionsChart.options.scales.xAxes[0].time.unit = unit_selection;
            self.usersChart.options.scales.xAxes[0].time.unit = unit_selection;
            self.competitionsChart.update();
            self.submissionsChart.update();
            self.usersChart.update();
            self.isDataReloadNeeded["overview"] = true;
            Object.keys(self.isDataReloadNeeded["storage"]).forEach(v => self.isDataReloadNeeded["storage"][v] = true);
            if (self.currentAnalyticsTab == "overview") {
                self.update_analytics(self.start_date, self.end_date, self.time_unit);
            }
            self.update();
        }
        self.onOrphanGracePeriodChange = function(event) {
            self.orphan_grace_period = event.target.value;
        };
        self.onOrphanGraceUnitChange = function(event) {
            self.orphan_grace_unit = event.target.value;
        };
        self.canCancelOrphanJob = function() {
            const status = self.orphan_scan_running ? self.orphan_scan_status : self.orphan_cleanup_status;
            const taskId = self.orphan_scan_running ? self.orphan_scan_task_id : self.orphan_cleanup_task_id;
            return !self.orphan_cancel_pending && !!taskId &&
                (self.orphan_scan_running || self.orphan_cleanup_running) &&
                ["PENDING", "STARTED", "PROGRESS"].indexOf(status) !== -1;
        };
        self.cancelOrphanJob = function(event) {
            if (event) event.preventDefault();
            if (!self.canCancelOrphanJob()) return;
            const scan = self.orphan_scan_running;
            const taskId = scan ? self.orphan_scan_task_id : self.orphan_cleanup_task_id;
            if (!window.confirm(scan ? "Stop the current scan?" :
                "Stop the current cleanup? Files already deleted will not be restored.")) return;
            self.orphan_cancel_pending = true;
            self.update();
            CODALAB.api.cancel_orphan_files_job(taskId)
                .done(function(data) {
                    if (self.orphan_scan_destroyed) return;
                    // Do not overwrite a terminal status received by polling.
                    if (scan ? self.orphan_scan_running && self.orphan_scan_task_id === taskId :
                        self.orphan_cleanup_running && self.orphan_cleanup_task_id === taskId) {
                        if (data.status === "CANCELLING" || data.status === "CANCELLED") {
                            if (scan) self.orphan_scan_status = "CANCELLING";
                            else self.orphan_cleanup_status = "CANCELLING";
                        }
                    }
                })
                .fail(function(xhr) {
                    if (self.orphan_scan_destroyed) return;
                    toastr.warning((xhr.responseJSON && xhr.responseJSON.detail) ||
                        "Could not confirm cancellation. Checking job status...");
                })
                .always(function() {
                    if (self.orphan_scan_destroyed) return;
                    self.orphan_cancel_pending = false;
                    self.update();
                });
        };
        self.orphanActionsBlocked = function() {
            return self.orphan_cancel_pending || self.orphan_jobs_loading || self.orphan_jobs_polling ||
                self.orphan_jobs_error || self.orphan_scan_importing ||
                self.orphan_scan_running || self.orphan_cleanup_running;
        };
        self.getOrphanCleanupPrefixes = function() {
            return self.orphan_allowed_prefixes.filter(function(prefix) {
                return !self.orphan_scan_result_prefix || prefix === self.orphan_scan_result_prefix;
            });
        };
        self.onOrphanScanPrefixChange = function(event) {
            self.orphan_scan_prefix = event.target.value || null;
        };
        self.onOrphanCleanupPrefixChange = function(event) {
            self.orphan_cleanup_prefix = event.target.value || null;
        };
        self.setOrphanScanResult = function(data) {
            self.orphan_scan_result = data.result;
            self.orphan_scan_can_cleanup = data.can_cleanup === true;
            self.orphan_scan_result_prefix = data.prefix || null;
            self.orphan_cleanup_prefix = self.orphan_scan_result_prefix;
        };
        self.clearOrphanScanTimer = function() {
            if (self.orphan_scan_poll_timer !== null) {
                clearTimeout(self.orphan_scan_poll_timer);
                self.orphan_scan_poll_timer = null;
            }
        };
        self.startOrphanScan = function(event) {
            if (event) {
                event.preventDefault();
            }
            if (
                self.orphan_cancel_pending ||
                self.orphan_jobs_loading ||
                self.orphan_jobs_polling ||
                self.orphan_jobs_error ||
                self.orphan_scan_importing ||
                self.orphan_scan_running ||
                self.orphan_cleanup_running
            ) {
                return;
            }
            const graceValue = Number(self.orphan_grace_period);
            const multipliers = {
                days: 1,
                months: 30,
                years: 365
            };
            const multiplier = multipliers[self.orphan_grace_unit];
            const gracePeriod = graceValue * multiplier;
            if (
                self.orphan_grace_period === "" ||
                !Number.isInteger(graceValue) ||
                !multiplier
            ) {
                toastr.error("Invalid grace period.");
                return;
            }
            if (
                !Number.isInteger(gracePeriod) ||
                gracePeriod < 0 ||
                gracePeriod > 3650
            ) {
                toastr.error("Grace period must be between 0 and 3650 days.");
                return;
            }
            self.clearOrphanJobsTimer();
            self.clearOrphanScanTimer();
            self.orphan_history_open = false;
            self.orphan_scan_running = true;
            self.orphan_scan_status = "PENDING";
            self.orphan_scan_error = null;
            self.orphan_scan_result = null;
            self.orphan_scan_task_id = null;
            self.orphan_selected_objects = {};
            self.orphan_selected_count = 0;
            self.orphan_all_preview_selected = false;
            self.orphan_cleanup_result = null;
            self.orphan_cleanup_error = null;
            self.orphan_cleanup_status = null;
            self.update();
            CODALAB.api.start_orphan_files_scan(gracePeriod, self.orphan_scan_prefix)
                .done(function(data) {
                    if (self.orphan_scan_destroyed) return;
                    self.orphan_scan_task_id = data.task_id;
                    self.orphan_scan_prefix = data.prefix || null;
                    self.orphan_scan_status = data.status || "PENDING";
                    self.update();
                    self.pollOrphanScan();
                })
                .fail(function(xhr) {
                    if (self.orphan_scan_destroyed) return;
                    self.orphan_scan_running = false;
                    self.orphan_scan_status = null;
                    if (xhr.status === 409) {
                        self.orphan_scan_error = null;
                        toastr.warning(
                            "Another orphan files operation is already running."
                        );
                    } else {
                        self.orphan_scan_error =
                            (xhr.responseJSON && xhr.responseJSON.detail) ||
                            "Could not start orphan files scan.";
                    }
                    self.update();
                    self.restoreOrphanJobs();
                });
        };
        self.pollOrphanScan = function() {
            if (
                self.orphan_scan_destroyed ||
                !self.orphan_scan_running ||
                !self.orphan_scan_task_id
            ) {
                return;
            }
            CODALAB.api.get_orphan_files_scan_status(self.orphan_scan_task_id)
                .done(function(data) {
                    if (self.orphan_scan_destroyed) return;
                    self.orphan_scan_error = null;
                    if (self.orphan_scan_status !== "CANCELLING" ||
                        ["PENDING", "STARTED", "PROGRESS"].indexOf(data.status) === -1) {
                        self.orphan_scan_status = data.status;
                    }
                    if (data.status === "SUCCESS") {
                        self.orphan_scan_running = false;
                        self.setOrphanScanResult(data);
                        self.clearOrphanScanTimer();
                        self.resetOrphanSelection();
                        self.update();
                        self.restoreOrphanJobs();
                    } else if (data.status === "CANCELLED") {
                        self.orphan_scan_running = false;
                        self.clearOrphanScanTimer();
                        self.resetOrphanSelection();
                        self.orphan_scan_result = null;
                        self.update();
                        self.restoreOrphanJobs();
                    } else if (
                        data.status === "FAILURE" ||
                        data.status === "REVOKED"
                    ) {
                        self.orphan_scan_running = false;
                        self.orphan_scan_error =
                            data.error || "Orphan files scan failed.";
                        self.clearOrphanScanTimer();
                        self.update();
                        self.restoreOrphanJobs();
                    } else {
                        self.update();
                        self.scheduleOrphanScanPoll();
                    }
                })
                .fail(function(xhr) {
                    if (self.orphan_scan_destroyed) return;
                    self.clearOrphanScanTimer();
                    if (xhr.status === 404) {
                        self.orphan_scan_running = false;
                        self.orphan_scan_task_id = null;
                        self.orphan_scan_status = null;
                        self.orphan_scan_result = null;
                        self.orphan_scan_error = "The scan job no longer exists.";
                        self.resetOrphanSelection();
                        self.update();
                        self.restoreOrphanJobs();
                        return;
                    }
                    if (xhr.status === 401 || xhr.status === 403) {
                        self.orphan_scan_error =
                            "Access denied. Reload the page after signing in.";
                        self.update();
                        return;
                    }
                    self.orphan_scan_error =
                        "Connection lost. Retrying scan status...";
                    self.update();
                    self.scheduleOrphanScanPoll();
                });
        };
        self.scheduleOrphanScanPoll = function() {
            self.clearOrphanScanTimer();
            if (self.orphan_scan_destroyed || !self.orphan_scan_running) {
                return;
            }
            self.orphan_scan_poll_timer = setTimeout(function() {
                self.orphan_scan_poll_timer = null;
                self.pollOrphanScan();
            }, self.orphan_scan_status === "CANCELLING" ? 2000 : 10000);
        };
        self.orphanObjectId = function(bucket, key) {
            return JSON.stringify([bucket, key]);
        };
        self.isOrphanSelected = function(file) {
            return !!self.orphan_selected_objects[
                self.orphanObjectId(file.bucket, file.key)
            ];
        };
        self.refreshOrphanSelection = function() {
            const files = self.orphan_scan_result
                ? self.orphan_scan_result.orphaned_preview
                : [];
            self.orphan_selected_count = files.filter(
                file => self.isOrphanSelected(file)
            ).length;
            self.orphan_all_preview_selected =
                files.length > 0 &&
                self.orphan_selected_count === files.length;
            self.update();
        };
        self.toggleOrphanSelection = function(event) {
            const bucket = event.target.getAttribute("data-bucket");
            const key = event.target.getAttribute("data-key");
            const id = self.orphanObjectId(bucket, key);
            if (event.target.checked) {
                self.orphan_selected_objects[id] = {bucket, key};
            } else {
                delete self.orphan_selected_objects[id];
            }
            self.refreshOrphanSelection();
        };
        self.toggleAllOrphanSelection = function(event) {
            const checked = event.target.checked;
            const files = self.orphan_scan_result.orphaned_preview;
            files.forEach(function(file) {
                const id = self.orphanObjectId(file.bucket, file.key);
                if (checked) {
                    self.orphan_selected_objects[id] = {
                        bucket: file.bucket,
                        key: file.key
                    };
                } else {
                    delete self.orphan_selected_objects[id];
                }
            });
            self.refreshOrphanSelection();
        };
        self.clearOrphanJobsTimer = function() {
            if (self.orphan_jobs_poll_timer !== null) {
                clearTimeout(self.orphan_jobs_poll_timer);
                self.orphan_jobs_poll_timer = null;
            }
        };
        self.scheduleOrphanJobsPoll = function() {
            self.clearOrphanJobsTimer();
            if (self.orphan_scan_destroyed) {
                return;
            }
            self.orphan_jobs_poll_timer = setTimeout(function() {
                self.orphan_jobs_poll_timer = null;
                self.restoreOrphanJobs();
            }, 5000);
        };
        self.resetOrphanSelection = function() {
            self.orphan_selected_objects = {};
            self.orphan_selected_count = 0;
            self.orphan_all_preview_selected = false;
        };
        self.restoreOrphanJobs = function() {
            if (
                self.orphan_scan_destroyed ||
                (self.orphan_jobs_loading && !!self.orphan_scan_result) ||
                self.orphan_jobs_polling ||
                self.orphan_scan_importing ||
                self.orphan_scan_running ||
                self.orphan_cleanup_running
            ) {
                return;
            }
            self.clearOrphanJobsTimer();
            self.orphan_jobs_polling = true;
            self.update();
            CODALAB.api.get_current_orphan_files_job()
                .done(function(data) {
                    if (self.orphan_scan_destroyed) return;
                    self.orphan_jobs_loading = false;
                    self.orphan_jobs_error = null;
                    // A local job may have started during the request.
                    if (
                        self.orphan_scan_running ||
                        self.orphan_cleanup_running
                    ) {
                        return;
                    }
                    self.orphan_allowed_prefixes = Array.isArray(data.allowed_prefixes) ? data.allowed_prefixes : [];
                    self.orphan_last_scan = data.last_scan || null;
                    const previousCleanup = self.orphan_last_cleanup_id;
                    const lastCleanup = data.last_cleanup || null;
                    self.orphan_last_cleanup_id = lastCleanup ? lastCleanup.task_id : null;
                    const job = data.active_job;
                    if (!job) {
                        if (self.orphan_scan_result) {
                            if (!self.orphan_scan_can_cleanup) self.resetOrphanSelection();
                            if (lastCleanup && lastCleanup.task_id !== previousCleanup &&
                                lastCleanup.task_id !== self.orphan_cleanup_task_id &&
                                lastCleanup.source_scan_task_id === self.orphan_scan_task_id) {
                                self.orphan_scan_can_cleanup = false;
                                self.refreshOrphanScanResult();
                            }
                        }
                        return;
                    }
                    self.orphan_history_open = false;
                    self.orphan_grace_period = job.grace_period_days;
                    self.orphan_grace_unit = "days";
                    self.orphan_scan_error = null;
                    self.orphan_cleanup_error = null;
                    self.orphan_cleanup_result = null;
                    self.resetOrphanSelection();
                    if (job.job_type === "scan") {
                        self.orphan_scan_prefix = job.prefix || null;
                        self.orphan_scan_task_id = job.task_id;
                        self.orphan_scan_status = job.status;
                        self.orphan_scan_running = true;
                        self.orphan_scan_result = null;
                        self.orphan_cleanup_task_id = null;
                        self.orphan_cleanup_status = null;
                        self.update();
                        self.pollOrphanScan();
                    } else if (job.job_type === "cleanup") {
                        self.orphan_active_cleanup_prefix = job.prefix || null;
                        self.orphan_cleanup_task_id = job.task_id;
                        self.orphan_cleanup_status = job.status;
                        self.orphan_cleanup_running = true;
                        // Keep only the scan already followed by this page
                        // if it is the source of the active cleanup.
                        if (
                            self.orphan_scan_task_id !==
                            job.source_scan_task_id
                        ) {
                            self.orphan_scan_result = null;
                            self.orphan_scan_task_id = null;
                            self.orphan_scan_status = null;
                        }
                        self.update();
                        self.pollOrphanCleanup();
                    }
                })
                .fail(function(xhr) {
                    if (self.orphan_scan_destroyed) return;
                    self.orphan_jobs_loading = false;
                    if (xhr.status === 401 || xhr.status === 403) {
                        self.orphan_jobs_error =
                            "Access denied. Reload the page after signing in.";
                    } else {
                        self.orphan_jobs_error =
                            "Could not synchronize orphan files jobs. Retrying...";
                    }
                })
                .always(function() {
                    self.orphan_jobs_polling = false;
                    if (self.orphan_scan_destroyed) return;
                    self.update();
                    if (
                        !self.orphan_scan_running &&
                        !self.orphan_cleanup_running && !self.orphan_jobs_loading
                    ) {
                        self.scheduleOrphanJobsPoll();
                    }
                });
        };
        self.formatOrphanHistoryDate = function(value) {
            return value ? luxon.DateTime.fromISO(value).toLocaleString(luxon.DateTime.DATETIME_SHORT) : "-";
        };
        self.openOrphanScanHistory = function() {
            if (self.orphanActionsBlocked()) return;
            self.orphan_history_open = true;
            self.fetchOrphanScanHistory(1);
        };
        self.closeOrphanScanHistory = function() {
            self.orphan_history_open = false;
            self.update();
        };
        self.changeOrphanHistoryPrefix = function(event) {
            self.orphan_history_prefix = event.target.value;
            self.fetchOrphanScanHistory(1);
        };
        self.changeOrphanHistoryOrder = function(event) {
            self.orphan_history_order = event.target.value;
            self.fetchOrphanScanHistory(1);
        };
        self.previousOrphanHistoryPage = function() {
            if (self.orphan_history_previous) self.fetchOrphanScanHistory(self.orphan_history_page - 1);
        };
        self.nextOrphanHistoryPage = function() {
            if (self.orphan_history_next) self.fetchOrphanScanHistory(self.orphan_history_page + 1);
        };
        self.fetchOrphanScanHistory = function(page) {
            if (self.orphan_history_loading || self.orphan_scan_destroyed) return;
            self.orphan_history_loading = true;
            self.orphan_history_error = null;
            self.orphan_history_rows = [];
            self.orphan_history_next = false;
            self.orphan_history_previous = false;
            self.update();
            const filters = {page: page, page_size: 20, ordering: self.orphan_history_order};
            if (self.orphan_history_prefix) filters.prefix = self.orphan_history_prefix;
            CODALAB.api.get_orphan_files_scans(filters)
                .done(function(data) {
                    if (self.orphan_scan_destroyed) return;
                    self.orphan_history_rows = data.results || [];
                    self.orphan_history_count = data.count;
                    self.orphan_history_page = page;
                    self.orphan_history_next = !!data.next;
                    self.orphan_history_previous = !!data.previous;
                })
                .fail(function(xhr) {
                    if (self.orphan_scan_destroyed) return;
                    self.orphan_history_error = (xhr.responseJSON && xhr.responseJSON.detail) || "Could not load scan history.";
                })
                .always(function() {
                    self.orphan_history_loading = false;
                    if (!self.orphan_scan_destroyed) self.update();
                });
        };
        self.loadOrphanScan = function(event) {
            if (self.orphanActionsBlocked() || self.orphan_history_loading) return;
            const taskId = event.currentTarget.getAttribute("data-task-id");
            if (!taskId) return;
            self.clearOrphanJobsTimer();
            self.orphan_scan_importing = true;
            self.orphan_scan_error = null;
            self.orphan_history_error = null;
            self.update();
            CODALAB.api.get_orphan_files_scan_status(taskId)
                .done(function(data) {
                    if (self.orphan_scan_destroyed) return;
                    if (data.status !== "SUCCESS" || !data.result) {
                        self.orphan_history_error = "This scan is no longer available.";
                        return;
                    }
                    self.orphan_scan_task_id = taskId;
                    self.orphan_scan_status = data.status;
                    self.setOrphanScanResult(data);
                    self.orphan_scan_prefix = data.prefix || null;
                    self.orphan_grace_period = data.grace_period_days;
                    self.orphan_grace_unit = "days";
                    self.orphan_cleanup_result = null;
                    self.orphan_cleanup_error = null;
                    self.orphan_cleanup_status = null;
                    self.orphan_cleanup_task_id = null;
                    self.resetOrphanSelection();
                    self.orphan_history_open = false;
                    toastr.success("Scan loaded successfully.");
                })
                .fail(function(xhr) {
                    if (self.orphan_scan_destroyed) return;
                    self.orphan_history_error = (xhr.responseJSON && xhr.responseJSON.detail) || "Could not load scan.";
                })
                .always(function() {
                    if (self.orphan_scan_destroyed) return;
                    self.orphan_scan_importing = false;
                    self.update();
                    self.restoreOrphanJobs();
                });
        };
        self.clearOrphanCleanupTimer = function() {
            if (self.orphan_cleanup_poll_timer !== null) {
                clearTimeout(self.orphan_cleanup_poll_timer);
                self.orphan_cleanup_poll_timer = null;
            }
        };
        self.startSelectedOrphanCleanup = function(event) {
            if (event) event.preventDefault();
            const selected = Object.values(self.orphan_selected_objects);
            if (!selected.length || selected.length > 100) {
                toastr.error("Select between 1 and 100 files.");
                return;
            }
            self.startOrphanCleanup("selected", selected);
        };
        self.startAllOrphanCleanup = function(event) {
            if (event) event.preventDefault();
            self.startOrphanCleanup("all", null);
        };
        self.startPrefixOrphanCleanup = function(event) {
            if (event) event.preventDefault();
            self.startOrphanCleanup("prefix", null);
        };
        self.startOrphanCleanup = function(mode, selectedObjects) {
            if (
                self.orphan_cancel_pending ||
                self.orphan_jobs_loading ||
                self.orphan_jobs_polling ||
                self.orphan_jobs_error ||
                self.orphan_scan_importing ||
                self.orphan_cleanup_running ||
                self.orphan_scan_running ||
                !self.orphan_scan_can_cleanup ||
                !self.orphan_scan_result ||
                !self.orphan_scan_task_id ||
                !(self.getOrphanRemainingCount() > 0)
            ) {
                return;
            }
            const prefix = self.orphan_cleanup_prefix;
            if (mode === "prefix" && (!prefix || self.getOrphanCleanupPrefixes().indexOf(prefix) === -1)) {
                toastr.error("Invalid cleanup prefix.");
                return;
            }
            const count = mode === "selected" ? selectedObjects.length : self.getOrphanRemainingCount();
            const message = mode === "prefix"
                ? "Permanently delete all eligible orphaned files under " + prefix + " from this scan, including files not displayed?"
                : mode === "all"
                    ? "Permanently delete all " + count + " eligible orphaned files, including files not displayed?"
                    : "Permanently delete " + count + " selected orphaned files?";
            self.orphan_active_cleanup_prefix = mode === "prefix" ? prefix : self.orphan_scan_result_prefix;
            if (!window.confirm(
                message + "\n\nThis operation cannot be undone."
            )) {
                return;
            }
            self.clearOrphanJobsTimer();
            self.clearOrphanCleanupTimer();
            self.orphan_cleanup_running = true;
            self.orphan_cleanup_status = "PENDING";
            self.orphan_cleanup_error = null;
            self.orphan_cleanup_result = null;
            self.orphan_cleanup_task_id = null;
            self.update();
            const payload = {
                scan_task_id: self.orphan_scan_task_id,
                mode: mode,
            };
            if (mode === "selected") {
                payload.selected_objects = selectedObjects;
            } else if (mode === "prefix") {
                payload.prefix = prefix;
            }
            CODALAB.api.start_orphan_files_cleanup(payload)
                .done(function(data) {
                    if (self.orphan_scan_destroyed) return;
                    self.orphan_cleanup_task_id = data.task_id;
                    self.orphan_active_cleanup_prefix = data.prefix || null;
                    self.orphan_cleanup_status = data.status || "PENDING";
                    self.update();
                    self.pollOrphanCleanup();
                })
                .fail(function(xhr) {
                    if (self.orphan_scan_destroyed) return;
                    self.orphan_cleanup_running = false;
                    self.orphan_cleanup_status = null;
                    if (xhr.status === 409) {
                        self.orphan_cleanup_error = null;
                        toastr.warning(
                            "Another orphan files operation is already running."
                        );
                    } else {
                        self.orphan_cleanup_error =
                            (xhr.responseJSON && xhr.responseJSON.detail) ||
                            "Could not start orphan files cleanup.";
                    }
                    self.orphan_scan_result = null;
                    self.orphan_scan_task_id = null;
                    self.orphan_scan_status = null;
                    self.resetOrphanSelection();
                    self.update();
                    self.restoreOrphanJobs();
                });
        };
        self.pollOrphanCleanup = function() {
            if (
                self.orphan_scan_destroyed ||
                !self.orphan_cleanup_running ||
                !self.orphan_cleanup_task_id
            ) {
                return;
            }
            CODALAB.api.get_orphan_files_cleanup_status(
                self.orphan_cleanup_task_id
            )
                .done(function(data) {
                    if (self.orphan_scan_destroyed) return;
                    self.orphan_cleanup_error = null;
                    if (self.orphan_cleanup_status !== "CANCELLING" ||
                        ["PENDING", "STARTED", "PROGRESS"].indexOf(data.status) === -1) {
                        self.orphan_cleanup_status = data.status;
                    }
                    if (data.status === "SUCCESS") {
                        self.orphan_cleanup_running = false;
                        self.orphan_cleanup_result = data.result;
                        self.clearOrphanCleanupTimer();
                        self.resetOrphanSelection();
                        if (data.result.failed > 0) {
                            toastr.warning(
                                data.result.deleted + " files deleted, " +
                                data.result.failed + " failed."
                            );
                        } else {
                            toastr.success(
                                data.result.deleted + " orphaned files deleted."
                            );
                        }
                        self.update();
                        self.refreshOrphanScanResult();
                    } else if (data.status === "CANCELLED") {
                        self.orphan_cleanup_running = false;
                        self.clearOrphanCleanupTimer();
                        self.resetOrphanSelection();
                        self.orphan_cleanup_result = data.result || null;
                        self.update();
                        self.refreshOrphanScanResult();
                    } else if (
                        data.status === "FAILURE" ||
                        data.status === "REVOKED"
                    ) {
                        self.orphan_cleanup_running = false;
                        self.orphan_cleanup_error =
                            data.error || "Orphan files cleanup failed.";
                        self.clearOrphanCleanupTimer();
                        self.resetOrphanSelection();
                        self.update();
                        self.refreshOrphanScanResult();
                    } else {
                        self.update();
                        self.clearOrphanCleanupTimer();
                        self.orphan_cleanup_poll_timer = setTimeout(
                            function() {
                                self.orphan_cleanup_poll_timer = null;
                                self.pollOrphanCleanup();
                            },
                            self.orphan_cleanup_status === "CANCELLING" ? 2000 : 10000
                        );
                    }
                })
                .fail(function(xhr) {
                    if (self.orphan_scan_destroyed) return;
                    self.clearOrphanCleanupTimer();
                    if (xhr.status === 404) {
                        self.orphan_cleanup_running = false;
                        self.orphan_cleanup_task_id = null;
                        self.orphan_cleanup_status = null;
                        self.orphan_cleanup_error =
                            "The cleanup job no longer exists.";
                        self.resetOrphanSelection();
                        self.update();
                        self.refreshOrphanScanResult();
                        return;
                    }
                    if (xhr.status === 401 || xhr.status === 403) {
                        self.orphan_cleanup_error =
                            "Access denied. Reload the page after signing in.";
                        self.update();
                        return;
                    }
                    self.orphan_cleanup_error =
                        "Connection lost. Retrying cleanup status...";
                    self.update();
                    self.orphan_cleanup_poll_timer = setTimeout(
                        function() {
                            self.orphan_cleanup_poll_timer = null;
                            self.pollOrphanCleanup();
                        },
                        self.orphan_cleanup_status === "CANCELLING" ? 2000 : 10000
                    );
                });
        };
        self.refreshOrphanScanResult = function() {
            const taskId = self.orphan_scan_task_id;
            if (!taskId || !self.orphan_scan_result) {
                self.restoreOrphanJobs();
                return;
            }
            self.orphan_jobs_loading = true;
            self.update();
            CODALAB.api.get_orphan_files_scan_status(taskId)
                .done(function(data) {
                    if (self.orphan_scan_destroyed) return;
                    if (
                        self.orphan_scan_task_id !== taskId ||
                        self.orphan_scan_running
                    ) {
                        return;
                    }
                    if (data.status === "SUCCESS") {
                        self.setOrphanScanResult(data);
                    } else {
                        self.orphan_scan_result = null;
                        self.orphan_scan_task_id = null;
                    }
                    self.resetOrphanSelection();
                })
                .fail(function() {
                    if (self.orphan_scan_destroyed) return;
                    self.orphan_scan_result = null;
                    self.orphan_scan_task_id = null;
                    self.resetOrphanSelection();
                    toastr.warning(
                        "Could not refresh the scan results. Start a new scan."
                    );
                })
                .always(function() {
                    if (self.orphan_scan_destroyed) return;
                    self.orphan_jobs_loading = false;
                    self.update();
                    self.restoreOrphanJobs();
                });
        };
        self.pretty_date = function (date_string) {
            if (!!date_string) {
                return luxon.DateTime.fromISO(date_string).toLocaleString(luxon.DateTime.DATE_FULL)
            } else {
                return ''
            }
        }
    </script>
    <style>
        analytics {
            width: 100%;
        }
        .ui.inverted.bluewood.menu {
            background-color: #2C3F4C
        }
        h1 {
            margin-bottom: 20px;
            margin-top: 30px;
        }
        h3 {
            margin-bottom: 8px;
        }
        canvas.big {
            height: 500px !important;
            width: 1000px !important;
        }
        .hidden {
            display: none !important;
        }
        .date-input {
            display: flex;
            flex-direction: column;
        }
        .start-date-input {
            margin-right: 40px;
        }
        .date-selection {
            display: flex;
            justify-content: space-between;
            flex-direction: row;
            background: #eee;
            margin-top: 30px;
            border-radius: 4px;
            padding: 10px;
            width: fit-content;
        }
        .chart-container {
            min-height: 450px;
        }
        .orphan-object-key {
            overflow-wrap: anywhere;
            word-break: break-word;
            max-width: 450px;
            font-family: monospace;
        }
        .orphan-cleanup-toolbar {
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 12px;
            margin: 16px 0;
        }
        .orphan-cleanup-toolbar .ui.button {
            margin: 0;
        }
        .orphan-metric-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
            gap: 12px;
            margin: 14px 0 24px;
        }

        .orphan-overview-grid {
            grid-template-columns: repeat(6, minmax(0, 1fr));
        }

        .orphan-overview-grid .orphan-metric-card {
            display: flex;
            flex-direction: column;
            padding: 14px;
        }

        .orphan-overview-grid .orphan-metric-label {
            flex: 1;
        }

        @media (max-width: 1100px) {
            .orphan-overview-grid {
                grid-template-columns: repeat(3, minmax(0, 1fr));
            }
        }

        @media (max-width: 600px) {
            .orphan-overview-grid {
                grid-template-columns: repeat(2, minmax(0, 1fr));
            }
        }
        .orphan-metric-card { border: 1px solid #dfe4e8; border-radius: 6px; padding: 16px; background: #fafbfc; min-width: 0; overflow-wrap: anywhere; }
        .orphan-metric-label { font-size: 13px; color: #526371; font-weight: 600; }
        .orphan-metric-value { font-size: 25px; line-height: 1.4; font-weight: 600; color: #2c3f4c; }
        .orphan-metric-note { font-size: 12px; color: #526371; }
        .orphan-metric-bar { display: flex; height: 20px; overflow: hidden; border-radius: 4px; background: #e8ecef; }
        .orphan-bar-referenced { background: #2185d0; }
        .orphan-bar-orphaned { background: #db2828; }
        .orphan-bar-recent { background: #f2c037; }
        .orphan-metric-legend { display: flex; flex-wrap: wrap; gap: 16px; margin: 12px 0; }
        .orphan-metric-legend i { display: inline-block; width: 10px; height: 10px; margin-right: 6px; border-radius: 2px; }
        .orphan-metric-table { overflow-x: auto; }
        .ui.message.orphan-progress-message {
            display: flex;
            align-items: center;
            flex-wrap: wrap;
            gap: 12px;
        }
        .orphan-progress-message > i.spinner.icon {
            display: inline-flex;
            align-items: center;
            justify-content: center;
            flex-shrink: 0;
            width: 1.2em;
            height: 1.2em;
            line-height: 1;
            margin: 0;
            transform-origin: center center;
        }
        .orphan-progress-message > .ui.button {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            margin: 0;
        }
        .orphan-progress-message > .ui.button > i.icon {
            margin: 0;
            line-height: 1;
        }
    </style>
</analytics>
