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

# X-Carve CNC host

Moved to the `xcarve/` folder of the [playbooks](https://github.com/billy27607/playbooks) repo (`~/Documents/playbooks/xcarve`). It's the `xcarve` and `pendant_kiosk` roles plus a full rebuild guide, run with Podman instead of the old `xcarve` chart on k3s. The history up to the move is in this repo.
