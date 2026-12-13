/* agent-team 交互式进度看板前端逻辑（纯原生 ES6+，零构建零外部依赖） */
(function () {
  "use strict";

  const CFG = window.__AGENTTEAM_CONFIG__ || { mode: "static", token: "" };
  const IS_SERVE = CFG.mode === "serve";

  const state = {
    snapshot: null,
    activeTab: "board",
    boardMode: "bucket", // "bucket" | "pipeline"
    actionCollapsed: false,
    expandedGates: {},
    drawerItemId: null,
    drawerDetail: null,
    modalOpen: false,
    pollTimer: null,
    boardRefresh: null,
    boardFingerprint: null,
    drawerReadId: 0,
    drawerCheckedAt: 0,
  };

  const STAGE_COLORS = [
    "#2563eb", "#7c3aed", "#0891b2", "#16a34a",
    "#d97706", "#dc2626", "#4f46e5", "#64748b",
  ];

  const BUCKET_META = {
    todo: { label: "未开始（Todo）", cls: "badge-neutral" },
    in_progress: { label: "正在执行（In Progress）", cls: "badge-info" },
    done: { label: "已完成（Done）", cls: "badge-ok" },
  };

  const CAT_LABELS = {
    gate: "人工闸门",
    finding: "发现项",
    verifying: "独立验证",
    handoff: "接手验收",
    artifact: "制品产出",
  };

  function esc(val) {
    return String(val == null ? "" : val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtHours(mins) {
    if (!mins || mins <= 0) return "0m";
    if (mins < 60) return `${Math.round(mins)}m`;
    const h = mins / 60;
    return h >= 10 ? `${Math.round(h)}h` : `${h.toFixed(1)}h`;
  }

  function fmtTokens(n) {
    const v = Number(n || 0);
    if (v >= 1000000) return `${(v / 1000000).toFixed(2)}M`;
    if (v >= 1000) return `${Math.round(v / 1000)}k`;
    return String(v);
  }

  function cliPrefix() {
    return "python3 .agent-team/kit/scripts/agentteam.py";
  }

  let toastTimer = null;
  function showToast(msg, ms = 3600) {
    const el = document.getElementById("toast");
    el.textContent = msg;
    el.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.add("hidden"), ms);
  }

  async function copyText(txt, hint) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(txt);
      } else {
        const ta = document.createElement("textarea");
        ta.value = txt;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      }
      showToast(hint || `已复制命令：\n${txt}`);
    } catch (_e) {
      showToast(`请手动复制：\n${txt}`, 5000);
    }
  }

  async function apiGet(url) {
    const res = await fetch(url, { cache: "no-store" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `请求失败 (${res.status})`);
    return data;
  }

  async function apiPost(url, payload) {
    const res = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-AgentTeam-Token": CFG.token || "",
      },
      body: JSON.stringify(payload || {}),
    });
    const data = await res.json();
    return { status: res.status, ok: res.ok && data.ok !== false, data };
  }

  function initTheme() {
    const saved = localStorage.getItem("agentteam_board_theme");
    if (saved === "dark" || saved === "light") {
      document.documentElement.setAttribute("data-theme", saved);
    }
    document.getElementById("themeBtn").addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme");
      const next = cur === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("agentteam_board_theme", next);
    });
  }

  function loadEmbeddedSnapshot() {
    const el = document.getElementById("agentteam-snapshot");
    if (!el) return null;
    try {
      return JSON.parse(el.textContent || "{}");
    } catch (_e) {
      return null;
    }
  }

  function boardFingerprint(snapshot) {
    const { generated_at: _generatedAt, ...boardData } = snapshot;
    if (boardData.meta?.status_index) {
      const {
        source_checked_at: _sourceCheckedAt,
        last_successful_source_check_at: _lastSuccessfulSourceCheckAt,
        ...statusIndex
      } = boardData.meta.status_index;
      boardData.meta = { ...boardData.meta, status_index: statusIndex };
    }
    return JSON.stringify(boardData);
  }

  function statusFreshness(meta) {
    const index = meta.status_index;
    if (!index) return "";
    const verified = index.last_successful_source_check_at;
    const last = verified ? `上次核实: ${verified}` : "尚未核实";
    return index.stale ? ` · ⚠ 数据源暂未核实（${last}）` : ` · ${last}`;
  }

  // Automatic polls and manual refreshes share one read. A successful
  // mutation must instead wait for a read that started after its response.
  async function refreshBoard(silent = false, afterMutation = false) {
    if (!IS_SERVE) {
      if (!state.snapshot) state.snapshot = loadEmbeddedSnapshot();
      renderAll();
      return;
    }

    if (afterMutation && state.boardRefresh) await state.boardRefresh.promise;
    if (state.boardRefresh) {
      if (!silent) state.boardRefresh.notify = true;
      return state.boardRefresh.promise;
    }

    const flight = { notify: !silent, promise: null };
    state.boardRefresh = flight;
    flight.promise = (async () => {
      try {
        const snapshot = await apiGet("/api/board");
        // Source-check timestamps affect the header, not the board rows.
        const fingerprint = boardFingerprint(snapshot);
        const changed = state.boardFingerprint !== fingerprint;
        state.snapshot = snapshot;
        if (changed) {
          renderAll();
          state.boardFingerprint = fingerprint;
        } else {
          renderHeader();
        }

        // Some detail-only validation is not part of the board snapshot.
        // Recheck it periodically even when rows are unchanged.
        if (state.drawerItemId && state.drawerDetail?.id === state.drawerItemId &&
            !document.getElementById("drawerOverlay").classList.contains("hidden") &&
            (changed || flight.notify || afterMutation ||
            Date.now() - state.drawerCheckedAt >= 60000)) {
          await loadDrawerDetail(state.drawerItemId, true);
        }
        if (flight.notify) showToast("✓ 看板数据已刷新");
      } catch (err) {
        if (flight.notify) showToast(`刷新失败: ${err.message}`);
      } finally {
        state.boardRefresh = null;
      }
    })();
    return flight.promise;
  }

  function boardRow(workId) {
    return state.snapshot?.pipeline?.items?.find((item) => item.id === workId) || null;
  }

  // A board row may lack detail-only validation, so never render its
  // missing sections as empty or enable actions using the partial summary.
  function renderDrawerPreview(workId, summary, error = "") {
    document.getElementById("drawerContent").innerHTML = `
      <div class="drawer-header">
        <div>
          <div style="display:flex;align-items:center;flex-wrap:wrap;gap:6px;">
            <span class="mono" style="font-weight:700;font-size:14px;color:var(--primary)">${esc(workId)}</span>
            ${summary?.state ? `<span class="badge badge-info mono">${esc(summary.state)}</span>` : ""}
            ${summary ? executionBadge(summary) : ""}
          </div>
          <h2 class="drawer-title">${esc(summary?.title || workId)}</h2>
          ${summary?.holder ? `<div class="muted-text mono">持球: ${esc(summary.holder)}</div>` : ""}
        </div>
        <button class="btn btn-sm" id="closeDrawerBtn" aria-label="关闭详情">✕</button>
      </div>
      <div class="drawer-section">
        ${error
          ? `<div class="alert-box warn" role="alert">详情加载失败${summary ? "，当前仅显示看板摘要" : ""}：${esc(error)}</div>
             <button class="btn btn-sm" data-act="open-drawer" data-id="${esc(workId)}">重试</button>`
          : `<div class="alert-box" role="status">正在加载完整详情…</div>`}
      </div>`;
    document.getElementById("closeDrawerBtn").addEventListener("click", closeDrawer);
  }

  async function loadDrawerDetail(workId, keepOpen = false) {
    state.drawerItemId = workId;
    const readId = ++state.drawerReadId;
    if (IS_SERVE) {
      const summary = boardRow(workId);
      if (!keepOpen) {
        state.drawerDetail = null;
        renderDrawerPreview(workId, summary);
        document.getElementById("drawerOverlay").classList.remove("hidden");
      }
      try {
        const detail = await apiGet(`/api/items/${encodeURIComponent(workId)}`);
        if (readId !== state.drawerReadId || state.drawerItemId !== workId) return;
        state.drawerDetail = detail;
        state.drawerCheckedAt = Date.now();
      } catch (err) {
        if (readId !== state.drawerReadId || state.drawerItemId !== workId) return;
        const error = err.message || "请求失败";
        if (keepOpen && state.drawerDetail?.id === workId) {
          showToast(`更新详情失败，保留上次读取：${error}`);
        } else {
          renderDrawerPreview(workId, boardRow(workId) || summary, error);
        }
        return;
      }
    } else {
      state.drawerDetail = boardRow(workId);
    }
    if (state.drawerDetail) {
      renderDrawer();
      if (!keepOpen) {
        document.getElementById("drawerOverlay").classList.remove("hidden");
      }
    }
  }

  function closeDrawer() {
    state.drawerItemId = null;
    state.drawerDetail = null;
    state.drawerReadId += 1;
    document.getElementById("drawerOverlay").classList.add("hidden");
  }

  function openModal(html) {
    state.modalOpen = true;
    document.getElementById("modalContent").innerHTML = html;
    document.getElementById("modalOverlay").classList.remove("hidden");
  }

  function closeModal() {
    state.modalOpen = false;
    document.getElementById("modalOverlay").classList.add("hidden");
  }

  function renderHeader() {
    const snap = state.snapshot;
    if (!snap) return;
    const meta = snap.meta || {};
    document.getElementById("projectTitle").textContent = `${meta.project_name || "agent-team"} 进度看板`;
    document.getElementById("frameworkBadge").textContent = meta.framework || "agent-team";
    document.getElementById("branchBadge").textContent = `分支: ${meta.current_branch || "—"}`;
    const modeBadge = document.getElementById("modeBadge");
    if (IS_SERVE) {
      modeBadge.textContent = "本地控制面 (--serve)";
      modeBadge.className = "badge badge-ok";
    } else {
      modeBadge.textContent = "静态只读快照 (--html)";
      modeBadge.className = "badge badge-warn";
    }
    const stateInfo = meta.state_mode === "branch"
      ? `独立状态分支: ${meta.state_branch || "agent-team/state"}`
      : `worktree 兼容模式（跨全部本地分支聚合）`;
    document.getElementById("updatedSub").textContent = `快照时间: ${snap.generated_at || "—"} · ${stateInfo}${statusFreshness(meta)}`;

    const dirty = meta.dirty_work_files || [];
    const dirtyBtn = document.getElementById("dirtyFilesBtn");
    if (dirty.length > 0) {
      dirtyBtn.textContent = `工作区 ${dirty.length} 个未提交制品`;
      dirtyBtn.classList.remove("hidden");
    } else {
      dirtyBtn.classList.add("hidden");
    }

    const todos = snap.todos || [];
    const openTodos = todos.filter((t) => t.bucket !== "done").length;
    document.getElementById("tabTodosCount").textContent = String(openTodos);
    document.getElementById("tabAllCount").textContent = String(((snap.pipeline && snap.pipeline.items) || []).length);

    // Populate holder / owner filters once or preserve value
    populateRoleSelect("holderFilter", "全部持球角色", snap.roles || [], true);
    populateRoleSelect("todoOwnerFilter", "全部负责角色", snap.roles || [], true);
  }

  function populateRoleSelect(selectId, allLabel, roles, includeHuman) {
    const sel = document.getElementById(selectId);
    if (!sel) return;
    const cur = sel.value || "all";
    const opts = [`<option value="all">${esc(allLabel)}</option>`];
    if (includeHuman) opts.push(`<option value="human">human (人类)</option>`);
    roles.forEach((r) => {
      opts.push(`<option value="${esc(r.id)}">${esc(r.id)} · ${esc(r.name)}</option>`);
    });
    sel.innerHTML = opts.join("");
    sel.value = cur;
    if (!sel.value) sel.value = "all";
  }

  function renderKpiStrip() {
    const s = state.snapshot.summary;
    const wip = s.wip;
    const b = s.buckets;
    const ac = s.action_counts;
    const rc = s.risk_counts;
    const dc = s.debt_cadence;

    const wipPct = wip.limit > 0 ? Math.min(100, Math.round((wip.in_progress / wip.limit) * 100)) : 0;
    const wipFillCls = wip.over_limit ? "danger" : (wipPct >= 100 ? "warn" : "");
    const totalRisks = rc.stale + rc.budget_warning + rc.rework_exceeded + rc.handoff_exceeded + rc.stale_artifacts;

    const dots = [];
    for (let i = 0; i < Math.max(1, dc.every_n); i++) {
      const filled = i < dc.closed_reqs_since_last_debt;
      dots.push(`<span class="cadence-dot ${filled ? (dc.due ? "due" : "filled") : ""}"></span>`);
    }

    document.getElementById("kpiStrip").innerHTML = `
      <div class="kpi-card">
        <div class="kpi-label">工作项进度与 WIP 槽位</div>
        <div class="kpi-val-row">
          <div class="kpi-val">${wip.in_progress} <small>/ ${wip.limit} WIP</small></div>
          <span class="badge ${wip.over_limit ? "badge-danger" : (wipPct >= 100 ? "badge-warn" : "badge-ok")}">
            ${wip.over_limit ? "超出上限" : (wipPct >= 100 ? "已满槽" : "健康")}
          </span>
        </div>
        <div class="progress-track"><div class="progress-fill ${wipFillCls}" style="width:${wipPct}%"></div></div>
        <div class="kpi-sub">未开始 <strong>${b.todo}</strong> · 正在执行 <strong>${b.in_progress}</strong>（暂停 ${wip.on_hold}）· 已完成 <strong>${b.done}</strong></div>
      </div>

      <div class="kpi-card">
        <div class="kpi-label">待我处理（Human）</div>
        <div class="kpi-val-row">
          <div class="kpi-val">${ac.total}</div>
          <span class="badge ${ac.total > 0 ? "badge-danger" : "badge-ok"}">${ac.total > 0 ? "需人工介入" : "全部清空"}</span>
        </div>
        <div class="kpi-sub">待批闸门 ${ac.pending_gates} · 超期阻塞 ${ac.blocked_escalated} · 待分诊 Bug ${ac.bugs_to_triage} · 熔断升级 ${ac.escalations}</div>
      </div>

      <div class="kpi-card">
        <div class="kpi-label">流程风险与熔断预警</div>
        <div class="kpi-val-row">
          <div class="kpi-val">${totalRisks}</div>
          <span class="badge ${totalRisks > 0 ? "badge-warn" : "badge-ok"}">${totalRisks > 0 ? "需关注" : "无告警"}</span>
        </div>
        <div class="kpi-sub">超时 ${rc.stale} · Token≥80% ${rc.budget_warning} · 返工上限 ${rc.rework_exceeded} · 制品过期 ${rc.stale_artifacts}</div>
      </div>

      <div class="kpi-card">
        <div class="kpi-label">技术债偿还节奏（每 ${dc.every_n} 个 REQ）</div>
        <div class="kpi-val-row">
          <div class="kpi-val">${dc.closed_reqs_since_last_debt} <small>/ ${dc.every_n}</small></div>
          <span class="badge ${dc.due ? "badge-warn" : "badge-ok"}">${dc.due ? "建议排期 DEBT" : "节奏正常"}</span>
        </div>
        <div class="cadence-dots">${dots.join("")}</div>
        <div class="kpi-sub">当前待处理 DEBT：${dc.open_debts} 项</div>
      </div>
    `;
  }

  function renderActionCenter() {
    const actions = state.snapshot.action_needed || [];
    const badge = document.getElementById("actionCountBadge");
    badge.textContent = `${actions.length} 项待处理`;
    badge.className = `badge ${actions.length > 0 ? "badge-danger" : "badge-ok"}`;

    document.getElementById("actionHintText").textContent = IS_SERVE
      ? "页面写操作严格走 CLI 契约校验，不自动 git commit / push"
      : "静态快照模式：点击按钮复制对应 CLI 命令";

    const listEl = document.getElementById("actionList");
    listEl.classList.toggle("hidden", state.actionCollapsed);
    document.getElementById("toggleActionCenterBtn").textContent = state.actionCollapsed ? "展开" : "收起";

    if (!actions.length) {
      listEl.innerHTML = `<div class="empty-state">✓ 当前暂无需要人类审批、解阻或分诊的工作项</div>`;
      return;
    }

    listEl.innerHTML = actions.map((a) => {
      const gates = a.pending_gate_details || [];
      const buttons = [];

      gates.forEach((g) => {
        const key = `${a.id}:${g.gate}`;
        const isPlatform = g.human_channel === "platform";
        if (Object.keys(g.sections || {}).length > 0) {
          buttons.push(`<button class="btn btn-sm" data-act="toggle-gate" data-key="${esc(key)}">${state.expandedGates[key] ? "收起摘要" : "展开摘要"}</button>`);
        }
        if (IS_SERVE && a.can_mutate) {
          if (isPlatform) {
            buttons.push(`<button class="btn btn-sm btn-primary" data-act="gate-modal" data-id="${esc(a.id)}" data-gate="${esc(g.gate)}" data-channel="platform" data-def="approved">已在平台完成 · 录入记录</button>`);
          } else {
            buttons.push(`<button class="btn btn-sm btn-ok" data-act="gate-modal" data-id="${esc(a.id)}" data-gate="${esc(g.gate)}" data-channel="chat" data-def="approved">批准 ${esc(g.gate)}</button>`);
            buttons.push(`<button class="btn btn-sm btn-danger" data-act="gate-modal" data-id="${esc(a.id)}" data-gate="${esc(g.gate)}" data-channel="chat" data-def="rejected">驳回</button>`);
          }
        } else {
          const cmd = isPlatform
            ? `${cliPrefix()} gate record ${a.id} ${g.gate} --decision approved --approver "platform:<你的名字>" --quote "已在平台合并/部署"`
            : `${cliPrefix()} gate record ${a.id} ${g.gate} --decision approved --approver "<你的名字>" --quote "批准"`;
          buttons.push(`<button class="btn btn-sm" data-act="copy" data-cmd="${esc(cmd)}">复制审批命令</button>`);
        }
      });

      if (a.state === "blocked") {
        if (IS_SERVE && a.can_mutate) {
          buttons.push(`<button class="btn btn-sm btn-primary" data-act="unblock" data-id="${esc(a.id)}">解除阻塞 (resume)</button>`);
        } else {
          buttons.push(`<button class="btn btn-sm" data-act="copy" data-cmd="${esc(`${cliPrefix()} transition ${a.id} resume --by human --reason "阻塞已解除"`)}">复制解阻命令</button>`);
        }
      }

      if (a.type === "bug" && a.state === "reported") {
        if (IS_SERVE && a.can_mutate) {
          buttons.push(`<button class="btn btn-sm btn-primary" data-act="triage-bug" data-id="${esc(a.id)}">确认分诊 → triaged</button>`);
        } else {
          buttons.push(`<button class="btn btn-sm" data-act="copy" data-cmd="${esc(`${cliPrefix()} transition ${a.id} triaged --by human --reason "已确认缺陷定级与优先级"`)}">复制分诊命令</button>`);
        }
      }

      if (!a.can_mutate && a.source && a.source !== "worktree") {
        buttons.push(`<button class="btn btn-sm" data-act="copy" data-cmd="${esc(`git checkout ${a.source}`)}">复制切分支命令</button>`);
      }
      buttons.push(`<button class="btn btn-sm" data-act="open-drawer" data-id="${esc(a.id)}">详情</button>`);

      const gateDetailsHtml = gates.map((g) => {
        const key = `${a.id}:${g.gate}`;
        const secs = g.sections || {};
        if (!state.expandedGates[key] || Object.keys(secs).length === 0) return "";
        return `
          <div class="gate-detail-box">
            ${Object.entries(secs).map(([k, v]) => `<h4>${esc(g.name)} · ${esc(k)}</h4><div>${esc(v)}</div>`).join("")}
          </div>
        `;
      }).join("");

      const typeBadges = (a.action_types || []).map((t) => {
        if (t === "chat_gate") return `<span class="badge badge-info">Chat 闸门</span>`;
        if (t === "platform_gate") return `<span class="badge badge-purple">Platform 闸门</span>`;
        if (t === "unblock") return `<span class="badge badge-danger">阻塞待解</span>`;
        if (t === "triage") return `<span class="badge badge-warn">待分诊 Bug</span>`;
        if (t === "escalation") return `<span class="badge badge-danger">熔断升级</span>`;
        return `<span class="badge badge-neutral">持球 human</span>`;
      }).join("");

      return `
        <div class="action-item">
          <div class="action-left">
            <div class="action-head">
              ${typeBadges}
              <button class="action-id-link mono" data-act="open-drawer" data-id="${esc(a.id)}">${esc(a.id)}</button>
              <strong>${esc(a.title)}</strong>
              <span class="badge">${esc(a.tier)} 级 · ${esc(a.priority)}</span>
              ${a.masked ? `<span class="badge badge-warn">已脱敏</span>` : ""}
              ${!a.can_mutate ? `<span class="badge badge-warn mono">分支: ${esc(a.source)}</span>` : ""}
            </div>
            <div class="action-reasons">${esc((a.reasons || []).join(" · "))}</div>
            ${a.state === "blocked" && a.blocked && a.blocked.reason ? `<div class="action-reasons">阻塞原因：${esc(a.blocked.reason)}（恢复目标: <span class="mono">${esc(a.blocked.resume_to || "—")}</span>）</div>` : ""}
            ${gateDetailsHtml}
          </div>
          <div class="action-right">${buttons.join("")}</div>
        </div>
      `;
    }).join("");
  }

  function getFilteredItems() {
    const items = (state.snapshot && state.snapshot.pipeline && state.snapshot.pipeline.items) || [];
    const q = (document.getElementById("searchInput").value || "").trim().toLowerCase();
    const tf = document.getElementById("typeFilter").value;
    const tierf = document.getElementById("tierFilter").value;
    const hf = document.getElementById("holderFilter").value;
    const riskOnly = document.getElementById("riskOnlyChk").checked;

    return items.filter((it) => {
      if (tf !== "all" && it.type !== tf) return false;
      if (tierf !== "all" && it.tier !== tierf) return false;
      if (hf !== "all" && it.holder !== hf) return false;
      if (riskOnly && !(it.alerts && it.alerts.has_any)) return false;
      if (q) {
        const hay = `${it.id} ${it.title} ${it.holder} ${it.branch} ${it.state}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function executionBadge(it) {
    const execution = it.execution;
    let label, style;
    switch (execution?.state) {
      case "running": label = "测试运行中"; style = "info"; break;
      case "passed": label = "测试通过"; style = "ok"; break;
      case "failed": label = "测试失败"; style = "danger"; break;
      default: return "";
    }
    const time = typeof execution.updated_at === "string" ? execution.updated_at : "";
    const run = !it.masked && typeof execution.run_id === "string" ? execution.run_id : "";
    const hint = ["运行器记录，不代表正式验收", time ? `更新时间: ${time}` : "", run ? `运行: ${run}` : ""].filter(Boolean).join(" · ");
    return `<span class="badge badge-${style}" title="${esc(hint)}">最近执行：${label}</span>`;
  }

  function renderCard(it) {
    const pct = Math.min(100, Math.round((it.budget && it.budget.percent) || 0));
    const tokCls = it.budget && it.budget.exceeded ? "danger" : (it.budget && it.budget.warning ? "warn" : "");
    const openBM = (it.findings_summary ? (it.findings_summary.open_blocker + it.findings_summary.open_major) : 0);

    let subPills = "";
    if ((it.state === "defining" || it.state === "designing") && it.handoffs && it.handoffs.length) {
      const relevant = it.handoffs.filter((h) => (it.state === "defining" ? h.artifact === "prd" : h.artifact !== "prd"));
      const showList = relevant.length ? relevant : it.handoffs;
      subPills = `<div class="card-pills-row">${showList.map((h) => {
        const cls = h.bucket === "done" ? "pill-ok" : (h.verdict === "not_ready" ? "pill-danger" : "pill-warn");
        const icon = h.bucket === "done" ? "✓" : (h.verdict === "not_ready" ? "✗" : "⏳");
        return `<span class="pill ${cls}">${esc(h.role)} ${icon}</span>`;
      }).join("")}</div>`;
    } else if (it.state === "verifying") {
      const v = it.verifying || {};
      const pillFor = (label, st) => {
        const cls = st === "approved" ? "pill-ok" : (st === "changes_requested" ? "pill-danger" : (st === "na" ? "pill-na" : "pill-warn"));
        const icon = st === "approved" ? "✓" : (st === "changes_requested" ? "✗" : (st === "na" ? "—" : "⏳"));
        return `<span class="pill ${cls}">${label} ${icon}</span>`;
      };
      subPills = `<div class="card-pills-row">${pillFor("Rev", v.review)}${pillFor("QA", v.qa)}${pillFor("Sec", v.security)}</div>`;
    }

    const stepsHtml = (it.lifecycle_steps || []).length
      ? `<div class="mini-steps" title="生命周期阶段进度">${it.lifecycle_steps.map((s) => `<span class="mini-step ${esc(s.status)}" title="${esc(s.label)}: ${esc(s.status)}"></span>`).join("")}</div>`
      : "";

    const extraCls = it.state === "blocked" ? "is-blocked" : (it.state === "on_hold" ? "is-onhold" : "");
    return `
      <article class="wi-card ${extraCls}" data-act="open-drawer" data-id="${esc(it.id)}">
        <div class="card-top">
          <span class="card-id mono">${esc(it.id)}</span>
          <div class="card-tags">
            <span class="pill">${esc(it.type.toUpperCase())}</span>
            <span class="pill">${esc(it.tier)}</span>
            <span class="pill ${it.priority === "P0" ? "pill-danger" : ""}">${esc(it.priority)}</span>
            ${it.has_ui ? `<span class="pill pill-info">UI</span>` : ""}
            ${executionBadge(it)}
            ${it.sensitive ? `<span class="pill pill-danger">Sec</span>` : ""}
          </div>
        </div>
        <div class="card-title">${esc(it.title)}</div>
        <div class="card-meta">
          <span>状态: <strong class="mono">${esc(it.state)}</strong> · 持球: <strong>${esc(it.holder || "—")}</strong></span>
          <span>${it.bucket === "done" ? fmtHours(it.lead_time_minutes) : `${it.age_hours}h${it.stale ? " ⚠️" : ""}`}</span>
        </div>
        ${stepsHtml}
        ${subPills}
        <div class="card-footer">
          <span>
            ${openBM > 0 ? `<span class="pill pill-danger">${openBM} blocker/major</span>` : ""}
            ${it.rounds && it.rounds.rework > 0 ? `<span class="pill pill-warn">R${it.rounds.rework}</span>` : ""}
            ${it.unmigrated ? `<span class="pill pill-warn" title="此工作项尚未迁入状态分支，请运行 agentteam state migrate">未迁入状态分支</span>` : (it.worktree_behind ? `<span class="pill pill-danger" title="当前工作树 status.md 落后于分支 ${esc(it.source)}">工作树滞后</span>` : (!it.can_mutate && it.bucket !== "done" ? `<span class="pill" title="位于分支 ${esc(it.source)}">跨分支</span>` : ""))}
          </span>
          <span title="Token ${fmtTokens(it.budget && it.budget.tokens_used)} / ${fmtTokens(it.budget && it.budget.tokens_limit)}">
            ${pct}%<span class="mini-bar"><span class="${tokCls}" style="width:${pct}%"></span></span>
          </span>
        </div>
      </article>
    `;
  }

  function renderKanban() {
    const board = document.getElementById("kanbanBoard");
    const items = getFilteredItems();

    if (state.boardMode === "bucket") {
      board.className = "kanban-board mode-bucket";
      const cols = [
        { key: "todo", label: "未开始（Todo）", items: items.filter((i) => i.bucket === "todo") },
        {
          key: "in_progress",
          label: "正在执行（In Progress）",
          items: items
            .filter((i) => i.bucket === "in_progress")
            .sort((a, b) => (a.state === "blocked" ? -1 : 0) - (b.state === "blocked" ? -1 : 0)),
        },
        {
          key: "done",
          label: "已完成（Done）",
          items: items
            .filter((i) => i.bucket === "done")
            .sort((a, b) => (b.updated || "").localeCompare(a.updated || "")),
        },
      ];
      board.innerHTML = cols.map((c) => `
        <div class="kanban-col">
          <div class="col-header">
            <span class="col-title">${esc(c.label)}</span>
            <span class="col-count">${c.items.length}</span>
          </div>
          ${c.items.length ? c.items.map(renderCard).join("") : `<div class="empty-state">暂无工作项</div>`}
        </div>
      `).join("");
      return;
    }

    // Pipeline mode (active items by states.toml column)
    board.className = "kanban-board mode-pipeline";
    const cols = (state.snapshot.pipeline && state.snapshot.pipeline.columns) || [];
    const activeItems = items.filter((i) => i.bucket !== "done");
    board.innerHTML = cols.map((c) => {
      const colItems = activeItems.filter((i) => (c.states || []).includes(i.state));
      return `
        <div class="kanban-col ${c.is_side ? "col-side" : ""}">
          <div class="col-header">
            <span class="col-title">${esc(c.label)}</span>
            <span class="col-count">${colItems.length}</span>
          </div>
          ${colItems.length ? colItems.map(renderCard).join("") : `<div class="empty-state">暂无</div>`}
        </div>
      `;
    }).join("");
  }

  function renderTodosTab() {
    const todos = (state.snapshot && state.snapshot.todos) || [];
    const bf = document.getElementById("todoBucketFilter").value;
    const cf = document.getElementById("todoCatFilter").value;
    const of = document.getElementById("todoOwnerFilter").value;
    const q = (document.getElementById("todoSearchInput").value || "").trim().toLowerCase();

    const filtered = todos.filter((t) => {
      if (bf !== "all" && t.bucket !== bf) return false;
      if (cf !== "all" && t.category !== cf) return false;
      if (of !== "all" && t.owner !== of) return false;
      if (q && !`${t.work_item} ${t.work_title} ${t.title} ${t.detail}`.toLowerCase().includes(q)) return false;
      return true;
    });

    const cTodo = filtered.filter((t) => t.bucket === "todo").length;
    const cProg = filtered.filter((t) => t.bucket === "in_progress").length;
    const cDone = filtered.filter((t) => t.bucket === "done").length;
    document.getElementById("todosSummaryBadge").textContent = `未开始 ${cTodo} · 进行中 ${cProg} · 已完成 ${cDone}`;

    const tbl = document.getElementById("todosTable");
    if (!filtered.length) {
      tbl.innerHTML = `<tbody><tr><td class="empty-state">当前无活跃工作项的匹配待办（已关闭工作项的历史记录可在「全部工作项」中点开查看）</td></tr></tbody>`;
      return;
    }
    tbl.innerHTML = `
      <thead>
        <tr><th>执行状态</th><th>类别</th><th>工作项</th><th>待办内容</th><th>负责角色</th><th>细粒度状态</th><th>补充</th></tr>
      </thead>
      <tbody>
        ${filtered.map((t) => {
          const bm = BUCKET_META[t.bucket] || BUCKET_META.todo;
          return `
            <tr class="clickable" data-act="open-drawer" data-id="${esc(t.work_item)}">
              <td><span class="badge ${bm.cls}">${esc(bm.label.split("（")[0])}</span></td>
              <td><span class="pill">${esc(CAT_LABELS[t.category] || t.category)}</span></td>
              <td class="mono"><strong>${esc(t.work_item)}</strong><div class="muted-text">${esc(t.work_title)}</div></td>
              <td>${esc(t.title)}</td>
              <td class="mono">${esc(t.owner || "—")}</td>
              <td class="mono">${esc(t.status_label)}</td>
              <td class="muted-text">${esc(t.detail || "—")}</td>
            </tr>
          `;
        }).join("")}
      </tbody>
    `;
  }

  function renderAllItemsTable() {
    const items = (state.snapshot && state.snapshot.pipeline && state.snapshot.pipeline.items) || [];
    const bf = document.getElementById("tableBucketFilter").value;
    const q = (document.getElementById("tableSearchInput").value || "").trim().toLowerCase();

    const filtered = items.filter((it) => {
      if (bf !== "all" && it.bucket !== bf) return false;
      if (q && !`${it.id} ${it.title} ${it.state} ${it.holder} ${it.branch}`.toLowerCase().includes(q)) return false;
      return true;
    });

    document.getElementById("allItemsBadge").textContent = `${filtered.length} / ${items.length} 项`;
    const tbl = document.getElementById("allItemsTable");
    if (!filtered.length) {
      tbl.innerHTML = `<tbody><tr><td class="empty-state">无匹配的工作项</td></tr></tbody>`;
      return;
    }

    tbl.innerHTML = `
      <thead>
        <tr><th>ID</th><th>标题</th><th>类型 / 级别 / 优先级</th><th>执行大类</th><th>状态</th><th>持球</th><th>来源分支</th><th>返工</th><th>Token</th><th>更新时间</th></tr>
      </thead>
      <tbody>
        ${filtered.map((it) => {
          const bm = BUCKET_META[it.bucket] || BUCKET_META.todo;
          return `
            <tr class="clickable" data-act="open-drawer" data-id="${esc(it.id)}">
              <td class="mono"><strong>${esc(it.id)}</strong></td>
              <td>${esc(it.title)}</td>
              <td>${esc(it.type.toUpperCase())} / ${esc(it.tier)} / ${esc(it.priority)}</td>
              <td><span class="badge ${bm.cls}">${esc(bm.label.split("（")[0])}</span></td>
              <td class="mono">${esc(it.state)}</td>
              <td>${esc(it.holder || "—")}</td>
              <td class="mono">${esc(it.branch || "—")}</td>
              <td>${it.rounds.rework}</td>
              <td class="mono">${fmtTokens(it.budget.tokens_used)} / ${fmtTokens(it.budget.tokens_limit)}</td>
              <td class="mono muted-text">${esc((it.updated || "").replace("T", " ").slice(0, 16))}</td>
            </tr>
          `;
        }).join("")}
      </tbody>
    `;
  }

  function renderMetricsTab() {
    const m = state.snapshot.metrics;
    const roles = state.snapshot.roles || [];

    const rateCard = (title, obj) => {
      const hasData = obj.total > 0 && obj.rate != null;
      const ok = hasData && obj.rate >= obj.target;
      return `
        <div class="kpi-card">
          <div class="kpi-label">${esc(title)}（目标 ≥${obj.target}%）</div>
          <div class="kpi-val-row">
            <div class="kpi-val">${hasData ? `${obj.rate}%` : "—"}</div>
            <span class="badge ${!hasData ? "badge-neutral" : (ok ? "badge-ok" : "badge-warn")}">
              ${!hasData ? "暂无样本" : (ok ? "达标" : "待改进")}
            </span>
          </div>
          <div class="progress-track"><div class="progress-fill ${ok ? "ok" : "warn"}" style="width:${hasData ? obj.rate : 0}%"></div></div>
          <div class="kpi-sub">样本 n = ${obj.total}（一次通过 ${obj.passed}）</div>
        </div>
      `;
    };

    const blkOk = m.blocked_ratio_pct < m.blocked_target_pct;
    document.getElementById("metricsKpiGrid").innerHTML = `
      ${rateCard("一次接手通过率", m.first_pass_handoff)}
      ${rateCard("一次验证通过率", m.first_pass_verify)}
      ${rateCard("人工闸门一次通过率", m.first_pass_gate)}
      <div class="kpi-card">
        <div class="kpi-label">Blocked 等待占比（目标 &lt;${m.blocked_target_pct}%）</div>
        <div class="kpi-val-row">
          <div class="kpi-val">${m.blocked_ratio_pct}%</div>
          <span class="badge ${blkOk ? "badge-ok" : "badge-warn"}">${blkOk ? "健康" : "偏高"}</span>
        </div>
        <div class="progress-track"><div class="progress-fill ${blkOk ? "ok" : "warn"}" style="width:${Math.min(100, m.blocked_ratio_pct)}%"></div></div>
        <div class="kpi-sub">全部工作项 blocked 时长 / 总前置时间</div>
      </div>
    `;

    // Stage duration chart
    const stageAvg = m.stage_durations_avg_minutes || {};
    const stageEntries = Object.entries(stageAvg);
    document.getElementById("blockedRatioNote").textContent = `Blocked 占比 ${m.blocked_ratio_pct}%`;
    const maxMin = Math.max(1, ...stageEntries.map(([, v]) => v));
    document.getElementById("stageDurationChart").innerHTML = stageEntries.length
      ? stageEntries.map(([st, mins], idx) => `
          <div class="bar-chart-row">
            <span class="bar-chart-label mono">${esc(st)}</span>
            <div class="bar-chart-track"><div class="bar-chart-fill" style="width:${Math.max(4, Math.round((mins / maxMin) * 100))}%;background:${st === "blocked" ? "#ef4444" : STAGE_COLORS[idx % STAGE_COLORS.length]}"></div></div>
            <span class="bar-chart-val mono">${fmtHours(mins)}</span>
          </div>
        `).join("")
      : `<div class="empty-state">暂无阶段耗时样本</div>`;

    // Bug escape chart
    const escData = m.bug_escapes || { total_closed_bugs: 0, escaped_count: 0, by_role: {} };
    document.getElementById("escapeSummaryNote").textContent = `已关闭 Bug ${escData.total_closed_bugs} · 归因逃逸 ${escData.escaped_count}`;
    const escEntries = Object.entries(escData.by_role || {}).sort((a, b) => b[1] - a[1]);
    const maxEsc = Math.max(1, ...escEntries.map(([, v]) => v));
    document.getElementById("bugEscapeChart").innerHTML = escEntries.length
      ? escEntries.map(([role, cnt]) => `
          <div class="bar-chart-row">
            <span class="bar-chart-label mono">${esc(role)}</span>
            <div class="bar-chart-track"><div class="bar-chart-fill" style="width:${Math.max(8, Math.round((cnt / maxEsc) * 100))}%;background:${cnt >= 3 ? "#dc2626" : "#f59e0b"}"></div></div>
            <span class="bar-chart-val mono">${cnt} 次</span>
          </div>
        `).join("")
      : `<div class="empty-state">暂无缺陷逃逸记录</div>`;

    // Roles table
    document.getElementById("rolesTable").innerHTML = `
      <thead>
        <tr><th>角色</th><th>启用</th><th>当前持球工作项</th><th>模型档位（primary / s_tier / fallback）</th><th>挂载技能（role_skills）</th></tr>
      </thead>
      <tbody>
        ${roles.map((r) => {
          const mods = ["primary", "s_tier", "fallback"]
            .map((k) => (r.models && r.models[k] ? `${k}: ${r.models[k].alias}${r.models[k].display && r.models[k].display !== r.models[k].alias ? ` (${r.models[k].display})` : ""}` : null))
            .filter(Boolean)
            .join(" · ");
          const heldHtml = r.holding_items.length
            ? r.holding_items.map((h) => `<button class="action-id-link mono" data-act="open-drawer" data-id="${esc(h.id)}">${esc(h.id)}</button>`).join(", ")
            : `<span class="muted-text">空闲</span>`;
          return `
            <tr>
              <td><strong>${esc(r.id)}</strong> <span class="muted-text">${esc(r.name)}</span></td>
              <td><span class="badge ${r.enabled ? "badge-ok" : "badge-neutral"}">${r.enabled ? "启用" : "禁用"}</span></td>
              <td>${r.holding_count > 0 ? `<strong>${r.holding_count} 项</strong>：` : ""}${heldHtml}</td>
              <td class="mono muted-text">${esc(mods || "—")}</td>
              <td class="mono muted-text">${esc((r.skills || []).join(", ") || "—")}</td>
            </tr>
          `;
        }).join("")}
      </tbody>
    `;

    // Recently closed table
    const closed = m.recently_closed || [];
    const cTbl = document.getElementById("recentClosedTable");
    cTbl.innerHTML = closed.length
      ? `
        <thead>
          <tr><th>ID</th><th>标题</th><th>类型 / 级别</th><th>状态</th><th>Lead Time</th><th>返工</th><th>Token</th><th>关闭时间</th></tr>
        </thead>
        <tbody>
          ${closed.map((c) => `
            <tr class="clickable" data-act="open-drawer" data-id="${esc(c.id)}">
              <td class="mono"><strong>${esc(c.id)}</strong></td>
              <td>${esc(c.title)}</td>
              <td>${esc(c.type.toUpperCase())} / ${esc(c.tier)}</td>
              <td><span class="badge badge-ok">${esc(c.state)}</span></td>
              <td class="mono">${fmtHours(c.lead_time_minutes)}</td>
              <td>${c.rework}</td>
              <td class="mono">${fmtTokens(c.tokens_used)}</td>
              <td class="mono muted-text">${esc((c.updated || "").replace("T", " ").slice(0, 16))}</td>
            </tr>
          `).join("")}
        </tbody>
      `
      : `<tbody><tr><td class="empty-state">暂无已关闭工作项</td></tr></tbody>`;
  }

  function renderDrawer() {
    const it = state.drawerDetail;
    if (!it) return;
    const bm = BUCKET_META[it.bucket] || BUCKET_META.todo;
    const canAct = IS_SERVE && it.can_mutate;

    const stepperHtml = (it.lifecycle_steps || []).map((st, idx) => {
      const icon = st.status === "done" ? "✓" : (st.status === "active" ? "●" : (st.status === "paused" ? "⏸" : "○"));
      const dur = st.duration_minutes > 0 ? ` (${fmtHours(st.duration_minutes)})` : "";
      return `${idx > 0 ? `<span class="step-arrow">→</span>` : ""}<span class="step-node ${esc(st.status)}">${icon} ${esc(st.label)}${esc(dur)}</span>`;
    }).join("");

    // Checks section
    let checksHtml = "";
    if (!it.can_mutate && it.bucket !== "done") {
      checksHtml = `<div class="alert-box warn">该工作项位于分支 <strong class="mono">${esc(it.source)}</strong>（非当前 worktree）。切换分支后可执行实时门槛检查与状态操作。</div>`;
    } else if (it.checks && it.checks.length) {
      checksHtml = it.checks.map((tr) => `
        <div style="margin-bottom:10px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:5px;">
            <strong class="mono">→ ${esc(tr.to_display || tr.to)}</strong>
            ${tr.ok
              ? (canAct
                  ? `<button class="btn btn-sm btn-primary" data-act="transition-modal" data-id="${esc(it.id)}" data-to="${esc(tr.to)}">执行迁移</button>`
                  : `<button class="btn btn-sm" data-act="copy" data-cmd="${esc(`${cliPrefix()} transition ${it.id} ${tr.to} --by human --reason "推进状态"`)}">复制迁移命令</button>`)
              : `<span class="badge badge-warn">条件未满足</span>`}
          </div>
          ${(tr.checks || []).length
            ? tr.checks.map((c) => {
                const icon = c.status === "pass" ? "✓" : (c.status === "fail" ? "✗" : (c.status === "warn" ? "!" : "-"));
                return `<div class="check-row"><span class="check-${esc(c.status)}">${icon}</span><span><span class="mono">${esc(c.label)}</span>${c.detail ? ` — <span class="muted-text">${esc(c.detail)}</span>` : ""}</span></div>`;
              }).join("")
            : `<div class="check-row"><span class="check-pass">✓</span><span class="muted-text">无前置检查项</span></div>`}
        </div>
      `).join("");
    } else {
      checksHtml = `<div class="muted-text">${it.bucket === "done" ? "工作项已到达终态。" : "暂无可展示的迁移门槛检查。"}</div>`;
    }

    // AC & Design Tasks
    const acList = it.ac_tasks || [];
    const desTasks = it.design_tasks || [];
    const acHtml = (acList.length || desTasks.length) ? `
      <div class="drawer-section">
        <div class="drawer-section-head">
          <span class="drawer-section-title">需求 AC 与任务拆分进度</span>
          <span class="muted-text">AC ${acList.filter((a) => a.status === "done").length}/${acList.length}${desTasks.length ? ` · 任务 ${desTasks.filter((t) => t.status === "done").length}/${desTasks.length}` : ""}</span>
        </div>
        ${acList.length ? `
          <div class="table-wrap" style="margin-bottom:${desTasks.length ? "10px" : "0"}">
            <table class="data-table">
              <thead><tr><th>AC</th><th>标题</th><th>代码映射</th><th>测试验收</th><th>状态</th></tr></thead>
              <tbody>
                ${acList.map((a) => {
                  const ab = BUCKET_META[a.status] || BUCKET_META.todo;
                  return `<tr>
                    <td class="mono"><strong>${esc(a.id)}</strong></td>
                    <td>${esc(a.title)}</td>
                    <td class="mono muted-text">${a.implemented ? esc(a.impl_location || "已映射") : "—"}</td>
                    <td>${esc(a.test_status)}</td>
                    <td><span class="badge ${ab.cls}">${esc(ab.label.split("（")[0])}</span></td>
                  </tr>`;
                }).join("")}
              </tbody>
            </table>
          </div>
        ` : ""}
        ${desTasks.length ? `
          <div class="table-wrap">
            <table class="data-table">
              <thead><tr><th>任务</th><th>描述</th><th>改动范围</th><th>关联 AC</th><th>状态</th></tr></thead>
              <tbody>
                ${desTasks.map((t) => {
                  const tb = BUCKET_META[t.status] || BUCKET_META.todo;
                  return `<tr>
                    <td class="mono"><strong>${esc(t.id)}</strong></td>
                    <td>${esc(t.description)}</td>
                    <td class="mono muted-text">${esc(t.files || "—")}</td>
                    <td class="mono">${esc((t.ac_refs || []).join(", ") || "—")}</td>
                    <td><span class="badge ${tb.cls}">${esc(tb.label.split("（")[0])}</span></td>
                  </tr>`;
                }).join("")}
              </tbody>
            </table>
          </div>
        ` : ""}
      </div>
    ` : "";

    // Artifacts
    const arts = it.artifacts || [];
    const artsHtml = arts.length
      ? `<div class="table-wrap"><table class="data-table">
          <thead><tr><th>制品</th><th>角色</th><th>状态</th><th>轮次</th><th>过期 / 自测证据</th></tr></thead>
          <tbody>
            ${arts.map((a) => {
              const sCls = a.status === "approved" ? "pill-ok" : (a.status === "changes_requested" || a.status === "parse_error" ? "pill-danger" : (a.exists ? "pill-warn" : ""));
              const evStr = (a.evidence || []).map((e) => `${e.cmd}(${e.exit_code === 0 ? "✓" : "✗"})`).join(", ");
              const staleStr = (a.stale_inputs || []).length ? `<span class="pill pill-danger">上游过期: ${esc(a.stale_inputs.join("; "))}</span>` : "";
              return `<tr>
                <td class="mono">${esc(a.file)}</td>
                <td>${esc(a.producer)}</td>
                <td><span class="pill ${sCls}">${esc(a.status)}</span></td>
                <td>${a.round ? `R${a.round}` : "—"}</td>
                <td>${staleStr} <span class="mono muted-text">${esc(evStr || (a.exists ? "—" : "未创建"))}</span></td>
              </tr>`;
            }).join("")}
          </tbody>
        </table></div>`
      : `<div class="muted-text">当前级别无额外必需制品</div>`;

    // Handoffs & Gates
    const handoffs = it.handoffs || [];
    const gates = it.gates || [];
    const hgHtml = `
      <div class="drawer-section">
        <div class="drawer-section-head"><span class="drawer-section-title">接手验收（Handoff）与人工闸门（Gates）</span></div>
        ${handoffs.length ? `
          <div style="margin-bottom:10px;">
            <div class="muted-text" style="margin-bottom:5px;">接手验收：</div>
            <div class="card-pills-row">
              ${handoffs.map((h) => {
                const cls = h.bucket === "done" ? "pill-ok" : (h.verdict === "not_ready" ? "pill-danger" : "pill-warn");
                return `<span class="pill ${cls}">${esc(h.artifact)} → ${esc(h.role)}: ${esc(h.verdict)}${!h.is_current ? " (版本旧)" : ""}</span>`;
              }).join("")}
            </div>
          </div>
        ` : ""}
        ${gates.length ? `
          <div class="table-wrap"><table class="data-table">
            <thead><tr><th>闸门</th><th>通道</th><th>决定</th><th>审批人 / 原话</th><th>操作</th></tr></thead>
            <tbody>
              ${gates.map((g) => {
                const dCls = g.decision === "approved" ? "pill-ok" : (g.decision === "rejected" ? "pill-danger" : (g.decision === "pending" ? "pill-warn" : ""));
                let actBtn = "";
                if (g.decision === "pending") {
                  actBtn = canAct
                    ? `<button class="btn btn-sm btn-primary" data-act="gate-modal" data-id="${esc(it.id)}" data-gate="${esc(g.gate)}" data-channel="${esc(g.human_channel)}" data-def="approved">审批 / 录入</button>`
                    : `<button class="btn btn-sm" data-act="copy" data-cmd="${esc(`${cliPrefix()} gate record ${it.id} ${g.gate} --decision approved --approver "${g.human_channel === "platform" ? "platform:" : ""}<名字>" --quote "批准"`)}">复制命令</button>`;
                } else if (!g.exists && canAct && it.bucket !== "done") {
                  actBtn = `<button class="btn btn-sm" data-act="gate-request" data-id="${esc(it.id)}" data-gate="${esc(g.gate)}">发起请求</button>`;
                }
                return `<tr>
                  <td><strong>${esc(g.name)}</strong> <span class="mono muted-text">(${esc(g.gate)})</span></td>
                  <td><span class="pill">${esc(g.human_channel)}</span></td>
                  <td><span class="pill ${dCls}">${esc(g.decision)}</span></td>
                  <td>${g.approver ? `<strong>${esc(g.approver)}</strong>：${esc(g.quote)}` : `<span class="muted-text">—</span>`}</td>
                  <td>${actBtn}</td>
                </tr>`;
              }).join("")}
            </tbody>
          </table></div>
        ` : `<div class="muted-text">当前级别无适用闸门</div>`}
      </div>
    `;

    // Findings
    const findings = it.findings || [];
    const findingsHtml = findings.length
      ? findings.map((f) => `
          <div style="padding:7px 0;border-bottom:1px solid var(--border);font-size:12px;">
            <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
              <span class="pill ${f.severity === "blocker" || f.severity === "major" ? "pill-danger" : "pill-warn"}">${esc(f.id)} · ${esc(f.severity)}</span>
              <span class="pill ${f.is_closed ? "pill-ok" : ""}">${esc(f.status)}</span>
              <span class="mono muted-text">${esc(f.artifact)} · ${esc(f.location)}</span>
              ${f.status === "deferred" && !f.link ? `<span class="pill pill-danger">缺少关联 BUG/DEBT</span>` : ""}
              ${f.link ? `<span class="pill pill-info mono">→ ${esc(f.link)}</span>` : ""}
            </div>
            <div style="margin-top:4px;">${esc(f.summary)}</div>
          </div>
        `).join("")
      : `<div class="muted-text">暂无发现项</div>`;

    // Stage dwell bar + History
    const durEntries = Object.entries(it.durations_minutes || {}).filter(([, v]) => v > 0);
    const totalDur = durEntries.reduce((acc, [, v]) => acc + v, 0) || 1;
    const durBarHtml = durEntries.length
      ? `
        <div class="stacked-bar">
          ${durEntries.map(([st, v], idx) => `<div style="width:${(v / totalDur) * 100}%;background:${st === "blocked" ? "#ef4444" : STAGE_COLORS[idx % STAGE_COLORS.length]}" title="${esc(st)}: ${fmtHours(v)}"></div>`).join("")}
        </div>
        <div class="stacked-legend">
          ${durEntries.map(([st, v], idx) => `<span><span class="legend-dot" style="background:${st === "blocked" ? "#ef4444" : STAGE_COLORS[idx % STAGE_COLORS.length]}"></span>${esc(st)} ${fmtHours(v)}</span>`).join("")}
        </div>
      `
      : "";

    const histHtml = (it.history || []).length
      ? (it.history || []).map((h) => `
          <div class="check-row">
            <span class="mono muted-text" style="width:128px;flex-shrink:0;">${esc((h.at || "").replace("T", " ").slice(0, 16))}</span>
            <span><strong class="mono">${esc(h.from)} → ${esc(h.to)}</strong> (${esc(h.by)})：${esc(h.reason)}</span>
          </div>
        `).join("")
      : `<div class="muted-text">暂无状态历史</div>`;

    // Links
    const allLinks = [
      ...(it.links.parent ? [{ kind: "parent", id: it.links.parent }] : []),
      ...(it.links.bugs || []).map((x) => ({ kind: "bug", id: x })),
      ...(it.links.debts || []).map((x) => ({ kind: "debt", id: x })),
      ...(it.links.adrs || []).map((x) => ({ kind: "adr", id: x })),
    ];

    const tokPct = Math.min(100, Math.round(it.budget.percent || 0));
    const tokCls = it.budget.exceeded ? "danger" : (it.budget.warning ? "warn" : "");

    document.getElementById("drawerContent").innerHTML = `
      <div class="drawer-header">
        <div>
          <div style="display:flex;align-items:center;flex-wrap:wrap;gap:6px;">
            <span class="mono" style="font-weight:700;font-size:14px;color:var(--primary)">${esc(it.id)}</span>
            <span class="badge ${bm.cls}">${esc(bm.label.split("（")[0])}</span>
            <span class="badge">${esc(it.type.toUpperCase())} · ${esc(it.tier)} 级 · ${esc(it.priority)}</span>
            <span class="badge badge-info mono">${esc(it.state)}</span>
            ${executionBadge(it)}
            ${it.sensitive ? `<span class="badge badge-danger">Sensitive</span>` : ""}
            ${it.masked ? `<span class="badge badge-warn">已脱敏</span>` : ""}
          </div>
          <h2 class="drawer-title">${esc(it.title)}</h2>
          <div class="muted-text mono">持球: ${esc(it.holder || "—")} · 分支: ${esc(it.branch || "—")} · 来源: ${esc(it.source)} · Lead Time: ${fmtHours(it.lead_time_minutes)}</div>
        </div>
        <button class="btn btn-sm" id="closeDrawerBtn">✕</button>
      </div>

      <div class="drawer-actions">
        ${canAct ? `
          <button class="btn btn-sm" data-act="run-validate" data-id="${esc(it.id)}">运行 validate</button>
          <button class="btn btn-sm" data-act="run-check" data-id="${esc(it.id)}">刷新 check</button>
          ${it.bucket !== "done" ? `<button class="btn btn-sm btn-primary" data-act="transition-modal" data-id="${esc(it.id)}" data-to="">状态迁移 / 阻塞</button>` : ""}
        ` : `
          <button class="btn btn-sm" data-act="copy" data-cmd="${esc(`${cliPrefix()} check ${it.id}`)}">复制 check 命令</button>
          <button class="btn btn-sm" data-act="copy" data-cmd="${esc(`${cliPrefix()} validate ${it.id}`)}">复制 validate 命令</button>
          ${it.source && it.source !== "worktree" ? `<button class="btn btn-sm" data-act="copy" data-cmd="${esc(`git checkout ${it.source}`)}">复制切分支命令</button>` : ""}
        `}
      </div>

      <div id="drawerLiveOutput" class="hidden"></div>

      <div class="drawer-section">
        <div class="drawer-section-head">
          <span class="drawer-section-title">生命周期阶段进度（已完成 ✓ → 执行中 ● → 未开始 ○）</span>
        </div>
        <div class="stepper">${stepperHtml}</div>
      </div>

      <div class="drawer-section">
        <div class="drawer-section-head">
          <span class="drawer-section-title">下一阶段门槛检查（agentteam check）</span>
        </div>
        ${checksHtml}
      </div>

      ${acHtml}

      <div class="drawer-section">
        <div class="drawer-section-head">
          <span class="drawer-section-title">制品与版本链</span>
          <span class="muted-text">${arts.filter((a) => a.status === "approved").length}/${arts.length} 已批准</span>
        </div>
        ${artsHtml}
      </div>

      ${hgHtml}

      <div class="drawer-section">
        <div class="drawer-section-head">
          <span class="drawer-section-title">发现项清单（agentteam findings）</span>
          <span class="muted-text">未关闭 ${it.findings_summary.open_total} / 共 ${it.findings_summary.total}</span>
        </div>
        ${findingsHtml}
      </div>

      <div class="drawer-section">
        <div class="drawer-section-head">
          <span class="drawer-section-title">预算、返工与关联项</span>
          <span class="mono">${tokPct}%</span>
        </div>
        <div class="progress-track" style="margin-bottom:7px;"><div class="progress-fill ${tokCls}" style="width:${tokPct}%"></div></div>
        <div class="muted-text" style="margin-bottom:8px;">
          Token：${fmtTokens(it.budget.tokens_used)} / ${fmtTokens(it.budget.tokens_limit)} · 返工 ${it.rounds.rework} 轮 · 接手拒收 ${it.rounds.handoff} 轮 · 重开 ${it.rounds.reopen} 次
        </div>
        ${allLinks.length ? `
          <div class="card-pills-row">
            ${allLinks.map((l) => `<span class="pill pill-info mono">${esc(l.kind)}: ${esc(l.id)}</span>`).join("")}
          </div>
        ` : `<div class="muted-text">无关联工作项 / ADR</div>`}
      </div>

      <div class="drawer-section">
        <div class="drawer-section-head">
          <span class="drawer-section-title">阶段耗时分布与状态历史</span>
        </div>
        ${durBarHtml}
        ${histHtml}
      </div>
    `;

    document.getElementById("closeDrawerBtn").addEventListener("click", closeDrawer);
  }

  /* ---- Interactive Modals (serve mode) ---- */

  function openNewItemModal() {
    openModal(`
      <h3 class="modal-title">新建 / 分诊工作项（agentteam new）</h3>
      <div class="alert-box">仅在当前 worktree 的 <span class="mono">docs/work/</span> 下生成工作项骨架，不会自动 git commit 或 push。</div>
      <form id="newItemForm">
        <div class="form-grid-2">
          <div class="form-group">
            <label>类型</label>
            <select class="select" name="type" id="niType">
              <option value="req">req（需求）</option>
              <option value="bug">bug（缺陷）</option>
              <option value="debt">debt（技术债）</option>
              <option value="inc">inc（线上事故）</option>
            </select>
          </div>
          <div class="form-group">
            <label>Slug（小写英文、数字、连字符）</label>
            <input class="input mono" name="slug" required pattern="[a-z0-9][a-z0-9-]*" placeholder="e.g. export-orders" />
          </div>
        </div>
        <div class="form-group">
          <label>标题</label>
          <input class="input" name="title" required placeholder="简明描述工作项目标" />
        </div>
        <div class="form-grid-2">
          <div class="form-group">
            <label>级别（Tier）</label>
            <select class="select" name="tier">
              <option value="S">S 级（小型变更）</option>
              <option value="M" selected>M 级（标准功能）</option>
              <option value="L">L 级（架构/复杂）</option>
            </select>
          </div>
          <div class="form-group">
            <label>优先级（Priority）</label>
            <select class="select" name="priority">
              <option value="P0">P0（最高/抢占）</option>
              <option value="P1" selected>P1（高）</option>
              <option value="P2">P2（中）</option>
              <option value="P3">P3（低）</option>
            </select>
          </div>
        </div>
        <div class="form-grid-2">
          <div class="form-group hidden" id="niSeverityWrap">
            <label>缺陷严重级（仅 bug）</label>
            <select class="select" name="severity">
              <option value="">（暂不定级）</option>
              <option value="S1">S1（致命）</option>
              <option value="S2">S2（严重）</option>
              <option value="S3">S3（一般）</option>
              <option value="S4">S4（轻微）</option>
            </select>
          </div>
          <div class="form-group">
            <label>父工作项 ID（可选）</label>
            <input class="input mono" name="parent" placeholder="如 REQ-0001" />
          </div>
        </div>
        <div style="display:flex;flex-wrap:wrap;gap:14px;margin:8px 0;">
          <label class="inline-check"><input type="checkbox" name="ui" /> 涉及界面（has_ui）</label>
          <label class="inline-check"><input type="checkbox" name="sensitive" /> 命中敏感路径（sensitive）</label>
          <label class="inline-check"><input type="checkbox" name="branch" /> 同时创建并切换工作分支（--branch）</label>
        </div>
        <div id="niError" class="alert-box danger hidden"></div>
        <div class="modal-footer">
          <button type="button" class="btn" id="niCancel">取消</button>
          <button type="submit" class="btn btn-primary">创建工作项</button>
        </div>
      </form>
    `);

    const typeSel = document.getElementById("niType");
    const sevWrap = document.getElementById("niSeverityWrap");
    typeSel.addEventListener("change", () => sevWrap.classList.toggle("hidden", typeSel.value !== "bug"));
    document.getElementById("niCancel").addEventListener("click", closeModal);
    document.getElementById("newItemForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const payload = {
        type: fd.get("type"),
        slug: (fd.get("slug") || "").trim(),
        title: (fd.get("title") || "").trim(),
        tier: fd.get("tier"),
        priority: fd.get("priority"),
        severity: fd.get("type") === "bug" ? (fd.get("severity") || "") : "",
        parent: (fd.get("parent") || "").trim(),
        ui: fd.get("ui") === "on",
        sensitive: fd.get("sensitive") === "on",
        branch: fd.get("branch") === "on",
      };
      const res = await apiPost("/api/items", payload);
      if (!res.ok) {
        const errEl = document.getElementById("niError");
        errEl.textContent = res.data.error || res.data.output || "创建失败";
        errEl.classList.remove("hidden");
        return;
      }
      closeModal();
      await refreshBoard(true, true);
      const newId = res.data.data && res.data.data.id;
      showToast(`✓ 已创建 ${newId || "新工作项"}（仅写入本地工作区，未自动 commit）`);
      if (newId) await loadDrawerDetail(newId);
    });
  }

  function openGateRecordModal(workId, gateId, channel, defaultDecision) {
    const isPlatform = channel === "platform";
    openModal(`
      <h3 class="modal-title">${isPlatform ? "录入 Platform 闸门记录" : "审批 Chat 闸门"}：${esc(workId)} / ${esc(gateId)}</h3>
      ${isPlatform
        ? `<div class="alert-box warn"><strong>Platform 闸门规则：</strong>看板不能代替你在 GitHub/GitLab/CI 上合并 PR 或触发生产部署。请先在平台完成操作，再勾选确认并录入审批记录（approver 必须以 <span class="mono">platform:</span> 开头）。</div>`
        : `<div class="alert-box">提交后将调用 <span class="mono">agentteam gate record</span> 写入 <span class="mono">gates/${esc(gateId)}.md</span>（不自动 commit）。</div>`}
      <form id="gateRecForm">
        <div class="form-group">
          <label>审批决定</label>
          <select class="select" name="decision">
            <option value="approved" ${defaultDecision === "approved" ? "selected" : ""}>approved（批准）</option>
            <option value="rejected" ${defaultDecision === "rejected" ? "selected" : ""}>rejected（驳回）</option>
          </select>
        </div>
        <div class="form-group">
          <label>审批人 ${isPlatform ? '（必须以 platform: 开头）' : ''}</label>
          <input class="input mono" name="approver" required value="${isPlatform ? "platform:" : ""}" placeholder="${isPlatform ? "platform:alice" : "alice"}" />
        </div>
        <div class="form-group">
          <label>原话 / 审批理由（必填）</label>
          <textarea class="textarea" name="quote" rows="3" required placeholder="例如：批准，方案与风险缓解措施清晰"></textarea>
        </div>
        ${isPlatform ? `
          <div class="form-group">
            <label class="inline-check">
              <input type="checkbox" name="platform_confirmed" required />
              <span>我确认已在代码托管平台 / CI 环境亲自完成该闸门操作</span>
            </label>
          </div>
        ` : ""}
        <div id="grError" class="alert-box danger hidden"></div>
        <div class="modal-footer">
          <button type="button" class="btn" id="grCancel">取消</button>
          <button type="submit" class="btn btn-primary">提交记录</button>
        </div>
      </form>
    `);

    document.getElementById("grCancel").addEventListener("click", closeModal);
    document.getElementById("gateRecForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const res = await apiPost(`/api/items/${encodeURIComponent(workId)}/gate/record`, {
        gate: gateId,
        decision: fd.get("decision"),
        approver: (fd.get("approver") || "").trim(),
        quote: (fd.get("quote") || "").trim(),
        platform_confirmed: isPlatform ? fd.get("platform_confirmed") === "on" : false,
      });
      if (!res.ok) {
        const errEl = document.getElementById("grError");
        errEl.textContent = res.data.error || res.data.output || "记录失败";
        errEl.classList.remove("hidden");
        return;
      }
      closeModal();
      await refreshBoard(true, true);
      showToast(`✓ 已记录闸门 ${workId}/${gateId}（未自动 git commit）`);
    });
  }

  function openTransitionModal(workId, prefillTo) {
    const it = (state.drawerDetail && state.drawerDetail.id === workId)
      ? state.drawerDetail
      : ((state.snapshot.pipeline && state.snapshot.pipeline.items) || []).find((x) => x.id === workId);
    const candidates = (it && it.checks ? it.checks.map((c) => c.to) : []);
    const options = Array.from(new Set([...(prefillTo ? [prefillTo] : []), ...candidates, "blocked", "on_hold", "cancelled"]));

    openModal(`
      <h3 class="modal-title">执行状态迁移：${esc(workId)}</h3>
      <div class="alert-box">底层调用 <span class="mono">agentteam transition</span>，若不满足 <span class="mono">states.toml</span> 前置条件将拒绝写入。</div>
      <form id="trForm">
        <div class="form-grid-2">
          <div class="form-group">
            <label>目标状态（to）</label>
            <select class="select mono" name="to" id="trToSel">
              ${options.map((o) => `<option value="${esc(o)}" ${o === prefillTo ? "selected" : ""}>${esc(o)}</option>`).join("")}
            </select>
          </div>
          <div class="form-group">
            <label>操作者（--by）</label>
            <select class="select mono" name="by">
              <option value="human" selected>human</option>
              <option value="cto">cto</option>
            </select>
          </div>
        </div>
        <div id="trBlockedFields" class="${prefillTo === "blocked" ? "" : "hidden"}">
          <div class="form-group">
            <label>阻塞原因（--blocked-reason）</label>
            <input class="input" name="blocked_reason" placeholder="说明阻塞依赖或等待事项" />
          </div>
          <div class="form-group">
            <label>解除阻塞责任方（--unblock-by）</label>
            <input class="input mono" name="unblock_by" value="human" placeholder="human 或角色 ID" />
          </div>
        </div>
        <div class="form-group">
          <label>迁移依据（--reason，必填）</label>
          <input class="input" name="reason" required placeholder="说明推进/回退/解阻的依据" />
        </div>
        <div id="trError" class="alert-box danger hidden"></div>
        <div class="modal-footer">
          <button type="button" class="btn" id="trCancel">取消</button>
          <button type="submit" class="btn btn-primary">执行迁移</button>
        </div>
      </form>
    `);

    const toSel = document.getElementById("trToSel");
    const blkFields = document.getElementById("trBlockedFields");
    toSel.addEventListener("change", () => blkFields.classList.toggle("hidden", toSel.value !== "blocked"));
    document.getElementById("trCancel").addEventListener("click", closeModal);
    document.getElementById("trForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const res = await apiPost(`/api/items/${encodeURIComponent(workId)}/transition`, {
        to: fd.get("to"),
        by: fd.get("by"),
        reason: (fd.get("reason") || "").trim(),
        blocked_reason: (fd.get("blocked_reason") || "").trim(),
        unblock_by: (fd.get("unblock_by") || "").trim(),
      });
      if (!res.ok) {
        const errEl = document.getElementById("trError");
        errEl.textContent = res.data.output || res.data.error || "迁移失败";
        errEl.classList.remove("hidden");
        return;
      }
      closeModal();
      await refreshBoard(true, true);
      showToast(`✓ ${workId} 已迁移至 ${res.data.data && res.data.data.to ? res.data.data.to : fd.get("to")}（未自动 git commit）`);
    });
  }

  async function handleGlobalAction(target) {
    const act = target.dataset.act;
    if (!act) return;

    if (act === "open-drawer") {
      await loadDrawerDetail(target.dataset.id);
      return;
    }
    if (act === "copy") {
      await copyText(target.dataset.cmd || "");
      return;
    }
    if (act === "toggle-gate") {
      const k = target.dataset.key;
      state.expandedGates[k] = !state.expandedGates[k];
      renderActionCenter();
      return;
    }
    if (act === "gate-modal") {
      openGateRecordModal(target.dataset.id, target.dataset.gate, target.dataset.channel, target.dataset.def || "approved");
      return;
    }
    if (act === "gate-request") {
      const res = await apiPost(`/api/items/${encodeURIComponent(target.dataset.id)}/gate/request`, { gate: target.dataset.gate });
      if (!res.ok) {
        showToast(`✗ 发起闸门失败：\n${res.data.output || res.data.error}`, 5000);
        return;
      }
      await refreshBoard(true, true);
      showToast(`✓ 已生成 gates/${target.dataset.gate}.md（未自动 git commit）`);
      return;
    }
    if (act === "transition-modal") {
      openTransitionModal(target.dataset.id, target.dataset.to || "");
      return;
    }
    if (act === "unblock") {
      openTransitionModal(target.dataset.id, "resume");
      return;
    }
    if (act === "triage-bug") {
      openTransitionModal(target.dataset.id, "triaged");
      return;
    }
    if (act === "run-validate") {
      const res = await apiPost(`/api/items/${encodeURIComponent(target.dataset.id)}/validate`, {});
      const box = document.getElementById("drawerLiveOutput");
      if (box) {
        box.className = `alert-box ${res.ok ? "" : "danger"} mono`;
        box.style.whiteSpace = "pre-wrap";
        box.textContent = res.data.output || res.data.error || "校验完成";
      }
      showToast(res.ok ? "✓ validate 全部通过" : "✗ validate 存在未通过项");
      return;
    }
    if (act === "run-check") {
      await loadDrawerDetail(target.dataset.id, true);
      showToast("✓ 已刷新门槛检查");
    }
  }

  function renderAll() {
    if (!state.snapshot) return;
    renderHeader();
    renderKpiStrip();
    renderActionCenter();
    renderKanban();
    renderTodosTab();
    renderAllItemsTable();
    renderMetricsTab();
  }

  function bindEvents() {
    // Serve-only controls
    if (IS_SERVE) {
      document.getElementById("autoRefreshWrap").classList.remove("hidden");
      document.getElementById("refreshBtn").classList.remove("hidden");
      document.getElementById("newItemBtn").classList.remove("hidden");
      document.getElementById("refreshBtn").addEventListener("click", () => refreshBoard(false));
      document.getElementById("newItemBtn").addEventListener("click", openNewItemModal);
      state.pollTimer = setInterval(() => {
        const autoOn = document.getElementById("autoRefreshChk").checked;
        if (autoOn && !state.modalOpen && document.visibilityState === "visible") {
          refreshBoard(true);
        }
      }, 10000);
    }

    // Dirty files button
    document.getElementById("dirtyFilesBtn").addEventListener("click", () => {
      const files = (state.snapshot && state.snapshot.meta && state.snapshot.meta.dirty_work_files) || [];
      openModal(`
        <h3 class="modal-title">工作区未提交的制品文件（${files.length}）</h3>
        <div class="alert-box warn">看板严格遵循 agent-team Git 规范，绝不自动执行 git commit 或 git push。请由对应角色或人工按提交规范审核提交。</div>
        <div class="drawer-section mono" style="font-size:12px;white-space:pre-wrap;">${esc(files.join("\n"))}</div>
        <div class="modal-footer"><button class="btn btn-primary" id="dfClose">知道了</button></div>
      `);
      document.getElementById("dfClose").addEventListener("click", closeModal);
    });

    // Main Tabs
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.activeTab = btn.dataset.tab;
        ["board", "todos", "table", "metrics"].forEach((t) => {
          document.getElementById(`view-${t}`).classList.toggle("hidden", t !== state.activeTab);
        });
      });
    });

    // Board mode switch (bucket vs pipeline)
    document.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        state.boardMode = btn.dataset.boardMode;
        renderKanban();
      });
    });

    // Collapse action center
    document.getElementById("toggleActionCenterBtn").addEventListener("click", () => {
      state.actionCollapsed = !state.actionCollapsed;
      renderActionCenter();
    });

    // Filters
    ["searchInput", "typeFilter", "tierFilter", "holderFilter", "riskOnlyChk"].forEach((id) => {
      document.getElementById(id).addEventListener("input", renderKanban);
      document.getElementById(id).addEventListener("change", renderKanban);
    });
    ["todoBucketFilter", "todoCatFilter", "todoOwnerFilter", "todoSearchInput"].forEach((id) => {
      document.getElementById(id).addEventListener("input", renderTodosTab);
      document.getElementById(id).addEventListener("change", renderTodosTab);
    });
    ["tableBucketFilter", "tableSearchInput"].forEach((id) => {
      document.getElementById(id).addEventListener("input", renderAllItemsTable);
      document.getElementById(id).addEventListener("change", renderAllItemsTable);
    });

    // Overlay backdrops & Escape key
    document.getElementById("drawerOverlay").addEventListener("click", (e) => {
      if (e.target.id === "drawerOverlay") closeDrawer();
    });
    document.getElementById("modalOverlay").addEventListener("click", (e) => {
      if (e.target.id === "modalOverlay") closeModal();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (state.modalOpen) closeModal();
        else if (state.drawerItemId) closeDrawer();
      }
    });

    // Global delegated clicks
    document.addEventListener("click", (e) => {
      const target = e.target.closest("[data-act]");
      if (target) {
        e.stopPropagation();
        handleGlobalAction(target);
      }
    });
  }

  initTheme();
  bindEvents();
  refreshBoard(true);
})();
