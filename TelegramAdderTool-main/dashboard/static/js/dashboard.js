/**
 * Telegram Adder Tool - Dashboard JavaScript
 * Handles Socket.IO communication, page navigation, and all UI interactions.
 */

// ─── Socket.IO ───────────────────────────────────────────────────────────
const socket = io();

socket.on("connect", () => {
    document.getElementById("connectionDot").classList.remove("disconnected");
    document.getElementById("connectionText").textContent = "Connected";
    addConsoleLine("Connected to server", "success");
    loadConfig();
    loadAccounts();
    loadCount();
    loadPhones();
});

socket.on("disconnect", () => {
    document.getElementById("connectionDot").classList.add("disconnected");
    document.getElementById("connectionText").textContent = "Disconnected";
    addConsoleLine("Disconnected from server", "error");
});

socket.on("log", (data) => {
    addConsoleLine(data.message, data.level, data.timestamp);
});

socket.on("count_update", (data) => {
    updateStats(data);
});

socket.on("groupid_result", (data) => {
    const box = document.getElementById("groupidResult");
    box.classList.remove("hidden");
    box.innerHTML = `<strong>Group ID:</strong> ${data.id} &nbsp;|&nbsp; <strong>Title:</strong> ${data.title}`;
});

socket.on("operation_complete", (data) => {
    addConsoleLine(`Operation "${data.operation}" completed.`, "success");
    loadConfig();
    loadAccounts();
    loadCount();
});

// ─── Console ─────────────────────────────────────────────────────────────
const consoleOutput = document.getElementById("consoleOutput");

function addConsoleLine(msg, level = "info", timestamp = null) {
    const ts = timestamp || new Date().toLocaleTimeString("en-US", { hour12: false });
    const line = document.createElement("div");
    line.className = "console-line";
    line.innerHTML = `<span class="log-time">${ts}</span><span class="log-${level}">${escapeHtml(msg)}</span>`;
    consoleOutput.appendChild(line);
    consoleOutput.scrollTop = consoleOutput.scrollHeight;
}

function clearConsole() {
    consoleOutput.innerHTML = "";
}

function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str;
    return div.innerHTML;
}

// ─── Clock ───────────────────────────────────────────────────────────────
function updateClock() {
    const now = new Date();
    document.getElementById("currentTime").textContent =
        now.toLocaleTimeString("en-US", { hour12: false });
}
setInterval(updateClock, 1000);
updateClock();

// ─── Navigation ──────────────────────────────────────────────────────────
const navItems = document.querySelectorAll(".nav-item");
const pages = document.querySelectorAll(".page");
const pageTitle = document.getElementById("pageTitle");

const pageTitles = {
    config: "Configuration",
    accounts: "Accounts",
    "premium-scrape": "Premium Scraper",
    "premium-adder": "Premium Auto-Add",
    "premium-dm": "Mass DM",
    "premium-report": "Mass Report",
    "premium-group-actions": "Join/Leave Groups",
    scrape: "Scrape Members",
    add: "Add Members",
    leave: "Leave Groups",
    stats: "Statistics",
};

navItems.forEach(item => {
    item.addEventListener("click", (e) => {
        e.preventDefault();
        const page = item.dataset.page;

        navItems.forEach(n => n.classList.remove("active"));
        item.classList.add("active");

        pages.forEach(p => p.classList.remove("active"));
        document.getElementById("page-" + page).classList.add("active");

        pageTitle.textContent = pageTitles[page] || page;

        // Close sidebar on mobile
        document.getElementById("sidebar").classList.remove("open");

        // Load data for specific pages
        if (page === "accounts") { loadAccounts(); loadSessions(); loadPhones(); }
        if (page === "stats") loadCount();
        if (page === "config") loadConfig();
    });
});

// Mobile menu toggle
document.getElementById("menuToggle").addEventListener("click", () => {
    document.getElementById("sidebar").classList.toggle("open");
});

// ─── API Helpers ─────────────────────────────────────────────────────────
async function apiGet(url) {
    const res = await fetch(url);
    return res.json();
}

async function apiPost(url, data) {
    const res = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
    });
    return res.json();
}

async function apiDelete(url) {
    const res = await fetch(url, { method: "DELETE" });
    return res.json();
}

// ─── Configuration ───────────────────────────────────────────────────────
async function loadConfig() {
    const cfg = await apiGet("/api/config");
    document.getElementById("cfg_group_source").value = cfg.group_source || "";
    document.getElementById("cfg_group_target").value = cfg.group_target || "";
    document.getElementById("cfg_group_source_username").value = cfg.group_source_username || "";
    document.getElementById("cfg_group_target_username").value = cfg.group_target_username || "";
    document.getElementById("cfg_from_date_active").value = cfg.from_date_active || "UserStatus.RECENTLY";
    document.getElementById("cfg_wait_time").value = cfg.wait_time || 30;
    document.getElementById("cfg_auto_join").checked = cfg.auto_join !== false;
    document.getElementById("cfg_spam_check").checked = cfg.spam_check !== false;
}

async function saveConfig() {
    const cfg = {
        group_source: document.getElementById("cfg_group_source").value,
        group_target: document.getElementById("cfg_group_target").value,
        group_source_username: document.getElementById("cfg_group_source_username").value,
        group_target_username: document.getElementById("cfg_group_target_username").value,
        from_date_active: document.getElementById("cfg_from_date_active").value,
        wait_time: parseInt(document.getElementById("cfg_wait_time").value) || 30,
        auto_join: document.getElementById("cfg_auto_join").checked,
        spam_check: document.getElementById("cfg_spam_check").checked,
    };

    const existing = await apiGet("/api/config");
    cfg.accounts = existing.accounts;

    const result = await apiPost("/api/config", cfg);
    addConsoleLine(result.message || "Config saved", result.status === "ok" ? "success" : "error");
}

// ─── Find Group ID ───────────────────────────────────────────────────────
async function findGroupId() {
    const username = document.getElementById("groupUsernameInput").value.trim();
    if (!username) {
        addConsoleLine("Please enter a group username first.", "warn");
        return;
    }
    const result = await apiPost("/api/groupid", { username });
    addConsoleLine(result.message, "info");
}

// ─── Accounts ────────────────────────────────────────────────────────────
async function loadAccounts() {
    const accounts = await apiGet("/api/accounts");
    const tbody = document.getElementById("accountsTableBody");
    document.getElementById("accountCount").textContent = accounts.length;

    if (accounts.length === 0) {
        tbody.innerHTML = '<tr><td colspan="5" class="text-muted">No accounts yet.</td></tr>';
        return;
    }

    tbody.innerHTML = accounts.map((acc, i) => `
        <tr>
            <td>${i + 1}</td>
            <td><code>${escapeHtml(acc.phone)}</code></td>
            <td>${acc.api_id}</td>
            <td><code>${escapeHtml(acc.api_hash.substring(0, 8))}...</code></td>
            <td>
                <button class="btn btn-sm btn-danger" onclick="deleteAccount('${escapeHtml(acc.phone)}')">🗑️</button>
            </td>
        </tr>
    `).join("");
}

async function addAccount() {
    const phone = document.getElementById("acc_phone").value.trim();
    const api_id = parseInt(document.getElementById("acc_api_id").value) || 0;
    const api_hash = document.getElementById("acc_api_hash").value.trim();

    if (!phone) {
        addConsoleLine("Phone number is required.", "warn");
        return;
    }

    const result = await apiPost("/api/accounts", { phone, api_id, api_hash });
    addConsoleLine(result.message, result.status === "ok" ? "success" : "error");

    if (result.status === "ok") {
        document.getElementById("acc_phone").value = "";
        loadAccounts();
        loadConfig();
    }
}

async function deleteAccount(phone) {
    const result = await apiDelete("/api/accounts/" + encodeURIComponent(phone));
    addConsoleLine(result.message, "info");
    loadAccounts();
    loadConfig();
}

// ─── Session Files ───────────────────────────────────────────────────────
async function loadSessions() {
    const sessions = await apiGet("/api/sessions");
    const tbody = document.getElementById("sessionsTableBody");

    if (!sessions.length) {
        tbody.innerHTML = '<tr><td colspan="4" class="text-muted">No session files found in session/ folder.</td></tr>';
        return;
    }

    tbody.innerHTML = sessions.map(s => `
        <tr>
            <td><code>${escapeHtml(s.phone)}</code></td>
            <td>${s.size_kb} KB</td>
            <td>${s.in_config ? '<span class="badge badge-success">✅ Yes</span>' : '<span class="badge badge-muted">❌ No</span>'}</td>
            <td>
                <button class="btn btn-sm btn-danger" onclick="deleteSession('${escapeHtml(s.phone)}')" title="Delete session file">🗑️</button>
            </td>
        </tr>
    `).join("");
}

async function deleteSession(phone) {
    if (!confirm(`Delete session file for ${phone}?`)) return;
    const result = await apiDelete("/api/sessions/" + encodeURIComponent(phone));
    addConsoleLine(result.message || "Session deleted", result.status === "ok" ? "success" : "error");
    loadSessions();
    loadAccounts();
    loadConfig();
}

function validateSessions() {
    addConsoleLine("Validating all session files in background...", "info");
    const btn = event.target;
    btn.disabled = true;
    btn.textContent = "⏳ Validating...";
    apiPost("/api/sessions/validate", {}).then(() => {
        btn.disabled = false;
        btn.textContent = "✅ Validate All";
    });
}

socket.on("session_validation_result", (data) => {
    const results = data.results || [];
    if (results.length === 0) {
        addConsoleLine("No sessions to validate.", "warn");
        return;
    }
    const valid = results.filter(r => r.valid).length;
    const invalid = results.filter(r => !r.valid).length;
    addConsoleLine(`Session validation complete: ${valid} valid, ${invalid} invalid`, "success");
    results.forEach(r => {
        addConsoleLine(`  ${r.phone}: ${r.valid ? "✅ Valid" : "❌ " + r.error}`, r.valid ? "success" : "error");
    });
    loadSessions();
});

// ─── Phone CSV ───────────────────────────────────────────────────────────
async function loadPhones() {
    const phones = await apiGet("/api/phones");
    document.getElementById("phoneCsvCount").textContent = phones.length;
    document.getElementById("phoneCsvContent").value = phones.join("\n");
}

async function savePhoneCsv() {
    const content = document.getElementById("phoneCsvContent").value;
    const result = await apiPost("/api/phones", { phones: content });
    addConsoleLine(result.status === "ok"
        ? `Saved ${result.count} phone numbers to phone.csv.`
        : (result.message || "Failed to save phone.csv"),
        result.status === "ok" ? "success" : "error");
    loadPhones();
}

async function importFromCsv() {
    addConsoleLine("Importing accounts from phone.csv to config.json...", "info");
    const result = await apiPost("/api/accounts/import-csv", {});
    addConsoleLine(result.message || "Import complete", result.status === "ok" ? "success" : "error");
    loadAccounts();
    loadConfig();
    loadSessions();
}

async function exportToCsv() {
    addConsoleLine("Exporting accounts from config.json to phone.csv...", "info");
    const result = await apiPost("/api/accounts/export-csv", {});
    addConsoleLine(result.message || "Export complete", result.status === "ok" ? "success" : "error");
    loadPhones();
}

async function generateConfigFromCsv() {
    const groupSource = document.getElementById("gen_group_source").value.trim();
    const groupTarget = document.getElementById("gen_group_target").value.trim();
    const delay = parseInt(document.getElementById("gen_delay").value) || 10;
    const srcUser = document.getElementById("gen_src_user").value.trim();
    const tgtUser = document.getElementById("gen_tgt_user").value.trim();

    if (!groupSource || !groupTarget) {
        addConsoleLine("Source and Target Group IDs are required.", "warn");
        return;
    }

    addConsoleLine("Generating config.json from phone.csv...", "info");
    const result = await apiPost("/api/accounts/generate-config", {
        group_source: groupSource,
        group_target: groupTarget,
        delay: delay,
        group_source_username: srcUser,
        group_target_username: tgtUser,
    });
    addConsoleLine(result.message || "Config generated", result.status === "ok" ? "success" : "error");
    loadConfig();
    loadAccounts();
    loadSessions();
}

// ─── Stats ───────────────────────────────────────────────────────────────
async function loadCount() {
    const count = await apiGet("/api/count");
    updateStats(count);
}

function updateStats(data) {
    const total = (data.counter || 0);
    const added = (data.added || 0);
    const skipped = (data.skipped || 0);
    const privacy = (data.privacy || 0);
    const channelLimit = (data["already in too many channel/group"] || 0);
    const left = (data.left_to_add || 0);

    document.getElementById("statCounter").textContent = total;
    document.getElementById("statAdded").textContent = added;
    document.getElementById("statSkipped").textContent = skipped;
    document.getElementById("statPrivacy").textContent = privacy;
    document.getElementById("statChannelLimit").textContent = channelLimit;
    document.getElementById("statLeftToAdd").textContent = left;

    // Progress bar
    const progressBar = document.getElementById("progressBar");
    const progressText = document.getElementById("progressText");

    if (total + left > 0) {
        const pct = Math.round((total / (total + left)) * 100);
        progressBar.style.width = pct + "%";
        progressText.textContent = `${pct}% complete (${total}/${total + left})`;
    } else {
        progressBar.style.width = "0%";
        progressText.textContent = "No operation in progress";
    }
}

// ─── Operations ──────────────────────────────────────────────────────────
function runLogin() {
    addConsoleLine("Starting login for all accounts...", "info");
    socket.emit("run_login", {});
}

function runSignup() {
    addConsoleLine("Starting signup for all accounts...", "info");
    socket.emit("run_signup", {});
}

function runScrape() {
    const method = document.querySelector('input[name="scrapeMethod"]:checked').value;
    addConsoleLine(`Scraping members with method: ${method}`, "info");
    socket.emit("run_scrape", { method });
}

function runAddMembers() {
    const method = document.querySelector('input[name="addMethod"]:checked').value;
    addConsoleLine(`Adding members with method: ${method}`, "info");
    socket.emit("run_add_members", { method });
}

function runLeave() {
    const option = document.querySelector('input[name="leaveOption"]:checked').value;
    addConsoleLine(`Leaving groups (option ${option})...`, "info");
    socket.emit("run_leave", { option });
}

// ─── Premium Scraper ─────────────────────────────────────────────────────
socket.on("premium_scrape_progress", (data) => {
    document.getElementById("premiumProgress").classList.remove("hidden");
    document.getElementById("premiumProgressBar").style.width = data.percent + "%";
    document.getElementById("premiumProgressText").textContent =
        `${data.done} members scraped (${data.percent}%)`;
});

socket.on("operation_complete", (data) => {
    if (data.operation === "premium_scrape") {
        const btn = document.getElementById("btnPremiumScrape");
        btn.disabled = false;
        btn.textContent = "⚡ Start Premium Scraping";

        if (data.success) {
            const resultBox = document.getElementById("premiumResult");
            resultBox.classList.remove("hidden");
            resultBox.innerHTML = `
                <strong>✅ Scrape Complete!</strong><br>
                <strong>${data.members}</strong> members ready to add<br>
                <small>JSON: ${data.json_path}</small><br>
                <small>CSV: ${data.csv_path}</small>
            `;
        }
    }
});

function runPremiumScrape() {
    const maxMembers = parseInt(document.getElementById("ps_max_members").value) || 50000;
    const hiddenMode = document.getElementById("ps_hidden_mode").checked;

    const btn = document.getElementById("btnPremiumScrape");
    btn.disabled = true;
    btn.textContent = "⏳ Scraping...";

    // Reset progress
    document.getElementById("premiumProgress").classList.add("hidden");
    document.getElementById("premiumProgressBar").style.width = "0%";
    document.getElementById("premiumProgressText").textContent = "0 members scraped";
    document.getElementById("premiumResult").classList.add("hidden");

    addConsoleLine(`Premium scrape starting: max=${maxMembers}, hidden=${hiddenMode}`, "info");
    socket.emit("run_premium_scrape", {
        max_members: maxMembers,
        hidden_mode: hiddenMode,
    });
}

// ─── Premium Auto-Add ────────────────────────────────────────────────────
socket.on("premium_adder_progress", (data) => {
    const bar = document.getElementById("premiumAdderBar");
    const text = document.getElementById("premiumAdderProgressText");
    const pct = document.getElementById("premiumAdderPct");
    if (bar) {
        bar.style.width = data.percent + "%";
        bar.setAttribute("data-pct", data.percent + "%");
    }
    if (text) text.textContent = data.done + " / " + data.total + " processed";
    if (pct) pct.textContent = data.percent + "%";
});

socket.on("operation_complete", (data) => {
    if (data.operation === "premium_adder") {
        const btn = document.getElementById("btnPremiumAdder");
        if (btn) { btn.disabled = false; btn.textContent = "💎 Start Premium Auto-Add"; }
    }
});

function runPremiumAdder() {
    const method = document.querySelector('input[name="premium_add_method"]:checked')?.value || "username";
    const sleepInterval = parseFloat(document.getElementById("adderSleepInterval")?.value || "0");
    const maxAdds = parseInt(document.getElementById("adderMaxAdds")?.value || "0");
    const stopOnLimit = document.getElementById("adderStopOnLimit")?.checked || false;

    const bar = document.getElementById("premiumAdderBar");
    const container = document.getElementById("premiumAdderProgress");
    if (bar) { bar.style.width = "0%"; bar.setAttribute("data-pct", "0%"); }
    if (container) container.classList.remove("hidden");

    const btn = document.getElementById("btnPremiumAdder");
    if (btn) { btn.disabled = true; btn.textContent = "⏳ Adding..."; }

    addConsoleLine("Premium auto-add starting: method=" + method + ", sleep=" + (sleepInterval || "auto") + "s, max=" + (maxAdds || "unlimited"), "info");
    socket.emit("run_premium_adder", {
        method: method,
        sleep_interval: sleepInterval,
        max_adds: maxAdds,
        stop_on_limit: stopOnLimit,
    });
}

// ─── Mass DM ─────────────────────────────────────────────────────────────
socket.on("mass_dm_progress", (data) => {
    const bar = document.getElementById("massDmBar");
    const text = document.getElementById("massDmProgressText");
    const pct = document.getElementById("massDmPct");
    if (bar) {
        bar.style.width = data.percent + "%";
        bar.setAttribute("data-pct", data.percent + "%");
    }
    if (text) text.textContent = data.done + " / " + data.total + " processed";
    if (pct) pct.textContent = data.percent + "%";
});

// ─── Mass Report ────────────────────────────────────────────────────────
socket.on("mass_report_progress", (data) => {
    const bar = document.getElementById("massReportBar");
    const count = document.getElementById("massReportCount");
    const pct = document.getElementById("massReportPct");
    if (bar) {
        bar.style.width = data.percent + "%";
        bar.setAttribute("data-pct", data.percent + "%");
    }
    if (count) count.textContent = data.done + " / " + data.total;
    if (pct) pct.textContent = data.percent + "%";
});

socket.on("operation_complete", (data) => {
    if (data.operation === "mass_dm") {
        const btn = document.getElementById("btnMassDm");
        if (btn) { btn.disabled = false; btn.textContent = "✉️ Start Mass DM"; }
    }
    if (data.operation === "mass_report") {
        const btn = document.getElementById("btnMassReport");
        if (btn) { btn.disabled = false; btn.textContent = "🚨 Start Mass Report"; }
    }
    if (data.operation === "premium_join") {
        const btn = document.getElementById("btnPremiumJoin");
        if (btn) { btn.disabled = false; btn.textContent = "🔗 Start Bulk Join"; }
        const container = document.getElementById("premiumJoinProgress");
        if (!data.success && container) container.classList.add("hidden");
    }
    if (data.operation === "premium_leave") {
        const btn = document.getElementById("btnPremiumLeave");
        if (btn) { btn.disabled = false; btn.textContent = "🚪 Start Bulk Leave"; }
        const container = document.getElementById("premiumLeaveProgress");
        if (!data.success && container) container.classList.add("hidden");
    }
});

function runMassDm() {
    const message = document.getElementById("dmMessage")?.value?.trim();
    if (!message) {
        addConsoleLine("Please enter a message to send.", "error");
        return;
    }
    const sleepInterval = parseFloat(document.getElementById("dmSleepInterval")?.value || "0");
    const maxDms = parseInt(document.getElementById("dmMaxDms")?.value || "0");
    const skipBots = document.getElementById("dmSkipBots")?.checked !== false;

    const bar = document.getElementById("massDmBar");
    const container = document.getElementById("massDmProgress");
    if (bar) { bar.style.width = "0%"; bar.setAttribute("data-pct", "0%"); }
    if (container) container.classList.remove("hidden");

    const btn = document.getElementById("btnMassDm");
    if (btn) { btn.disabled = true; btn.textContent = "⏳ Sending..."; }

    addConsoleLine("Mass DM starting: msg=" + message.substring(0, 40) + "... sleep=" + (sleepInterval || "auto") + "s", "info");
    socket.emit("run_mass_dm", {
        message: message,
        sleep_interval: sleepInterval,
        max_dms: maxDms,
        skip_bots: skipBots,
    });
}

// ─── Premium Join/Leave Toggle ──────────────────────────────────────────
document.addEventListener("DOMContentLoaded", () => {
    // Join mode toggle
    const joinRadios = document.querySelectorAll("input[name='joinMode']");
    const joinTargetWrapper = document.getElementById("joinTargetGroupWrapper");
    joinRadios.forEach(r => {
        r.addEventListener("change", () => {
            if (joinTargetWrapper) joinTargetWrapper.style.display = r.value === "both" ? "block" : "none";
        });
    });
    // Leave mode toggle
    const leaveRadios = document.querySelectorAll("input[name='leaveMode']");
    const leaveTargetWrapper = document.getElementById("leaveTargetGroupWrapper");
    leaveRadios.forEach(r => {
        r.addEventListener("change", () => {
            if (leaveTargetWrapper) leaveTargetWrapper.style.display = r.value === "both" ? "block" : "none";
        });
    });
});

// ─── Premium Join ───────────────────────────────────────────────────────
function runPremiumJoin() {
    const groupSource = document.getElementById("joinSourceGroup")?.value?.trim();
    if (!groupSource) {
        addConsoleLine("Please enter a source group to join.", "error");
        return;
    }
    const mode = document.querySelector("input[name='joinMode']:checked")?.value || "single";
    const groupTarget = document.getElementById("joinTargetGroup")?.value?.trim() || "";
    const sleepInterval = parseFloat(document.getElementById("joinSleepInterval")?.value || "0");

    if (mode === "both" && !groupTarget) {
        addConsoleLine("Please enter a target group for both-groups mode.", "error");
        return;
    }

    const bar = document.getElementById("joinProgressBar");
    const container = document.getElementById("premiumJoinProgress");
    if (bar) bar.style.width = "0%";
    if (container) container.classList.remove("hidden");

    const btn = document.getElementById("btnPremiumJoin");
    if (btn) { btn.disabled = true; btn.textContent = "⏳ Joining..."; }

    addConsoleLine("Premium join starting: source=" + groupSource + (mode === "both" ? " target=" + groupTarget : "") + " mode=" + mode, "info");
    socket.emit("run_premium_join", {
        group_id: groupSource,
        target_group_id: groupTarget,
        mode: mode,
        sleep_interval: sleepInterval,
    });
}

// ─── Premium Leave ──────────────────────────────────────────────────────
function runPremiumLeave() {
    const groupSource = document.getElementById("leaveSourceGroup")?.value?.trim();
    if (!groupSource) {
        addConsoleLine("Please enter a source group to leave.", "error");
        return;
    }
    const mode = document.querySelector("input[name='leaveMode']:checked")?.value || "single";
    const groupTarget = document.getElementById("leaveTargetGroup")?.value?.trim() || "";
    const sleepInterval = parseFloat(document.getElementById("leaveSleepInterval")?.value || "0");

    if (mode === "both" && !groupTarget) {
        addConsoleLine("Please enter a target group for both-groups mode.", "error");
        return;
    }

    const bar = document.getElementById("leaveProgressBar");
    const container = document.getElementById("premiumLeaveProgress");
    if (bar) bar.style.width = "0%";
    if (container) container.classList.remove("hidden");

    const btn = document.getElementById("btnPremiumLeave");
    if (btn) { btn.disabled = true; btn.textContent = "⏳ Leaving..."; }

    addConsoleLine("Premium leave starting: source=" + groupSource + (mode === "both" ? " target=" + groupTarget : "") + " mode=" + mode, "info");
    socket.emit("run_premium_leave", {
        group_id: groupSource,
        target_group_id: groupTarget,
        mode: mode,
        sleep_interval: sleepInterval,
    });
}

// ─── Premium Join/Leave Socket Handlers ─────────────────────────────────
socket.on("group_actions_progress", (data) => {
    const action = data.action || "join";
    const prefix = action === "leave" ? "leave" : "join";
    const container = document.getElementById("premium" + (action === "leave" ? "Leave" : "Join") + "Progress");
    const bar = document.getElementById(prefix + "ProgressBar");
    const text = document.getElementById(prefix + "ProgressText");
    const pct = document.getElementById(prefix + "Pct");

    if (container) container.classList.remove("hidden");
    if (bar) bar.style.width = data.percent + "%";
    if (text) text.textContent = `${data.done}/${data.total} ${action === "leave" ? "left" : "joined"}`;
    if (pct) pct.textContent = data.percent + "%";
});

function runMassReport() {
    const target = document.getElementById("reportTarget")?.value?.trim();
    if (!target) {
        addConsoleLine("Please enter a target to report (@username or ID).", "error");
        return;
    }
    const reason = document.getElementById("reportReason")?.value || "spam";
    const message = document.getElementById("reportMessage")?.value?.trim() || "";
    const sleepInterval = parseFloat(document.getElementById("reportSleepInterval")?.value || "0");
    const maxReports = parseInt(document.getElementById("reportMaxReports")?.value || "0");

    const bar = document.getElementById("massReportBar");
    const container = document.getElementById("massReportProgress");
    if (bar) { bar.style.width = "0%"; bar.setAttribute("data-pct", "0%"); }
    if (container) container.classList.remove("hidden");

    const btn = document.getElementById("btnMassReport");
    if (btn) { btn.disabled = true; btn.textContent = "⏳ Reporting..."; }

    addConsoleLine("Mass report starting: target=" + target + " reason=" + reason + " sleep=" + (sleepInterval || "auto") + "s", "info");
    socket.emit("run_mass_report", {
        target: target,
        reason: reason,
        message: message,
        sleep_interval: sleepInterval,
        max_reports: maxReports,
    });
}

// ─── Count polling ───────────────────────────────────────────────────────
setInterval(() => {
    if (socket.connected) {
        socket.emit("request_count_update");
    }
}, 5000);