(() => {
  const image = document.getElementById("cameraImage");
  const guide = document.getElementById("guide");
  const state = document.getElementById("state");
  const full = document.getElementById("fullscreen");
  let active = true, objectURL = null, timer = null, controller = null, generation = 0;
  function status(text, live) {
    if (state.textContent !== text) state.textContent = text;
    state.classList.toggle("live", live);
    image.hidden = guide.hidden = !live;
    if (!live && objectURL) { URL.revokeObjectURL(objectURL); objectURL = null; image.removeAttribute("src"); }
  }
  async function poll() {
    if (!active || document.hidden) return;
    const id = ++generation;
    controller = new AbortController();
    try {
      const response = await fetch("/api/camera", {cache: "no-store", signal: controller.signal});
      if (!response.ok) throw Error();
      const blob = await response.blob();
      if (!active || id !== generation || document.hidden) return;
      const url = URL.createObjectURL(blob);
      const probe = new Image(); probe.src = url;
      try { await probe.decode(); } catch { URL.revokeObjectURL(url); throw Error(); }
      if (!active || id !== generation || document.hidden) { URL.revokeObjectURL(url); return; }
      if (objectURL) URL.revokeObjectURL(objectURL);
      objectURL = url; image.src = url;
      status("Live camera", true);
    } catch {
      if (active && id === generation && !document.hidden) status("Waiting for Reachy's Greeter mode and camera…", false);
    } finally {
      if (active && id === generation && !document.hidden) timer = setTimeout(poll, 180);
    }
  }
  function pause() {
    generation++; clearTimeout(timer); controller?.abort();
    status("Camera paused", false);
  }
  document.addEventListener("visibilitychange", () => { if (document.hidden) pause(); else poll(); });
  window.addEventListener("pagehide", () => { active = false; pause(); });
  window.addEventListener("pageshow", event => { if (event.persisted) { active = true; poll(); } });
  full.addEventListener("click", async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch { full.textContent = "Full screen unavailable"; }
  });
  document.addEventListener("fullscreenchange", () => { full.textContent = document.fullscreenElement ? "Exit full screen" : "Full screen"; });
  poll();
})();
