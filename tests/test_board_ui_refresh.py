"""Run the dependency-free board UI logic with a controlled fetch implementation."""

import shutil
import subprocess
import unittest
from pathlib import Path


NODE = shutil.which("node")
BOARD_JS = Path(__file__).resolve().parents[1] / "scripts" / "board_ui" / "app.js"


@unittest.skipUnless(NODE, "Node is needed for the board UI regression test")
class BoardUiRefreshTest(unittest.TestCase):
    def test_refresh_single_flight_fresh_after_writes_and_drawer_races(self):
        harness = r'''
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const requests = [];
let hidden = true, redraws = 0, headers = 0, now = 200000;
const toasts = [];
const drawerContent = {innerHTML: ""};
const closeButton = {addEventListener() {}};
const overlay = {classList: {contains: () => hidden, add: () => hidden = true, remove: () => hidden = false}};
const context = {
  window: {__AGENTTEAM_CONFIG__: {mode: "serve"}},
  document: {getElementById: (id) => id === "drawerContent" ? drawerContent : id === "closeDrawerBtn" ? closeButton : overlay},
  Date: {now: () => now},
  fetch(url) { return new Promise(resolve => requests.push({url, resolve})); },
  test: { renderAll: () => redraws++, renderHeader: () => headers++, renderDrawer() { drawerContent.innerHTML = "loaded full detail"; }, showToast: text => toasts.push(text) },
};
const source = fs.readFileSync(process.argv[1], "utf8");
const boot = "  initTheme();\n  bindEvents();\n  refreshBoard(true);";
assert.ok(source.includes(boot));
vm.runInNewContext(source.replace(boot, "  Object.assign(test, {state, refreshBoard, loadDrawerDetail, closeDrawer, statusFreshness, executionBadge, renderCard}); ({renderAll, renderHeader, renderDrawer, showToast} = test);"), context);
const {state, refreshBoard, loadDrawerDetail, closeDrawer} = context.test;
function take(url, data, ok = true) {
  const request = requests.shift();
  assert.equal(request?.url, url);
  request.resolve({ok, status: ok ? 200 : 500, json: async () => data});
}
function snap(n, t = "t1") { return {generated_at: t, items: [{status: n}]}; }
const tick = () => new Promise(resolve => setImmediate(resolve));
let finished = false;
process.on("beforeExit", () => assert.ok(finished, "refresh regression did not finish"));
(async () => {
  const {executionBadge, renderCard} = context.test;
  const wi = {id: "REQ-1", type: "req", state: "verifying", title: "Example"};
  assert.doesNotMatch(renderCard(wi), /执行：/);
  assert.equal(executionBadge({...wi, execution: {state: "constructor"}}), "");
  assert.match(executionBadge({...wi, execution: {state: "running"}}), /执行：测试运行中/);
  assert.match(executionBadge({...wi, execution: {state: "failed"}}), /执行：测试失败/);
  const tested = {...wi, execution: {state: "passed", run_id: '<img src=x onerror="bad">'}};
  const card = renderCard(tested);
  assert.match(card, /状态:.*verifying/);
  assert.match(card, /执行：测试通过/);
  assert.match(card, /&lt;img src=x onerror=&quot;bad&quot;&gt;/);
  assert.doesNotMatch(card, /<img/);
  assert.doesNotMatch(executionBadge({...tested, masked: true}), /onerror/);

  const auto = refreshBoard(true);
  const manual = refreshBoard(false);
  assert.equal(requests.length, 1);
  take("/api/board", snap(1));
  await Promise.all([auto, manual]);
  assert.equal(redraws, 1);
  assert.equal(toasts.length, 1);

  const next = refreshBoard(true);
  take("/api/board", snap(1, "t2"));
  await next;
  assert.equal(redraws, 1);
  assert.equal(headers, 1);
  assert.equal(state.snapshot.generated_at, "t2");

  const normal = {source_checked_at: "now1", last_successful_source_check_at: "t2", stale: false, reason: "", checkout_state_version: "s1", receiver_state_version: "r1", receiver_develop_version: "d1"};
  const indexed = (index, ts = "t2") => ({...snap(1, ts), meta: {status_index: index}});
  async function read(payload) {
    const promise = refreshBoard(true);
    take("/api/board", payload);
    await promise;
  }
  await read(indexed(normal));
  assert.equal(redraws, 2);
  const timestampsOnly = {...normal, source_checked_at: "now2", last_successful_source_check_at: "t3"};
  await read(indexed(timestampsOnly, "t3"));
  assert.equal(redraws, 2);
  assert.equal(headers, 2);
  assert.match(context.test.statusFreshness(state.snapshot.meta), /上次核实: t3/);
  const stale = {...timestampsOnly, stale: true, reason: "offline", source_checked_at: "now3"};
  await read(indexed(stale, "t3"));
  assert.equal(redraws, 3);
  assert.match(context.test.statusFreshness(state.snapshot.meta), /⚠.*上次核实: t3/);
  assert.match(context.test.statusFreshness({status_index: {stale: true}}), /尚未核实/);
  await read(indexed({...stale, reason: "other"}, "t3"));
  assert.equal(redraws, 4);
  await read(indexed({...stale, reason: "other", receiver_state_version: "r2"}, "t3"));
  assert.equal(redraws, 5);

  const beforeWrite = refreshBoard(true);
  const afterWrite = refreshBoard(true, true);
  take("/api/board", snap(1));
  await beforeWrite;
  await tick();
  take("/api/board", snap(2));
  await afterWrite;
  assert.equal(state.snapshot.items[0].status, 2);
  assert.equal(redraws, 7);

  state.snapshot.pipeline = {items: [{id: "REQ-1", title: "<first>", state: "verifying", holder: "QA"}]};
  const opening = loadDrawerDetail("REQ-1");
  assert.equal(hidden, false);
  assert.match(drawerContent.innerHTML, /&lt;first&gt;/);
  assert.match(drawerContent.innerHTML, /正在加载完整详情/);
  assert.doesNotMatch(drawerContent.innerHTML, /状态迁移/);
  assert.equal(state.drawerDetail, null);
  const autoWhileOpening = refreshBoard(true);
  // The automatic board refresh does not replace the pending open request.
  const first = requests.shift();
  assert.equal(first.url, "/api/items/REQ-1");
  take("/api/board", snap(3));
  await autoWhileOpening;
  assert.equal(requests.length, 0);
  first.resolve({ok: true, json: async () => ({id: "REQ-1"})});
  await opening;
  assert.equal(hidden, false);
  assert.equal(drawerContent.innerHTML, "loaded full detail");

  const quiet = refreshBoard(true);
  take("/api/board", snap(3));
  await quiet;
  assert.equal(requests.length, 0);

  now += 60000;
  const periodic = refreshBoard(true);
  take("/api/board", snap(3));
  await tick();
  take("/api/items/REQ-1", {id: "REQ-1"});
  await periodic;

  const old = loadDrawerDetail("REQ-1");
  const newest = loadDrawerDetail("REQ-2");
  const a = requests.shift();
  take("/api/items/REQ-2", {id: "REQ-2"});
  await newest;
  a.resolve({ok: true, json: async () => ({id: "REQ-1"})});
  await old;
  assert.equal(state.drawerDetail.id, "REQ-2");

  state.snapshot.pipeline = {items: [{id: "REQ-3", title: "Third", state: "verifying"}]};
  const unavailable = loadDrawerDetail("REQ-3");
  take("/api/items/REQ-3", {error: "<offline>"}, false);
  await unavailable;
  assert.match(drawerContent.innerHTML, /Third/);
  assert.match(drawerContent.innerHTML, /当前仅显示看板摘要/);
  assert.match(drawerContent.innerHTML, /&lt;offline&gt;/);
  assert.match(drawerContent.innerHTML, /重试/);
  assert.equal(state.drawerDetail, null);

  const pending = loadDrawerDetail("REQ-3");
  closeDrawer();
  take("/api/items/REQ-3", {id: "REQ-3"});
  await pending;
  assert.equal(hidden, true);
  assert.equal(state.drawerDetail, null);

  const failed = refreshBoard(false);
  take("/api/board", {error: "temporarily down"}, false);
  await failed;
  assert.match(toasts.at(-1), /temporarily down/);
  const handled = refreshBoard(true);
  take("/api/board", snap(4));
  await handled;
  assert.equal(state.snapshot.items[0].status, 4);
})().then(() => { finished = true; }, (error) => {
  finished = true; console.error(error); process.exitCode = 1;
});
'''
        result = subprocess.run(
            [NODE, "-e", harness, str(BOARD_JS)],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
