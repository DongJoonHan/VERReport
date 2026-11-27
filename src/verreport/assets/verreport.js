/* VERReport 페이지 동작: 계층 표(펼치기/검색/필터/정렬), 탭, 테마, 차트.
 * JS가 꺼져 있어도 모든 행이 보이도록, 접힘 상태는 스크립트가 적용한다. */
(function () {
  "use strict";

  // ------------------------------------------------------------ 테마
  var THEME_KEY = "verreport-theme";
  function storedTheme() { try { return localStorage.getItem(THEME_KEY) || ""; } catch (e) { return ""; } }
  function storeTheme(t) { try { if (t) localStorage.setItem(THEME_KEY, t); else localStorage.removeItem(THEME_KEY); } catch (e) { /* 무시 */ } }
  function applyTheme(t) {
    if (t) document.documentElement.dataset.theme = t; else delete document.documentElement.dataset.theme;
    var btn = document.getElementById("theme-toggle");
    if (btn) btn.textContent = "테마: " + ({ light: "밝게", dark: "어둡게" }[t] || "자동");
  }
  function initTheme() {
    applyTheme(storedTheme());
    var btn = document.getElementById("theme-toggle");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var next = { "": "light", light: "dark", dark: "" }[storedTheme()];
      storeTheme(next); applyTheme(next); renderCharts();
    });
    if (window.matchMedia) {
      var mq = window.matchMedia("(prefers-color-scheme: dark)");
      if (mq.addEventListener) mq.addEventListener("change", renderCharts);
    }
  }

  // ------------------------------------------------------------ 계층 표
  function Tree(table) {
    this.table = table;
    this.tbody = table.tBodies[0];
    this.rows = Array.prototype.slice.call(this.tbody.rows);
    this.byId = {};
    this.children = { "": [] };
    var self = this;
    this.rows.forEach(function (r) {
      var id = r.dataset.id, parent = r.dataset.parent || "";
      self.byId[id] = r;
      (self.children[parent] = self.children[parent] || []).push(r);
      self.children[id] = self.children[id] || [];
      r._text = (r.dataset.search || r.textContent).toLowerCase();
    });
    this.rows.forEach(function (r) {
      var p = r.dataset.parent ? self.byId[r.dataset.parent] : null;
      r._path = (p ? p._path + " " : "") + r._text;
    });
    this.expanded = {};
    var depth = parseInt(table.dataset.expand || "0", 10); // 처음에 펼칠 단계 수
    this.rows.forEach(function (r) { if (self.level(r) < depth) self.expanded[r.dataset.id] = true; });
    this.rows.forEach(function (r) {
      var btn = r.querySelector(".tog");
      if (btn) btn.addEventListener("click", function () { self.toggle(r.dataset.id); });
    });
    this.term = "";
    this.filters = {};
    this.apply();
  }
  Tree.prototype.level = function (r) { return parseInt(r.dataset.level || "0", 10); };
  Tree.prototype.toggle = function (id) { this.expanded[id] = !this.expanded[id]; this.apply(); };
  Tree.prototype.setAll = function (open) {
    var self = this;
    this.rows.forEach(function (r) { if (self.children[r.dataset.id].length) self.expanded[r.dataset.id] = open; });
    this.apply();
  };
  Tree.prototype.filtersPass = function (r) {
    for (var k in this.filters) {
      var want = this.filters[k];
      if (!want) continue;
      var have = (r.dataset[k] || "").split(" ");
      if (have.indexOf(want) < 0) return false;
    }
    return true;
  };
  Tree.prototype.active = function () {
    if (this.term) return true;
    for (var k in this.filters) if (this.filters[k]) return true;
    return false;
  };
  Tree.prototype.apply = function () {
    var self = this;
    var anyFilter = Object.keys(this.filters).some(function (k) { return self.filters[k]; });
    var shown = 0;
    if (this.active()) {
      // 검색어는 조상 경로까지 포함해 비교, 필터는 해당 속성을 가진 행에만 적용. 보이는 자손이 있으면 조상도 보인다.
      var visit = function (r) {
        var kidsVisible = false;
        self.children[r.dataset.id].forEach(function (c) { if (visit(c)) kidsVisible = true; });
        var hasAttr = Object.keys(self.filters).some(function (k) { return self.filters[k] && r.dataset[k] !== undefined; });
        var self_ = r._path.indexOf(self.term) >= 0 && (anyFilter ? hasAttr && self.filtersPass(r) : true);
        var vis = self_ || kidsVisible;
        r.hidden = !vis;
        self.setToggle(r, kidsVisible);
        if (vis) shown++;
        return vis;
      };
      this.children[""].forEach(visit);
    } else {
      var walk = function (r, visible) {
        r.hidden = !visible;
        if (visible) shown++;
        var open = !!self.expanded[r.dataset.id];
        self.setToggle(r, open);
        self.children[r.dataset.id].forEach(function (c) { walk(c, visible && open); });
      };
      this.children[""].forEach(function (r) { walk(r, true); });
    }
    var counter = document.querySelector('[data-count-for="' + this.table.id + '"]');
    if (counter) counter.textContent = this.active() ? shown + "행 표시" : "";
    var none = document.querySelector('[data-none-for="' + this.table.id + '"]');
    if (none) none.hidden = shown > 0;
  };
  Tree.prototype.setToggle = function (r, open) {
    var b = r.querySelector(".tog");
    if (b) b.setAttribute("aria-expanded", open ? "true" : "false");
  };
  Tree.prototype.sort = function (col, dir) {
    var self = this;
    function key(r) {
      var cell = r.cells[col];
      if (!cell) return null;
      var v = cell.dataset.v !== undefined ? cell.dataset.v : cell.textContent.trim();
      if (v === "") return null;
      var n = Number(v);
      return isNaN(n) ? v.toLowerCase() : n;
    }
    function cmp(a, b) {
      var x = key(a), y = key(b);
      if (x === null && y === null) return 0;
      if (x === null) return 1;      // 값 없는 행은 항상 뒤로
      if (y === null) return -1;
      if (typeof x !== typeof y) { x = String(x); y = String(y); }
      return (x < y ? -1 : x > y ? 1 : 0) * dir;
    }
    var out = [];
    function walk(list) {
      list.slice().sort(cmp).forEach(function (r) { out.push(r); walk(self.children[r.dataset.id]); });
    }
    walk(this.children[""]);
    out.forEach(function (r) { self.tbody.appendChild(r); });
  };

  function initTrees() {
    document.querySelectorAll("table.tree").forEach(function (table) {
      var tree = new Tree(table);
      table._tree = tree;
      table.querySelectorAll("th[data-sort]").forEach(function (th) {
        th.tabIndex = 0;
        var go = function () {
          var dir = th.getAttribute("aria-sort") === "descending" ? 1 : -1;
          if (!th.hasAttribute("aria-sort")) dir = th.dataset.sort === "asc" ? 1 : -1;
          table.querySelectorAll("th[aria-sort]").forEach(function (o) { o.removeAttribute("aria-sort"); });
          th.setAttribute("aria-sort", dir === 1 ? "ascending" : "descending");
          tree.sort(th.cellIndex, dir);
        };
        th.addEventListener("click", go);
        th.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
      });
    });
    document.querySelectorAll("[data-tree]").forEach(function (ctl) {
      var table = document.getElementById(ctl.dataset.tree);
      if (!table || !table._tree) return;
      var tree = table._tree;
      if (ctl.matches("input[type=search]")) {
        ctl.addEventListener("input", function () { tree.term = ctl.value.trim().toLowerCase(); tree.apply(); });
      } else if (ctl.matches("select")) {
        ctl.addEventListener("change", function () { tree.filters[ctl.dataset.key] = ctl.value; tree.apply(); });
      } else if (ctl.dataset.action === "expand") {
        ctl.addEventListener("click", function () { tree.setAll(true); });
      } else if (ctl.dataset.action === "collapse") {
        ctl.addEventListener("click", function () { tree.setAll(false); });
      }
    });
  }

  // ------------------------------------------------------------ 탭
  function initTabs() {
    document.querySelectorAll(".tabs").forEach(function (bar) {
      var buttons = bar.querySelectorAll("button[data-tab]");
      // updateHash: 사용자가 탭을 눌렀을 때만 주소에 #탭을 남긴다. 첫 표시 때 남기면
      // 브라우저가 로딩 완료 시점에 그 #대상(패널)으로 스크롤해 페이지가 중간에서 열린다.
      function select(btn, updateHash) {
        buttons.forEach(function (b) {
          var on = b === btn;
          b.setAttribute("aria-selected", on ? "true" : "false");
          var panel = document.getElementById(b.dataset.tab);
          if (panel) panel.hidden = !on;
        });
        if (updateHash) {
          try { history.replaceState(null, "", "#" + btn.dataset.tab); } catch (e) { /* 무시 */ }
        }
        renderCharts();
      }
      buttons.forEach(function (b) { b.addEventListener("click", function () { select(b, true); }); });
      var initial = Array.prototype.find.call(buttons, function (b) { return "#" + b.dataset.tab === location.hash; });
      select(initial || buttons[0], false);
    });
  }

  // ------------------------------------------------------------ 차트
  var charts = [];
  function token(name) { return getComputedStyle(document.documentElement).getPropertyValue(name).trim(); }
  function resolve(c) { return Array.isArray(c) ? c.map(token) : token(c); }

  function buildConfig(spec) {
    var text = token("--text-secondary"), grid = token("--grid"), surface = token("--surface-1");
    var unit = spec.unit || "";
    var horizontal = spec.kind === "stacked-h" || spec.kind === "bar-h";
    var stacked = spec.kind === "stacked-h";
    var datasets = spec.datasets.map(function (d) {
      return {
        label: d.label,
        data: d.data,
        backgroundColor: resolve(d.color),
        borderColor: surface,
        borderWidth: stacked ? { left: 0, right: 2, top: 0, bottom: 0 } : 0,
        borderRadius: 4,
        borderSkipped: stacked ? false : "start",
        maxBarThickness: horizontal ? 22 : 28,
        categoryPercentage: 0.72,
        barPercentage: 0.9
      };
    });
    var valueAxis = {
      beginAtZero: true,
      max: spec.max,
      stacked: stacked,
      grid: { color: grid, drawTicks: false },
      border: { display: false },
      ticks: { color: text, padding: 6, precision: 0, callback: function (v) { return v + (unit === "%" ? "%" : ""); } }
    };
    var catAxis = {
      stacked: stacked,
      grid: { display: false },
      border: { color: token("--axis") },
      ticks: { color: text, autoSkip: false },
      title: spec.xTitle ? { display: true, text: spec.xTitle, color: text } : undefined
    };
    return {
      type: "bar",
      data: { labels: spec.labels, datasets: datasets },
      options: {
        indexAxis: horizontal ? "y" : "x",
        responsive: true,
        maintainAspectRatio: false,
        animation: false,
        interaction: { mode: "nearest", axis: horizontal ? "y" : "x", intersect: false },
        scales: horizontal ? { x: valueAxis, y: catAxis } : { x: catAxis, y: valueAxis },
        plugins: {
          legend: {
            display: spec.datasets.length > 1,
            position: "top", align: "start",
            labels: { color: text, boxWidth: 10, boxHeight: 10, useBorderRadius: true, borderRadius: 2 }
          },
          tooltip: {
            callbacks: {
              label: function (ctx) {
                var v = ctx.parsed[horizontal ? "x" : "y"];
                if (v === null || v === undefined) return ctx.dataset.label + ": 해당 없음";
                return ctx.dataset.label + ": " + (unit === "%" ? v.toFixed(1) + "%" : v + unit);
              }
            }
          }
        }
      }
    };
  }

  function renderCharts() {
    if (typeof Chart === "undefined") return;
    charts.forEach(function (c) { c.destroy(); });
    charts = [];
    Chart.defaults.font.family = token("--font") || "system-ui";
    document.querySelectorAll("canvas[data-chart]").forEach(function (canvas) {
      if (canvas.offsetParent === null) return; // 숨은 탭은 보일 때 그린다
      var src = document.getElementById(canvas.dataset.chart);
      if (!src) return;
      charts.push(new Chart(canvas, buildConfig(JSON.parse(src.textContent))));
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initTheme();
    initTrees();
    initTabs();
    renderCharts();
  });
})();
