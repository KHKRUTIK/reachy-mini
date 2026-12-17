(() => {
  const $ = (id) => document.getElementById(id);
  const local = location.origin === "http://127.0.0.1:8766";
  const setup = "Start the local Field Desk server: python -m greeter.field_desk, then open http://127.0.0.1:8766";
  const dialog = $("keyDialog");
  let token = "", saving = false;
  $("guestButton").addEventListener("click", () => {
    if (!local) { alert(setup); return; }
    window.open("/guest.html", "_blank", "noopener,noreferrer");
  });
  $("keyButton").addEventListener("click", async () => {
    if (!local) { alert(setup); return; }
    $("keyInput").value = "";
    $("keyState").textContent = "Checking local configuration…";
    $("keyMessage").textContent = "Saved only to the local .env file. Restart the robot app to use a new key.";
    $("keySave").disabled = true;
    token = "";
    dialog.showModal();
    try {
      const response = await fetch("/api/settings", {cache: "no-store"});
      if (!response.ok) throw Error();
      const data = await response.json();
      token = data.token;
      $("keyState").textContent = data.configured ? "A key is saved. Enter a new key to replace it." : "No key is saved yet.";
      $("keySave").disabled = false;
    } catch {
      $("keyState").textContent = "Local settings service unavailable. Close and try again.";
    }
  });
  $("keyCancel").addEventListener("click", () => { if (!saving) dialog.close(); });
  dialog.addEventListener("cancel", event => { if (saving) event.preventDefault(); });
  dialog.addEventListener("close", () => { $("keyInput").value = ""; token = ""; });
  $("keyForm").addEventListener("submit", async event => {
    event.preventDefault();
    if (!token || saving) return;
    saving = true; $("keySave").disabled = true; $("keyCancel").disabled = true;
    $("keyMessage").textContent = "Saving locally…";
    try {
      const response = await fetch("/api/settings/key", {
        method: "POST", headers: {"Content-Type": "application/json", "X-Reachy-Token": token},
        body: JSON.stringify({key: $("keyInput").value.trim()}), cache: "no-store"
      });
      const body = await response.json();
      if (!response.ok) {
        $("keyMessage").textContent = body.error || "Could not save key.";
        return;
      }
      $("keyInput").value = "";
      $("keyState").textContent = "Key saved (not yet validated).";
      $("keyMessage").textContent = "Saved. Restart the robot app to use the new key.";
    } catch {
      $("keyMessage").textContent = "Could not reach local settings. Try again.";
    } finally {
      saving = false; $("keySave").disabled = false; $("keyCancel").disabled = false;
    }
  });
})();
