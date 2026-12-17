# Guest camera and API key settings (Windows)

Keep the existing Windows start.ps1 and stop.ps1 scripts.

1. From the repository root run:
   `powershell -ExecutionPolicy Bypass -File .\scripts\field-desk.ps1`
2. Open http://127.0.0.1:8766 (not the HTML file directly).
3. Click **API key**, paste the new key into the masked input and save. The key
   is written to the Git-ignored .env on this PC, preserving other settings.
   It is sent only to the local settings endpoint when saving, and never returned.
   No automatic authentication or billing validation is performed. Restart the
   robot application to apply a replacement key. The key is plaintext on disk,
   accessible to your Windows account; this is not OS credential-vault encryption.
4. Power on the robot and start the existing Greeter mode in another terminal:
   `powershell -ExecutionPolicy Bypass -File .\scripts\start.ps1 -Mode greeter`
5. Open the Luma scanner as before, with its extension and Reachy camera selected.
6. Click **Guest camera** in Field Desk. Move the new tab/window to the guest
   display, then click Full screen. The left-hand animated Reachy automatically
   mirrors the physical robot pose when the local daemon is available. The
   right-hand square shows the real camera view and the QR alignment guide.
   A clearly labelled demo figure is shown while the pose stream is unavailable.
   Let the guest align their phone in the guide. The operator home page is unchanged.
   This is the raw Reachy SDK camera view, not the digitally zoomed/enhanced Luma
   feed; the alignment box is advisory, not a measured distance or a check-in result.
   The Luma scanner remains responsible for actual check-in.
7. Close the guest tab to stop polling. Stop the robot before unplugging it.
   Stop the local Field Desk server with Ctrl+C when finished.

Camera frames are retrieved only on demand, locally, and never saved by this
feature. Keep the guest display away from bystanders' view and open only while
check-in is active. No API key is needed to open the settings or guest screen.
The guest camera waits when the robot/Greeter backend is not running. Do not
expose the local server beyond loopback. The display is not a separate network kiosk.
