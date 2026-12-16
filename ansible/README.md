# Standalone NUT servers (Ansible)

For hosts too small to run k3s, such as a Raspberry Pi with a USB UPS. The `nut_standalone` role installs NUT from apt and configures it the same way as the [nut-ups chart](../charts/nut-ups):

- **Shutdown:** upsd and a primary upsmon declare low battery from their own thresholds, not the UPS's flag. The default is 20% charge or 300 s of runtime left.
- **Kill power:** at shutdown the UPS cuts its outlets and turns them back on when mains returns. This uses Debian's `nutshutdown` hook.
- **Accounts:** the same accounts as the chart (`admin`, `upsmon`, `monuser`). The passwords are read at run time from the chart's Secret (`ups/nut-ups` on the `bsmart` context), so none are stored in this repo.
- **Notifications:** Pushover alerts for outages, low battery, lost contact and battery replacement, using the credentials from the same Secret.
- **Self-test:** a monthly quick battery test (`nut-selftest.timer`), with the result sent as a notification.
- **Beeper:** an optional setting, applied on every run.

## Requirements

On your Mac:
- `ansible`, `kubectl` and `jq`
- a kube context that can read the Secret

On each host:
- SSH access by the inventory name
- passwordless sudo
- Python 3

## Usage

```sh
cd ansible
ansible-playbook nut-standalone.yml --check --diff   # preview (secret-bearing files show only "changed")
ansible-playbook nut-standalone.yml                  # apply
ansible-playbook nut-standalone.yml -l bakerrd-sdr   # one host
```

Re-run the playbook after the chart's passwords or Pushover credentials change. It only restarts NUT when a config file actually changes.

## Adding a host

1. Find the UPS's USB IDs with `ssh <host> lsusb`.
2. Add the host under `nut_standalone` in [inventory.yml](inventory.yml).
3. Create `host_vars/<host>.yml`. Every setting is listed in [defaults/main.yml](roles/nut_standalone/defaults/main.yml). A minimal file:

   ```yaml
   nut_ups_name: myups            # clients use myups@<host-ip>
   nut_ups_label: "CyberPower"    # shown in notification titles
   nut_ups_description: "CyberPower CP1500"
   nut_ups_vendorid: "0764"
   nut_ups_productid: "0501"
   nut_dry_run: true              # start here, then remove once it looks right
   ```

4. Run the playbook with `--check --diff -l <host>`, then without `--check`.
5. Check the UPS with `ssh <host> upsc myups@localhost`. If it reports `battery.runtime` in minutes (as the Belkin does), set `nut_battery_runtime_low: 0` and `nut_runtime_in_minutes: true`. Otherwise it reports low battery the moment the power fails.

## Hosts

| Host | UPS | Notes |
|---|---|---|
| `bakerrd-sdr` (192.168.100.17, Pi 2) | Belkin F6C550-AVR, `belkin550` | Shuts down at 20% charge. The runtime threshold is off because this UPS reports runtime in minutes. |

## Checking on a host

| What | Command |
|---|---|
| Logs | `journalctl -t nut-notify -t nut-push -t nut-shutdown -t nut-selftest`, and `journalctl -u nut-monitor -u nut-driver@<ups>` for NUT itself |
| Run the self-test now | `sudo systemctl start nut-selftest` |

# CNCjs pendant kiosk (Ansible)

The `pendant_kiosk` role turns a host with a touch screen into a full-screen [CNCjs pendant](../charts/xcarve), which CNCjs serves at `http://xcarve.baezw.com:8000/pendant/`.

- **Display:** `cage`, a compositor that runs one Wayland app, shows Chromium in kiosk mode on tty1. It runs as the user `kiosk` under `pendant-kiosk.service`, and replaces the login prompt on that VT.
- **Login:** the pendant normally takes its token from the main CNCjs UI. Instead, at each start the launcher signs in to CNCjs anonymously (`POST /api/signin`; CNCjs has no users) and opens the pendant with `?token=`. These tokens last 30 days, so `pendant-kiosk-restart.timer` restarts the kiosk weekly (Sunday 04:00) to get a new one.
- **Chromium:** installed from the snap, because Ubuntu has no Chromium deb. The kiosk user's home is under `/home`, which snaps need.

## Usage

```sh
cd ansible
ansible-playbook pendant-kiosk.yml --check --diff   # preview (the first run fails at "Enable and start": the unit isn't installed yet)
ansible-playbook pendant-kiosk.yml                  # apply
```

Settings are listed in [defaults/main.yml](roles/pendant_kiosk/defaults/main.yml). Per-host settings go in `host_vars/<host>.yml`. For example, `pendant_kiosk_rotation: 180` turns the picture with `wlr-randr` and the touch input with a udev rule that sets a libinput calibration matrix, so taps stay where you touch.

## Hosts

| Host | Screen | Notes |
|---|---|---|
| `xcarve` (192.168.100.4) | Waveshare 7" 800x480 on HDMI-A-2, USB touch (0eef:0005) | The CNC host: CNCjs runs here in k3s, so after a reboot the screen stays blank until the CNCjs pod answers, about 2.5 minutes after power-on. Mounted with the cables at the bottom left, so `pendant_kiosk_rotation: 180`. Built and tested first on spare1. |

## Checking on a host

| What | Command |
|---|---|
| Logs | `journalctl -u pendant-kiosk` for start and stop, `journalctl _COMM=pendant-kiosk` for the launcher ("waiting for CNCjs"). The launcher runs in the kiosk's login session, so its output isn't logged under the unit. |
| Reload the page (also gets a new token) | `sudo systemctl restart pendant-kiosk` |
| Get a shell on the screen | `Ctrl+Alt+F2` on a keyboard plugged into the host |
| Screenshot | `sudo -u kiosk XDG_RUNTIME_DIR=/run/user/$(id -u kiosk) WAYLAND_DISPLAY=wayland-0 grim /tmp/kiosk.png` (`apt install grim`) |
| After a dry-run shutdown | `sudo systemctl restart nut-driver@<ups> nut-monitor` clears the FSD state |
