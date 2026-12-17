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
4. Power on the robot and choose Live → Greeter → Start Reachy on the homepage.
   Alternatively, the legacy standalone launcher is still available (do not run both):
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


## Windows startup readiness

The original Windows `start.ps1` is a local file, not part of this branch.
It should check the current daemon status, not only text left in an old
daemon.log. The SDK v1.14.0 log-file option appends to existing logs.
While the robot is stopped, archive or remove the old daemon.log before
starting a new session, and confirm the live status at
http://127.0.0.1:8000/api/daemon/status. Greeter INFO messages are now sent
to stdout, which the Windows launcher captures as logs/greeter.log.
Reserve port 8766 for Field Desk; the Greeter port defaults to 8765.

## Live control from the homepage (Windows)

Double-click `scripts/open-field-desk.cmd` in File Explorer (or run
`..\.venv\Scripts\python.exe -m greeter.field_desk` from the checkout).
Keep that terminal open. Use http://127.0.0.1:8766 in your browser.
Do not run the separate start.ps1 or another Reachy session at the same time.

1. Connect power and USB, switch on Reachy and leave space for movement.
2. Save the OpenAI API key in Field Desk if necessary.
3. Select **Live** and a single role. Leave Auto COM blank for automatic USB
   detection. If multiple USB serial devices are listed, use Windows Device
   Manager to identify Reachy's actual COM port and enter it.
4. Click **Start Reachy** and wait for voice connected. The local supervisor
   starts the SDK daemon and the selected greeter application, sets speaker
   volume, monitors the processes and reports startup or connection failures.
   It will not take over a daemon that is already listening on port 8000.
5. For Greeter, open the Luma scanner with the existing extension and use the
   Guest camera tab. Translator and Compliment do not provide the guest QR feed.
6. Click **Stop Reachy**, wait for the stopped message, and verify the robot
   is still before switching off or unplugging. Ctrl+C in the Field Desk
   terminal also requests shutdown. Closing the browser tab alone does not
   stop the robot. If shutdown requires force or cannot be confirmed, check
   the robot and running processes before unplugging.

The Windows SDK/device drivers and project virtualenv are still required.
If pyserial is missing, install the updated requirements. The supervisor writes
fresh `logs/live-daemon.log`, `logs/live-daemon-output.log` and
`logs/live-app.log`. Logs may contain event transcripts; keep them private.
Voice readiness reflects the app's connection log, not a microphone or speaker
test. Test camera, audio, robot motion and QR check-in physically. The browser
controls are local only and use the same origin/token restrictions as settings.
The **Demo** option still allows two simulated roles with no robot.
