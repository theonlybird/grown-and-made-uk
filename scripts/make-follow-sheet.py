#!/usr/bin/env python3
"""
Grown and Made UK — Instagram Follow Sheet Generator

Builds a self-contained local HTML checklist (.outreach/instagram-follow-sheet.html)
so you can follow listed businesses on Instagram without searching one by one.

Features:
  - Uses git history to tag when each business was first added to data/businesses.json
  - Optionally pre-filters out accounts you already follow using Instagram's official
    following.json (or the full Instagram export .zip)
  - Also includes an in-page "Load following.json" button so you can filter live
    without re-running this script
  - Desktop "Open next 10 tabs" batch launcher + mobile-friendly one-tap links
  - Progress saved automatically in browser localStorage

Usage:
  python3 scripts/make-follow-sheet.py
  python3 scripts/make-follow-sheet.py --since 2026-10-01
  python3 scripts/make-follow-sheet.py --following .outreach/following.json
  python3 scripts/make-follow-sheet.py --following ~/Downloads/instagram-export.zip
"""

import argparse
import json
import os
import re
import subprocess
import sys
import zipfile
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_FILE = os.path.join(ROOT, "data", "businesses.json")
OUT_DIR = os.path.join(ROOT, ".outreach")
DEFAULT_OUT = os.path.join(OUT_DIR, "instagram-follow-sheet.html")

IG_HANDLE_RE = re.compile(
    r"(?:https?://)?(?:www\.|m\.)?(?:instagram\.com|instagr\.am)/(?:_u/)?([A-Za-z0-9._]{1,30})(?:[/?#]|$)",
    re.I,
)


def extract_handle(val: str) -> str:
    if not val or not isinstance(val, str):
        return ""
    s = val.strip()
    m = IG_HANDLE_RE.search(s)
    if m:
        return m.group(1).strip(".").lower()
    if s.startswith("@"):
        s = s[1:]
    if re.fullmatch(r"[A-Za-z0-9._]{1,30}", s):
        return s.lower()
    return ""


def load_following_handles(path: str) -> set[str]:
    """Parse Meta/Instagram following.json, an Instagram export .zip, or a plain handle list."""
    raw_text = None
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path, "r") as zf:
            candidates = [
                n for n in zf.namelist()
                if n.lower().endswith("following.json") and "__macosx" not in n.lower()
            ]
            if not candidates:
                raise ValueError(f"No following.json found inside {path}")
            raw_text = zf.read(candidates[0]).decode("utf-8", errors="replace")
    else:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            raw_text = f.read()

    handles: set[str] = set()
    stripped = raw_text.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        data = json.loads(stripped)
        entries = []
        if isinstance(data, dict):
            for key in ("relationships_following", "following"):
                if isinstance(data.get(key), list):
                    entries.extend(data[key])
            if not entries:
                for v in data.values():
                    if isinstance(v, list):
                        entries.extend(v)
        elif isinstance(data, list):
            entries = data

        for item in entries:
            if isinstance(item, str):
                h = extract_handle(item)
                if h:
                    handles.add(h)
                continue
            if not isinstance(item, dict):
                continue
            # Newer Meta exports put username in "title" and href as /_u/<username>
            for field in ("title", "username", "value", "href"):
                if isinstance(item.get(field), str):
                    h = extract_handle(item[field])
                    if h:
                        handles.add(h)
            for sld in item.get("string_list_data") or []:
                if isinstance(sld, dict):
                    for field in ("value", "href"):
                        if isinstance(sld.get(field), str):
                            h = extract_handle(sld[field])
                            if h:
                                handles.add(h)
    else:
        for line in raw_text.splitlines():
            h = extract_handle(line.strip().split(",")[0])
            if h:
                handles.add(h)

    return handles


def get_first_added_dates(current_ids: set[str]) -> dict[str, str]:
    """Walk git commits touching data/businesses.json (oldest to newest) to find each business's add date."""
    try:
        out = subprocess.check_output(
            ["git", "log", "--reverse", "--format=%H %ad", "--date=short", "--", "data/businesses.json"],
            cwd=ROOT,
            text=True,
        ).strip()
    except Exception:
        return {}

    seen: dict[str, str] = {}
    lines = [ln for ln in out.splitlines() if ln.strip()]
    # To keep runtime snappy even with many commits, sample commits efficiently:
    # We check every commit since 2026-09-01, plus the last commit before 2026-09-01 as baseline.
    recent_commits = []
    baseline_commit = None
    for line in lines:
        sha, date_str = line.split(" ", 1)
        if date_str < "2026-09-01":
            baseline_commit = (sha, date_str)
        else:
            recent_commits.append((sha, date_str))

    check_list = ([baseline_commit] if baseline_commit else []) + recent_commits
    for idx, (sha, date_str) in enumerate(check_list):
        try:
            blob = subprocess.check_output(
                ["git", "show", f"{sha}:data/businesses.json"],
                cwd=ROOT,
                text=True,
            )
            items = json.loads(blob)
        except Exception:
            continue
        label = f"before 2026-09-01" if (idx == 0 and baseline_commit and sha == baseline_commit[0]) else date_str
        for b in items:
            bid = b.get("id")
            if bid in current_ids and bid not in seen:
                seen[bid] = label

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    for bid in current_ids:
        if bid not in seen:
            seen[bid] = today
    return seen


HTML_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Instagram Follow Sheet — Grown and Made UK</title>
<style>
:root{--bg:#f7f5f0;--card:#fff;--ink:#1f2a24;--muted:#6b726c;--line:#e3dfd6;--accent:#2f5d46;--accent-ink:#fff;--gold:#b58a1b;--gold-bg:#fbf3dc;--silver:#5f6b73;--silver-bg:#eef1f3;--done:#e8f1ea;--warn:#9a5b13;--warn-bg:#fef6e7}
@media (prefers-color-scheme:dark){:root{--bg:#151816;--card:#1e2320;--ink:#e7ebe8;--muted:#9aa39c;--line:#2e3531;--accent:#7fbf9b;--accent-ink:#10150f;--gold:#e0b84a;--gold-bg:#2f2915;--silver:#b5c0c7;--silver-bg:#262c30;--done:#1d2b22;--warn:#f0b86e;--warn-bg:#2d2415}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
main{max-width:980px;margin:0 auto;padding:24px 16px 72px}
h1{font-size:22px;margin:0 0 4px}
.sub{color:var(--muted);margin:0 0 16px;font-size:14px}
.panel{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin-bottom:14px}
.panel h2{font-size:15px;margin:0 0 6px}
.panel p{margin:6px 0 0;font-size:14px;color:var(--muted)}
.tip{background:var(--warn-bg);border:1px solid var(--line);color:var(--warn);border-radius:8px;padding:10px 12px;font-size:13px;margin-top:10px}
.controls{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:12px}
.pills{display:flex;flex-wrap:wrap;gap:6px}
button,a.btn,select,input[type="search"]{font:inherit;font-size:14px;border-radius:7px;padding:6px 12px;border:1px solid var(--line);background:var(--card);color:var(--ink);text-decoration:none}
button,a.btn{cursor:pointer}
button.pill.active{background:var(--accent);color:var(--accent-ink);border-color:var(--accent);font-weight:500}
button.primary,a.btn.primary{background:var(--accent);color:var(--accent-ink);border-color:var(--accent);font-weight:500}
button.subtle{color:var(--muted)}
input[type="search"]{min-width:190px;flex:1 1 190px}
.batch-bar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between}
.batch-left{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.bar{display:flex;gap:12px;align-items:center;margin:12px 0;color:var(--muted);font-size:14px}
.progress{flex:1;height:7px;background:var(--line);border-radius:4px;overflow:hidden}
.progress i{display:block;height:100%;width:0;background:var(--accent);transition:width .2s}
.import-row{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-top:10px}
.status-msg{font-size:13px;color:var(--accent);font-weight:500}
.row{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:11px 14px;margin-bottom:8px;display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center}
.row.done{background:var(--done);opacity:.65}
.row.opened:not(.done){border-color:var(--accent)}
.n{color:var(--muted);font-variant-numeric:tabular-nums;width:28px;font-size:13px}
.info{flex:1 1 260px;min-width:200px}
.top{display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center}
.name{font-weight:600}
.handle{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:13px;color:var(--accent)}
.chip{font-size:11px;font-weight:600;padding:1px 7px;border-radius:99px;text-transform:uppercase;letter-spacing:.04em}
.gold{color:var(--gold);background:var(--gold-bg)}.silver{color:var(--silver);background:var(--silver-bg)}
.meta{color:var(--muted);font-size:13px;margin-top:2px}
.actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-left:auto}
label.tick{display:flex;gap:6px;align-items:center;font-size:14px;cursor:pointer;user-select:none}
details.missing-box{margin-top:24px}
details.missing-box summary{cursor:pointer;font-weight:600;color:var(--muted);padding:10px 0}
.empty{text-align:center;color:var(--muted);padding:32px 12px;background:var(--card);border:1px solid var(--line);border-radius:10px}
@media (max-width:640px){.n{display:none}.actions{margin-left:0;width:100%;justify-content:space-between}}
</style>
</head>
<body>
<main>
  <h1>Instagram Follow Sheet — Grown and Made UK</h1>
  <p class="sub" id="subtitle">Generated __GENERATED__ · __WITH_IG__ businesses with Instagram · __WITHOUT_IG__ still missing a handle</p>

  <div class="panel">
    <h2>Fastest way to use this sheet</h2>
    <p><b>On Mac:</b> Click <b>Open next 10 tabs</b> below (allow pop-ups once for this file if your browser asks), then press <b>Follow → Cmd+W</b> down the tabs. <b>On iPhone:</b> AirDrop this HTML file to your phone and tap each <b>Open @handle</b> button — it opens straight in the Instagram app.</p>
    <div class="import-row">
      <label class="btn" for="igFile">Load Instagram following.json</label>
      <input id="igFile" type="file" accept=".json,.txt,.csv" hidden>
      <button type="button" id="clearImport" class="subtle" hidden>Clear imported list</button>
      <span class="status-msg" id="importStatus">__IMPORT_STATUS__</span>
    </div>
    <div class="tip">
      <b>Pacing tip:</b> Follow roughly <b>20–30 accounts per session</b> (a few sessions a day) so Instagram doesn't trigger a temporary action block. Your ticks are saved automatically in this browser.
    </div>
  </div>

  <div class="panel">
    <div class="controls">
      <div class="pills" id="rangePills">
        <button type="button" class="pill" data-range="2026-11-01">Added since 1 Nov</button>
        <button type="button" class="pill" data-range="2026-10-01">Added since 1 Oct</button>
        <button type="button" class="pill" data-range="2026-09-01">Added since 1 Sep</button>
        <button type="button" class="pill" data-range="all">All businesses</button>
      </div>
      <select id="catFilter"><option value="">All categories</option></select>
      <input type="search" id="searchBox" placeholder="Filter by name, handle, town…">
    </div>

    <div class="batch-bar">
      <div class="batch-left">
        <button type="button" class="primary" id="openBatchBtn">Open next 10 tabs</button>
        <select id="batchSize" aria-label="Batch size">
          <option value="5">5 tabs</option>
          <option value="10" selected>10 tabs</option>
          <option value="15">15 tabs</option>
          <option value="20">20 tabs</option>
        </select>
        <label class="tick"><input type="checkbox" id="autoTick"> Auto-tick when opened</label>
        <label class="tick"><input type="checkbox" id="hideDone" checked> Hide followed</label>
      </div>
      <button type="button" class="subtle" id="resetTicks">Reset manual ticks</button>
    </div>

    <div class="bar">
      <span id="countText">0 of 0 followed</span>
      <div class="progress"><i id="progBar"></i></div>
    </div>
  </div>

  <div id="list"></div>

  <details class="missing-box" id="missingBox">
    <summary id="missingSummary">Businesses in this date range without an Instagram URL yet</summary>
    <div id="missingList"></div>
  </details>
</main>

<script>
const ITEMS = __ITEMS_JSON__;
const MISSING = __MISSING_JSON__;
const PRELOADED_FOLLOWING = __FOLLOWING_JSON__;
const DEFAULT_RANGE = __DEFAULT_RANGE_JSON__;

const STORAGE_MANUAL = 'gmuk_ig_manual_followed_v1';
const STORAGE_IMPORTED = 'gmuk_ig_imported_following_v1';

function loadSet(key) {
  try { return new Set(JSON.parse(localStorage.getItem(key) || '[]')); }
  catch (_) { return new Set(); }
}
function saveSet(key, set) {
  try { localStorage.setItem(key, JSON.stringify([...set])); } catch (_) {}
}

let manualFollowed = loadSet(STORAGE_MANUAL);
let importedFollowing = new Set([...PRELOADED_FOLLOWING, ...loadSet(STORAGE_IMPORTED)]);
let openedThisSession = new Set();
let activeRange = DEFAULT_RANGE;

const els = {
  list: document.getElementById('list'),
  missingList: document.getElementById('missingList'),
  missingSummary: document.getElementById('missingSummary'),
  catFilter: document.getElementById('catFilter'),
  searchBox: document.getElementById('searchBox'),
  hideDone: document.getElementById('hideDone'),
  autoTick: document.getElementById('autoTick'),
  batchSize: document.getElementById('batchSize'),
  openBatchBtn: document.getElementById('openBatchBtn'),
  countText: document.getElementById('countText'),
  progBar: document.getElementById('progBar'),
  igFile: document.getElementById('igFile'),
  clearImport: document.getElementById('clearImport'),
  importStatus: document.getElementById('importStatus'),
  resetTicks: document.getElementById('resetTicks'),
};

function esc(s) {
  return String(s || '').replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
}

function extractHandle(val) {
  if (!val || typeof val !== 'string') return '';
  const m = val.trim().match(/(?:https?:\/\/)?(?:www\.|m\.)?(?:instagram\.com|instagr\.am)\/(?:_u\/)?([A-Za-z0-9._]{1,30})(?:[/?#]|$)/i);
  if (m) return m[1].replace(/^\.+|\.+$/g, '').toLowerCase();
  const s = val.trim().replace(/^@/, '');
  return /^[A-Za-z0-9._]{1,30}$/.test(s) ? s.toLowerCase() : '';
}

function parseFollowingFile(text) {
  const handles = new Set();
  const trimmed = text.trim();
  if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
    const data = JSON.parse(trimmed);
    let entries = [];
    if (Array.isArray(data)) entries = data;
    else if (data && typeof data === 'object') {
      if (Array.isArray(data.relationships_following)) entries = data.relationships_following;
      else if (Array.isArray(data.following)) entries = data.following;
      else Object.values(data).forEach(v => { if (Array.isArray(v)) entries.push(...v); });
    }
    for (const item of entries) {
      if (typeof item === 'string') { const h = extractHandle(item); if (h) handles.add(h); continue; }
      if (!item || typeof item !== 'object') continue;
      for (const f of ['title', 'username', 'value', 'href']) {
        if (typeof item[f] === 'string') { const h = extractHandle(item[f]); if (h) handles.add(h); }
      }
      if (Array.isArray(item.string_list_data)) {
        for (const sld of item.string_list_data) {
          if (sld && typeof sld === 'object') {
            for (const f of ['value', 'href']) {
              if (typeof sld[f] === 'string') { const h = extractHandle(sld[f]); if (h) handles.add(h); }
            }
          }
        }
      }
    }
  } else {
    for (const line of trimmed.split(/\r?\n/)) {
      const h = extractHandle(line.split(',')[0]);
      if (h) handles.add(h);
    }
  }
  return handles;
}

function isFollowed(it) {
  return manualFollowed.has(it.handle) || importedFollowing.has(it.handle);
}

function inRange(it) {
  if (activeRange === 'all') return true;
  if (!it.added || it.added.startsWith('before')) return false;
  return it.added >= activeRange;
}

function matchesFilters(it) {
  if (!inRange(it)) return false;
  const cat = els.catFilter.value;
  if (cat && it.category !== cat) return false;
  const q = els.searchBox.value.trim().toLowerCase();
  if (q) {
    const hay = `${it.name} ${it.handle} ${it.town} ${it.category} ${it.subcategory}`.toLowerCase();
    if (!hay.includes(q)) return false;
  }
  return true;
}

// Populate categories
const cats = [...new Set(ITEMS.map(i => i.category).filter(Boolean))].sort();
cats.forEach(c => {
  const opt = document.createElement('option');
  opt.value = c;
  opt.textContent = c.replace(/-/g, ' ');
  els.catFilter.appendChild(opt);
});

function updateImportStatus() {
  if (importedFollowing.size > 0) {
    const matched = ITEMS.filter(i => importedFollowing.has(i.handle)).length;
    els.importStatus.textContent = `Loaded ${importedFollowing.size.toLocaleString()} followed accounts (${matched} matched & hidden in your directory)`;
    els.clearImport.hidden = false;
  } else {
    els.importStatus.textContent = 'Optional: export following.json from Meta Accounts Center to auto-hide accounts you already follow.';
    els.clearImport.hidden = true;
  }
}

function render() {
  document.querySelectorAll('#rangePills .pill').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.range === activeRange);
  });

  const inScope = ITEMS.filter(matchesFilters);
  const doneCount = inScope.filter(isFollowed).length;
  const remaining = inScope.filter(it => !isFollowed(it));

  els.countText.textContent = `${doneCount} of ${inScope.length} followed (${remaining.length} left)`;
  els.progBar.style.width = inScope.length ? `${(100 * doneCount / inScope.length).toFixed(1)}%` : '0%';

  const n = Math.min(parseInt(els.batchSize.value, 10) || 10, remaining.length);
  els.openBatchBtn.textContent = remaining.length ? `Open next ${n} tabs` : 'All done in this view!';
  els.openBatchBtn.disabled = remaining.length === 0;

  const visible = els.hideDone.checked ? remaining : inScope;
  els.list.innerHTML = '';

  if (visible.length === 0) {
    els.list.innerHTML = `<div class="empty">${inScope.length ? 'Everything in this view is marked followed!' : 'No businesses match these filters.'}</div>`;
  } else {
    visible.forEach((it, idx) => {
      const done = isFollowed(it);
      const fromImport = importedFollowing.has(it.handle);
      const row = document.createElement('div');
      row.className = 'row' + (done ? ' done' : '') + (openedThisSession.has(it.handle) ? ' opened' : '');
      row.innerHTML = `
        <span class="n">${idx + 1}</span>
        <div class="info">
          <div class="top">
            <span class="name">${esc(it.name)}</span>
            <span class="chip ${esc(it.tier)}">${esc(it.tier)}</span>
            <span class="handle">@${esc(it.handle)}</span>
          </div>
          <div class="meta">${esc(it.category)} · ${esc(it.town)} · added ${esc(it.added)}${fromImport ? ' · <b>already in following.json</b>' : ''}</div>
        </div>
        <div class="actions">
          <a class="btn primary" target="_blank" rel="noopener" href="${esc(it.instagram)}" data-open>Open @${esc(it.handle)}</a>
          <label class="tick"><input type="checkbox" ${done ? 'checked' : ''} ${fromImport ? 'disabled' : ''}> Followed</label>
        </div>
      `;
      row.querySelector('[data-open]').addEventListener('click', () => {
        openedThisSession.add(it.handle);
        row.classList.add('opened');
        if (els.autoTick.checked && !isFollowed(it)) {
          manualFollowed.add(it.handle);
          saveSet(STORAGE_MANUAL, manualFollowed);
          render();
        }
      });
      const cb = row.querySelector('input[type="checkbox"]');
      cb.addEventListener('change', e => {
        if (e.target.checked) manualFollowed.add(it.handle);
        else manualFollowed.delete(it.handle);
        saveSet(STORAGE_MANUAL, manualFollowed);
        render();
      });
      els.list.appendChild(row);
    });
  }

  // Render missing-Instagram businesses in current range
  const missingInScope = MISSING.filter(matchesFilters);
  els.missingSummary.textContent = `${missingInScope.length} businesses in this view don't have an Instagram URL saved yet`;
  els.missingList.innerHTML = '';
  missingInScope.forEach((it, idx) => {
    const q = encodeURIComponent(`site:instagram.com "${it.name}"`);
    const row = document.createElement('div');
    row.className = 'row';
    row.innerHTML = `
      <span class="n">${idx + 1}</span>
      <div class="info">
        <div class="top">
          <span class="name">${esc(it.name)}</span>
          <span class="chip ${esc(it.tier)}">${esc(it.tier)}</span>
        </div>
        <div class="meta">${esc(it.category)} · ${esc(it.town)} · added ${esc(it.added)}</div>
      </div>
      <div class="actions">
        ${it.website ? `<a class="btn" target="_blank" rel="noopener" href="${esc(it.website)}">Website</a>` : ''}
        <a class="btn" target="_blank" rel="noopener" href="https://www.google.com/search?q=${q}">Find on IG</a>
      </div>
    `;
    els.missingList.appendChild(row);
  });
}

document.querySelectorAll('#rangePills .pill').forEach(btn => {
  btn.addEventListener('click', () => { activeRange = btn.dataset.range; render(); });
});
els.catFilter.addEventListener('change', render);
els.searchBox.addEventListener('input', render);
els.hideDone.addEventListener('change', render);
els.batchSize.addEventListener('change', render);

els.openBatchBtn.addEventListener('click', () => {
  const n = parseInt(els.batchSize.value, 10) || 10;
  const remaining = ITEMS.filter(matchesFilters).filter(it => !isFollowed(it)).slice(0, n);
  let blocked = 0;
  remaining.forEach(it => {
    const w = window.open(it.instagram, '_blank', 'noopener');
    if (!w) blocked++;
    openedThisSession.add(it.handle);
    if (els.autoTick.checked) manualFollowed.add(it.handle);
  });
  if (els.autoTick.checked) saveSet(STORAGE_MANUAL, manualFollowed);
  if (blocked > 0) {
    alert(`Your browser blocked ${blocked} pop-up tab(s). Allow pop-ups for this local page (check the address bar icon) and try again.`);
  }
  render();
});

els.igFile.addEventListener('change', async e => {
  const file = e.target.files[0];
  if (!file) return;
  try {
    const text = await file.text();
    const parsed = parseFollowingFile(text);
    if (parsed.size === 0) {
      alert('No Instagram handles found in that file. Make sure you selected following.json from your Instagram export.');
      return;
    }
    importedFollowing = new Set([...PRELOADED_FOLLOWING, ...parsed]);
    saveSet(STORAGE_IMPORTED, parsed);
    updateImportStatus();
    render();
  } catch (err) {
    alert('Could not parse file: ' + err.message);
  } finally {
    els.igFile.value = '';
  }
});

els.clearImport.addEventListener('click', () => {
  localStorage.removeItem(STORAGE_IMPORTED);
  importedFollowing = new Set(PRELOADED_FOLLOWING);
  updateImportStatus();
  render();
});

els.resetTicks.addEventListener('click', () => {
  if (!confirm('Clear all manual "Followed" ticks saved in this browser?')) return;
  manualFollowed.clear();
  openedThisSession.clear();
  saveSet(STORAGE_MANUAL, manualFollowed);
  render();
});

updateImportStatus();
render();
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description="Generate local Instagram Follow Sheet HTML.")
    ap.add_argument("--since", default="2026-10-01", help="Default date tab (2026-11-01, 2026-10-01, 2026-09-01, or all)")
    ap.add_argument("--following", help="Path to Instagram following.json, export .zip, or plain text handle list")
    ap.add_argument("--out", default=DEFAULT_OUT, help="Output HTML path")
    args = ap.parse_args()

    with open(DATA_FILE, "r", encoding="utf-8") as f:
        businesses = json.load(f)

    # Auto-detect .outreach/following.json if --following wasn't explicitly passed
    following_path = args.following
    if not following_path:
        auto_path = os.path.join(OUT_DIR, "following.json")
        if os.path.exists(auto_path):
            following_path = auto_path

    following_handles: set[str] = set()
    if following_path:
        following_handles = load_following_handles(following_path)
        print(f"Loaded {len(following_handles)} followed handles from {following_path}")

    current_ids = {b["id"] for b in businesses}
    added_dates = get_first_added_dates(current_ids)

    with_ig = []
    without_ig = []
    for b in businesses:
        handle = extract_handle(b.get("instagram") or "")
        added = added_dates.get(b["id"], "before 2026-09-01")
        rec = {
            "id": b["id"],
            "name": b.get("name", ""),
            "tier": b.get("tier", "silver"),
            "category": b.get("category", ""),
            "subcategory": b.get("subcategory", ""),
            "town": b.get("town", ""),
            "website": b.get("website", ""),
            "instagram": f"https://www.instagram.com/{handle}/" if handle else "",
            "handle": handle,
            "added": added,
        }
        if handle:
            with_ig.append(rec)
        else:
            without_ig.append(rec)

    # Sort newest additions first, then alphabetical
    def sort_key(r):
        d = r["added"]
        is_old = d.startswith("before")
        return (1 if is_old else 0, "" if is_old else -int(d.replace("-", "")), r["name"].lower())

    with_ig.sort(key=sort_key)
    without_ig.sort(key=sort_key)

    default_range = args.since if args.since in ("2026-11-01", "2026-10-01", "2026-09-01", "all") else "all"
    generated = datetime.now().strftime("%d %b %Y %H:%M")

    html = (
        HTML_TEMPLATE
        .replace("__GENERATED__", generated)
        .replace("__WITH_IG__", str(len(with_ig)))
        .replace("__WITHOUT_IG__", str(len(without_ig)))
        .replace("__IMPORT_STATUS__", "")
        .replace("__ITEMS_JSON__", json.dumps(with_ig, ensure_ascii=False))
        .replace("__MISSING_JSON__", json.dumps(without_ig, ensure_ascii=False))
        .replace("__FOLLOWING_JSON__", json.dumps(sorted(following_handles), ensure_ascii=False))
        .replace("__DEFAULT_RANGE_JSON__", json.dumps(default_range))
    )

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(html)

    unfollowed_recent = [
        r for r in with_ig
        if not r["added"].startswith("before") and r["added"] >= "2026-10-01" and r["handle"] not in following_handles
    ]
    print(f"Wrote {os.path.relpath(args.out, ROOT)}")
    print(f"  Total with Instagram:     {len(with_ig)}")
    print(f"  Total missing Instagram:  {len(without_ig)}")
    print(f"  Since 1 Oct (with IG):    {len(unfollowed_recent)} unfollowed")


if __name__ == "__main__":
    main()
