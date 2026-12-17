// No robot/browser required: exercise the guest view's connection lifecycle
// against the same pose subscriber used by Field Desk.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

test("guest figure automatically mirrors, reconnects and suspends when hidden", () => {
  const root = path.join(__dirname, "..");
  const handlers = {};
  const windowHandlers = {};
  const sockets = [];
  const timers = new Map();
  let timerId = 0;
  let poses = [];
  let previews = 0;
  const elements = Object.fromEntries(["cameraImage", "guide", "state", "fullscreen", "poseConnection"].map(id =>
    [id, {hidden: false, textContent: "", addEventListener() {}, removeAttribute() {}, classList: {toggle() {}}}]));
  const document = {
    hidden: false, getElementById: id => elements[id],
    querySelector: () => ({}),
    addEventListener: (name, fn) => (handlers[name] ||= []).push(fn)
  };
  class WebSocket {
    constructor(url) { this.url = url; sockets.push(this); }
    close() { this.closed = true; }
  }
  const context = vm.createContext({
    document, window: {addEventListener: (name, fn) => (windowHandlers[name] ||= []).push(fn)},
    WebSocket, AbortController, fetch: () => new Promise(() => {}),
    setTimeout: (fn, ms) => {timers.set(++timerId, {fn, ms}); return timerId;},
    clearTimeout: id => timers.delete(id),
    URL
  });
  vm.runInContext(fs.readFileSync(path.join(root, "field-desk/portrait-motion.js"), "utf8"), context);
  context.animateReachyPortrait = () => ({
    mirror: pose => poses.push(pose), preview: () => previews++
  });
  vm.runInContext(fs.readFileSync(path.join(root, "field-desk/guest.js"), "utf8"), context);
  assert.equal(sockets.length, 1);
  assert.match(sockets[0].url, /frequency=20/);
  assert.equal(elements.poseConnection.textContent, "Connecting to robot…");
  const sample = JSON.stringify({head_pose: {yaw: .2, pitch: 0, roll: 0, x: 0, y: 0, z: 0},
    body_yaw: 0, antennas_position: [0, 0]});
  sockets[0].onmessage({data: sample});
  assert.equal(poses.length, 1);
  assert.equal(elements.poseConnection.hidden, true);
  sockets[0].onclose();
  assert.equal(elements.poseConnection.textContent, "Robot offline");
  const retry = [...timers.values()].find(t => t.ms === 3000);
  assert.ok(retry);
  retry.fn();
  assert.equal(sockets.length, 2);
  document.hidden = true;
  handlers.visibilitychange.forEach(fn => fn());
  assert.equal(sockets[1].closed, true);
  assert.equal(timers.size, 0);
  document.hidden = false;
  handlers.visibilitychange.forEach(fn => fn());
  assert.equal(sockets.length, 3);
  windowHandlers.pagehide.forEach(fn => fn());
  assert.equal(sockets[2].closed, true);
  assert.ok(previews >= 2);
});
