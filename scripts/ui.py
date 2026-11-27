"""
Antigravity 技能统计与瘦身本地 Web 面板。
基于 Python 标准库 http.server 提供零依赖、零模型 Token 消耗的可视化仪表盘，
支持查看四梯队排行、上下文健康度、搜索筛选僵尸技能及安全归档/还原。
"""

import argparse
import json
import os
import sys
import webbrowser
from functools import partial
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import analyzer
import slimmer

INDEX_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Gods AGY Skill Stats · 本地技能健康看板</title>
  <style>
    :root {
      --bg: #f4f6f9;
      --card: #ffffff;
      --text: #1e293b;
      --muted: #64748b;
      --border: #e2e8f0;
      --accent: #0d9488;
      --accent-soft: #ccfbf1;
      --warn: #d97706;
      --warn-soft: #fef3c7;
      --danger: #dc2626;
      --danger-soft: #fee2e2;
      --ok: #16a34a;
      --ok-soft: #dcfce7;
      --shadow: 0 2px 10px rgba(15, 23, 42, 0.06);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }
    .container { max-width: 1120px; margin: 0 auto; padding: 20px 18px 48px; }
    .topbar {
      display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
      gap: 12px; margin-bottom: 18px;
    }
    .brand { display: flex; align-items: center; gap: 10px; }
    .brand-badge {
      width: 34px; height: 34px; border-radius: 10px; background: #0f172a;
      color: #2dd4bf; display: grid; place-items: center; font-weight: 700; font-size: 16px;
      border: 2px solid #2dd4bf;
    }
    .brand h1 { font-size: 19px; margin: 0; }
    .brand .sub { font-size: 12px; color: var(--muted); }
    .actions { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
    button {
      border: 1px solid var(--border); background: var(--card); color: var(--text);
      padding: 7px 14px; border-radius: 8px; font-size: 13px; cursor: pointer;
      font-weight: 500; transition: all .15s ease;
    }
    button:hover { border-color: #cbd5e1; background: #f8fafc; }
    button.primary { background: var(--accent); border-color: var(--accent); color: #fff; }
    button.primary:hover { filter: brightness(0.95); }
    button.danger { background: var(--danger); border-color: var(--danger); color: #fff; }
    button:disabled { opacity: 0.45; cursor: not-allowed; }
    .grid-kpi {
      display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 12px; margin-bottom: 16px;
    }
    .card {
      background: var(--card); border: 1px solid var(--border); border-radius: 14px;
      padding: 16px; box-shadow: var(--shadow);
    }
    .kpi-label { font-size: 12px; color: var(--muted); margin-bottom: 6px; }
    .kpi-value { font-size: 26px; font-weight: 700; letter-spacing: -0.02em; }
    .kpi-sub { font-size: 12px; color: var(--muted); margin-top: 4px; }
    .pill {
      display: inline-block; padding: 2px 9px; border-radius: 999px;
      font-size: 12px; font-weight: 600;
    }
    .pill.healthy { background: var(--ok-soft); color: var(--ok); }
    .pill.warning { background: var(--warn-soft); color: var(--warn); }
    .pill.truncated { background: var(--danger-soft); color: var(--danger); }
    .pill.tier1 { background: var(--accent-soft); color: #0f766e; }
    .pill.tier2 { background: #e0f2fe; color: #0369a1; }
    .pill.tier3 { background: #f1f5f9; color: #475569; }
    .bar-wrap { margin-bottom: 16px; }
    .bar-track {
      height: 14px; border-radius: 999px; overflow: hidden; background: #e2e8f0;
      display: flex; margin: 10px 0 8px;
    }
    .seg-t1 { background: #0d9488; }
    .seg-t2 { background: #38bdf8; }
    .seg-t3 { background: #cbd5e1; }
    .legend { display: flex; gap: 16px; flex-wrap: wrap; font-size: 12px; color: var(--muted); }
    .dot { display: inline-block; width: 9px; height: 9px; border-radius: 50%; margin-right: 5px; }
    .tabs { display: flex; gap: 6px; flex-wrap: wrap; margin-bottom: 12px; }
    .tab-btn {
      border-radius: 999px; padding: 6px 14px; font-size: 13px; background: #fff;
    }
    .tab-btn.active { background: #0f172a; color: #fff; border-color: #0f172a; }
    .toolbar {
      display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
      justify-content: space-between; margin-bottom: 12px;
    }
    .search-box { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    input[type="text"], select {
      border: 1px solid var(--border); border-radius: 8px; padding: 7px 10px;
      font-size: 13px; background: #fff; color: var(--text); outline: none;
    }
    input[type="text"]:focus, select:focus { border-color: var(--accent); }
    .table-wrap { overflow-x: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 13px; }
    th, td { padding: 10px 8px; border-bottom: 1px solid var(--border); text-align: left; }
    th { font-size: 12px; color: var(--muted); font-weight: 600; white-space: nowrap; }
    tr:hover td { background: #f8fafc; }
    code {
      background: #f1f5f9; padding: 2px 6px; border-radius: 5px;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px;
    }
    .banner {
      padding: 10px 14px; border-radius: 10px; font-size: 13px; margin-bottom: 14px;
      display: none; align-items: center; justify-content: space-between; gap: 10px;
    }
    .banner.show { display: flex; }
    .banner.info { background: #eff6ff; border: 1px solid #bfdbfe; color: #1d4ed8; }
    .banner.warn { background: var(--warn-soft); border: 1px solid #fde68a; color: #92400e; }
    .banner.ok { background: var(--ok-soft); border: 1px solid #bbf7d0; color: #166534; }
    .modal-mask {
      position: fixed; inset: 0; background: rgba(15, 23, 42, 0.45);
      display: none; align-items: center; justify-content: center; padding: 16px; z-index: 50;
    }
    .modal-mask.open { display: flex; }
    .modal {
      background: #fff; border-radius: 14px; max-width: 620px; width: 100%;
      padding: 18px; box-shadow: 0 20px 50px rgba(0, 0, 0, 0.2);
      max-height: 82vh; display: flex; flex-direction: column;
    }
    .modal h3 { margin: 0 0 8px; font-size: 16px; }
    .modal-list {
      overflow-y: auto; border: 1px solid var(--border); border-radius: 8px;
      padding: 8px 12px; margin: 10px 0; font-size: 12px; max-height: 300px;
      background: #f8fafc;
    }
    .modal-footer { display: flex; justify-content: flex-end; gap: 8px; margin-top: 8px; }
    .empty { text-align: center; color: var(--muted); padding: 28px 12px; font-size: 13px; }
  </style>
</head>
<body>
  <div class="container">
    <div class="topbar">
      <div class="brand">
        <div class="brand-badge">G</div>
        <div>
          <h1>Gods AGY Skill Stats</h1>
          <div class="sub">纯本地扫描分析 · 零模型 Token 消耗 · 可逆安全归档</div>
        </div>
      </div>
      <div class="actions">
        <button id="btn-refresh">刷新数据</button>
        <button id="btn-preview-agency" class="primary">一键预览归档 Agency 僵尸技能</button>
      </div>
    </div>

    <div id="status-banner" class="banner"></div>

    <div class="grid-kpi">
      <div class="card">
        <div class="kpi-label">上下文健康度评分</div>
        <div class="kpi-value" id="kpi-score">--</div>
        <div class="kpi-sub" id="kpi-status-wrap">加载中...</div>
      </div>
      <div class="card">
        <div class="kpi-label">常驻激活技能总数</div>
        <div class="kpi-value" id="kpi-budget">--</div>
        <div class="kpi-sub" id="kpi-budget-sub">建议阈值 ≤ 50 个</div>
      </div>
      <div class="card">
        <div class="kpi-label">零调用僵尸技能 (Tier 3)</div>
        <div class="kpi-value" id="kpi-zombies">--</div>
        <div class="kpi-sub" id="kpi-standalone-sub">--</div>
      </div>
      <div class="card">
        <div class="kpi-label">已扫描历史会话 / 有效利用率</div>
        <div class="kpi-value" id="kpi-convs">--</div>
        <div class="kpi-sub" id="kpi-util-sub">--</div>
      </div>
    </div>

    <div class="card bar-wrap">
      <div style="display:flex;justify-content:space-between;align-items:center;font-size:13px;font-weight:600;">
        <span>常驻技能梯队结构分布</span>
        <span id="disabled-note" style="font-size:12px;color:var(--muted);font-weight:400;"></span>
      </div>
      <div class="bar-track" id="tier-bar"></div>
      <div class="legend" id="tier-legend"></div>
    </div>

    <div class="card">
      <div class="tabs">
        <button class="tab-btn active" data-tab="active">活跃排行 (Tier 1 &amp; 2)</button>
        <button class="tab-btn" data-tab="zombies">僵尸技能清理 (Tier 3)</button>
        <button class="tab-btn" data-tab="disabled">已停用/归档插件技能</button>
        <button class="tab-btn" data-tab="orphan">历史遗留失效 (Orphan)</button>
      </div>

      <div class="toolbar">
        <div class="search-box">
          <input type="text" id="search-input" placeholder="按技能名称或类别搜索..." style="min-width:240px;" />
          <select id="category-filter">
            <option value="">全部来源类别</option>
            <option value="standalone">standalone（全局散装）</option>
            <option value="builtin">builtin（内置）</option>
            <option value="plugin:">plugin（插件）</option>
            <option value="workspace">workspace（工作区）</option>
          </select>
        </div>
        <div class="actions" id="tab-actions"></div>
      </div>

      <div class="table-wrap" id="table-container">
        <div class="empty">正在扫描本地日志...</div>
      </div>
    </div>
  </div>

  <div class="modal-mask" id="modal-mask">
    <div class="modal">
      <h3 id="modal-title">操作预览</h3>
      <div id="modal-desc" style="font-size:13px;color:var(--muted);"></div>
      <div class="modal-list" id="modal-list"></div>
      <div class="modal-footer">
        <button id="modal-cancel">取消</button>
        <button id="modal-confirm" class="primary">确认执行</button>
      </div>
    </div>
  </div>

  <script>
    const state = {
      data: null,
      tab: "active",
      search: "",
      category: "",
      selectedZombies: new Set(),
      selectedDisabled: new Set(),
      pendingAction: null
    };

    const STATUS_MAP = {
      healthy: { label: "健康 · 未超出预算", cls: "healthy" },
      warning: { label: "接近上限 · 建议清理", cls: "warning" },
      truncated: { label: "预算超标 · 存在截断风险", cls: "truncated" }
    };

    function esc(str) {
      return String(str ?? "").replace(/[&<>"']/g, s => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
      }[s]));
    }

    function showBanner(msg, type = "info") {
      const el = document.getElementById("status-banner");
      el.className = `banner show ${type}`;
      el.innerHTML = `<span>${esc(msg)}</span><button onclick="this.parentElement.classList.remove('show')">关闭</button>`;
    }

    async function fetchStats() {
      const resp = await fetch("/api/stats");
      if (!resp.ok) throw new Error("获取统计数据失败");
      state.data = await resp.json();
      state.selectedZombies.clear();
      state.selectedDisabled.clear();
      render();
    }

    function render() {
      const d = state.data;
      if (!d) return;

      const st = STATUS_MAP[d.health.status] || STATUS_MAP.warning;
      document.getElementById("kpi-score").textContent = `${d.health.score} / 100`;
      document.getElementById("kpi-status-wrap").innerHTML = `<span class="pill ${st.cls}">${st.label}</span>`;

      document.getElementById("kpi-budget").textContent = `${d.active_budget_skills_count}`;
      document.getElementById("kpi-budget-sub").textContent = `建议上限 ≤ ${d.health.healthy_limit} 个（当前已安装总计 ${d.total_installed_skills}）`;

      document.getElementById("kpi-zombies").textContent = `${d.zombie_skills_count}`;
      document.getElementById("kpi-standalone-sub").textContent = `其中可安全归档散装技能 ${d.standalone_zombies_count} 个`;

      document.getElementById("kpi-convs").textContent = `${d.total_conversations_scanned}`;
      document.getElementById("kpi-util-sub").textContent = `常驻技能有效利用率 ${d.health.utilization_rate_pct}%`;

      const total = Math.max(1, d.active_budget_skills_count);
      const p1 = (d.tier1_count / total) * 100;
      const p2 = (d.tier2_count / total) * 100;
      const p3 = (d.zombie_skills_count / total) * 100;
      document.getElementById("tier-bar").innerHTML = `
        <div class="seg-t1" style="width:${p1}%" title="Tier 1: ${d.tier1_count}"></div>
        <div class="seg-t2" style="width:${p2}%" title="Tier 2: ${d.tier2_count}"></div>
        <div class="seg-t3" style="width:${p3}%" title="Tier 3: ${d.zombie_skills_count}"></div>
      `;
      document.getElementById("tier-legend").innerHTML = `
        <span><i class="dot" style="background:#0d9488"></i>Tier 1 核心常用 (≥5次): <b>${d.tier1_count}</b></span>
        <span><i class="dot" style="background:#38bdf8"></i>Tier 2 偶尔使用 (1~4次): <b>${d.tier2_count}</b></span>
        <span><i class="dot" style="background:#cbd5e1"></i>Tier 3 零调用僵尸: <b>${d.zombie_skills_count}</b></span>
        <span>Orphan 历史失效: <b>${d.orphan_skills_count}</b></span>
      `;
      document.getElementById("disabled-note").textContent =
        `已停用插件内技能（不占上下文）：${d.disabled_plugin_skills_count} 个`;

      renderTabActions();
      renderTable();
    }

    function matchFilter(item) {
      const q = state.search.trim().toLowerCase();
      const cat = state.category;
      if (q) {
        const hay = `${item.name} ${item.category || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      if (cat && item.category) {
        if (cat === "plugin:") {
          if (!item.category.startsWith("plugin:")) return false;
        } else if (item.category !== cat) {
          return false;
        }
      }
      return true;
    }

    function renderTabActions() {
      const box = document.getElementById("tab-actions");
      if (state.tab === "zombies") {
        const count = state.selectedZombies.size;
        box.innerHTML = `
          <button onclick="selectStandaloneFiltered()">全选当前筛选散装项</button>
          <button class="primary" ${count ? "" : "disabled"} onclick="previewArchiveSelected()">
            预览归档已选 (${count})
          </button>
        `;
      } else if (state.tab === "disabled") {
        const archivedItems = (state.data.disabled_skills || []).filter(
          x => x.category === "plugin:archived-skills"
        );
        const count = state.selectedDisabled.size;
        box.innerHTML = archivedItems.length
          ? `<button class="primary" ${count ? "" : "disabled"} onclick="previewRestoreSelected()">还原已选技能 (${count})</button>`
          : "";
      } else {
        box.innerHTML = "";
      }
    }

    function renderTable() {
      const container = document.getElementById("table-container");
      const d = state.data;

      if (state.tab === "active") {
        const rows = d.active_skills.filter(matchFilter);
        if (!rows.length) {
          container.innerHTML = `<div class="empty">没有匹配的活跃技能</div>`;
          return;
        }
        container.innerHTML = `
          <table>
            <thead>
              <tr>
                <th>#</th><th>梯队</th><th>技能名称</th><th>来源类别</th>
                <th>调用次数</th><th>首次使用</th><th>最近使用</th><th>距今天数</th><th>会话数</th>
              </tr>
            </thead>
            <tbody>
              ${rows.map((r, idx) => `
                <tr>
                  <td>${idx + 1}</td>
                  <td><span class="pill ${r.tier}">${r.tier === "tier1" ? "Tier 1" : "Tier 2"}</span></td>
                  <td><code>${esc(r.name)}</code></td>
                  <td>${esc(r.category)}</td>
                  <td><b>${r.count}</b></td>
                  <td>${esc(r.first_used)}</td>
                  <td>${esc(r.last_used)}</td>
                  <td>${r.days_since_last_used !== null ? `${r.days_since_last_used} 天` : "未知"}</td>
                  <td>${r.conv_count}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>`;
      } else if (state.tab === "zombies") {
        const rows = d.zombie_skills.filter(matchFilter);
        if (!rows.length) {
          container.innerHTML = `<div class="empty">没有匹配的零调用僵尸技能</div>`;
          return;
        }
        container.innerHTML = `
          <table>
            <thead>
              <tr>
                <th style="width:36px;">选</th><th>技能名称</th><th>来源类别</th><th>操作说明</th>
              </tr>
            </thead>
            <tbody>
              ${rows.map(r => {
                const canArchive = r.category === "standalone";
                const checked = state.selectedZombies.has(r.name) ? "checked" : "";
                return `
                  <tr>
                    <td>
                      <input type="checkbox" ${canArchive ? "" : "disabled"} ${checked}
                        onchange="toggleZombie('${esc(r.name)}', this.checked)" />
                    </td>
                    <td><code>${esc(r.name)}</code></td>
                    <td>${esc(r.category)}</td>
                    <td style="color:var(--muted);font-size:12px;">
                      ${canArchive ? "可安全移入 archived-skills（disabled）" : "属内置或插件，请通过插件开关整体管理"}
                    </td>
                  </tr>
                `;
              }).join("")}
            </tbody>
          </table>`;
      } else if (state.tab === "disabled") {
        const rows = (d.disabled_skills || []).filter(matchFilter);
        if (!rows.length) {
          container.innerHTML = `<div class="empty">暂无已停用或已归档的插件技能</div>`;
          return;
        }
        container.innerHTML = `
          <table>
            <thead>
              <tr>
                <th style="width:36px;">选</th><th>技能名称</th><th>所属插件</th><th>历史调用</th>
              </tr>
            </thead>
            <tbody>
              ${rows.map(r => {
                const canRestore = r.category === "plugin:archived-skills";
                const checked = state.selectedDisabled.has(r.name) ? "checked" : "";
                return `
                  <tr>
                    <td>
                      <input type="checkbox" ${canRestore ? "" : "disabled"} ${checked}
                        onchange="toggleDisabled('${esc(r.name)}', this.checked)" />
                    </td>
                    <td><code>${esc(r.name)}</code></td>
                    <td>${esc(r.category)}</td>
                    <td>${r.count}</td>
                  </tr>
                `;
              }).join("")}
            </tbody>
          </table>`;
      } else {
        const rows = (d.orphan_skills || []).filter(matchFilter);
        if (!rows.length) {
          container.innerHTML = `<div class="empty">没有失效遗留技能记录</div>`;
          return;
        }
        container.innerHTML = `
          <table>
            <thead>
              <tr><th>技能名称</th><th>历史调用次数</th><th>最近使用</th><th>关联会话数</th></tr>
            </thead>
            <tbody>
              ${rows.map(r => `
                <tr>
                  <td><code>${esc(r.name)}</code></td>
                  <td>${r.count}</td>
                  <td>${esc(r.last_used)}</td>
                  <td>${r.conv_count}</td>
                </tr>
              `).join("")}
            </tbody>
          </table>`;
      }
    }

    function toggleZombie(name, checked) {
      if (checked) state.selectedZombies.add(name);
      else state.selectedZombies.delete(name);
      renderTabActions();
    }

    function toggleDisabled(name, checked) {
      if (checked) state.selectedDisabled.add(name);
      else state.selectedDisabled.delete(name);
      renderTabActions();
    }

    function selectStandaloneFiltered() {
      const rows = state.data.zombie_skills.filter(matchFilter).filter(r => r.category === "standalone");
      rows.forEach(r => state.selectedZombies.add(r.name));
      renderTabActions();
      renderTable();
    }

    async function callPreviewAndOpenModal(endpoint, payload, title, confirmLabel) {
      const resp = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...payload, execute: false })
      });
      const res = await resp.json();
      const count = res.planned_or_moved_count ?? res.restored_count ?? 0;
      if (!count) {
        showBanner("当前筛选条件下没有可迁移的散装技能。", "warn");
        return;
      }
      state.pendingAction = { endpoint, payload: { ...payload, execute: true } };
      document.getElementById("modal-title").textContent = `${title}（预览 ${count} 个）`;
      document.getElementById("modal-desc").textContent =
        "绝不物理删除，所有目录均在 ~/.gemini/config/ 之间安全移动；确认后立即生效。";
      document.getElementById("modal-list").innerHTML = res.items
        .map(it => `<div>• <code>${esc(it.name)}</code></div>`)
        .join("");
      const btn = document.getElementById("modal-confirm");
      btn.textContent = confirmLabel;
      document.getElementById("modal-mask").classList.add("open");
    }

    function previewArchiveSelected() {
      const skills = Array.from(state.selectedZombies);
      callPreviewAndOpenModal("/api/archive", { skills }, "归档所选散装技能", "确认归档");
    }

    function previewRestoreSelected() {
      const skills = Array.from(state.selectedDisabled);
      callPreviewAndOpenModal("/api/restore", { skills }, "还原已归档技能", "确认还原");
    }

    document.getElementById("btn-preview-agency").addEventListener("click", () => {
      callPreviewAndOpenModal(
        "/api/archive",
        { agency: true },
        "一键归档 Agency 系列零调用散装技能",
        "确认归档至 archived-skills"
      );
    });

    document.getElementById("modal-cancel").addEventListener("click", () => {
      document.getElementById("modal-mask").classList.remove("open");
      state.pendingAction = null;
    });

    document.getElementById("modal-confirm").addEventListener("click", async () => {
      if (!state.pendingAction) return;
      const { endpoint, payload } = state.pendingAction;
      document.getElementById("modal-mask").classList.remove("open");
      const resp = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      const res = await resp.json();
      const moved = res.planned_or_moved_count ?? res.restored_count ?? 0;
      showBanner(`操作已完成：共处理 ${moved} 个技能，跳过 ${res.skipped_count || 0} 个。`, "ok");
      state.pendingAction = null;
      await fetchStats();
    });

    document.querySelectorAll(".tab-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        state.tab = btn.dataset.tab;
        renderTabActions();
        renderTable();
      });
    });

    document.getElementById("search-input").addEventListener("input", e => {
      state.search = e.target.value;
      renderTable();
    });

    document.getElementById("category-filter").addEventListener("change", e => {
      state.category = e.target.value;
      renderTable();
    });

    document.getElementById("btn-refresh").addEventListener("click", () => {
      fetchStats().then(() => showBanner("数据已刷新。", "info"));
    });

    fetchStats().catch(err => showBanner(err.message, "warn"));
  </script>
</body>
</html>
"""


class SkillStatsHandler(BaseHTTPRequestHandler):
    """处理静态仪表盘页面与分析/归档 JSON API 的请求处理器。"""

    def __init__(self, *args, home=None, workspace=None, **kwargs):
        self.home = home
        self.workspace = workspace
        super().__init__(*args, **kwargs)

    def log_message(self, format, *args):
        """静默默认标准错误请求日志，保持命令行整洁。"""
        return

    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html_text):
        body = html_text.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send_html(INDEX_HTML)
            return

        if parsed.path == "/api/stats":
            qs = parse_qs(parsed.query)
            ws = qs.get("workspace", [self.workspace])[0]
            result = analyzer.analyze(home=self.home, workspace=ws)
            self._send_json(HTTPStatus.OK, result)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            payload = self._read_json_body()
        except ValueError:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "invalid_json"})
            return

        execute = bool(payload.get("execute", False))

        if parsed.path == "/api/archive":
            skills = payload.get("skills") or None
            prefixes = list(payload.get("prefix") or [])
            if payload.get("agency"):
                prefixes.extend(analyzer.AGENCY_PREFIXES)
            res = slimmer.archive_skills(
                home=self.home,
                skills_filter=skills,
                prefixes=prefixes or None,
                zombies_only=not bool(skills),
                execute=execute,
            )
            self._send_json(HTTPStatus.OK, res)
            return

        if parsed.path == "/api/restore":
            skills = payload.get("skills") or []
            if not isinstance(skills, list) or not skills:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "skills_required"})
                return
            res = slimmer.restore_skills(skills, home=self.home, execute=execute)
            self._send_json(HTTPStatus.OK, res)
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})


def create_server(host="127.0.0.1", port=8765, home=None, workspace=None):
    """创建绑定本地回环地址的 HTTP 服务器实例。"""
    handler_cls = partial(SkillStatsHandler, home=home, workspace=workspace)
    return ThreadingHTTPServer((host, port), handler_cls)


def build_parser():
    parser = argparse.ArgumentParser(
        description="启动 Gods AGY Skill Stats 本地 Web 可视化看板（零模型消耗）"
    )
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8765, help="监听端口（默认 8765）")
    parser.add_argument(
        "--workspace", type=str, default=None, help="可选工作区路径（一并扫描 .agents/skills/）"
    )
    parser.add_argument(
        "--no-open", action="store_true", help="启动后不自动打开系统默认浏览器"
    )
    parser.add_argument(
        "--home", type=str, default=None, help="可选用户主目录覆写（主要用于测试）"
    )
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    server = create_server(
        host=args.host, port=args.port, home=args.home, workspace=args.workspace
    )
    actual_port = server.server_address[1]
    url = f"http://{args.host}:{actual_port}/"
    print(f"Gods AGY Skill Stats Web 面板已启动：{url}")
    print("按 Ctrl+C 停止服务。")
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止 Web 面板服务。")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
