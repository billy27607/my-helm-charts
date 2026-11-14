# nut-client

A [NUT](https://networkupstools.org/) client for a node powered by a UPS whose USB data cable is plugged into a **different** machine. It runs `upsmon` as a *secondary* against that machine's NUT server (for example the [nut-ups](../nut-ups) chart) and powers off this node when the UPS is about to run out.

It never talks to the UPS hardware and never cuts UPS power. The server does that after its clients, including this one, have shut down.

## Shutdown sequence

1. Power fails. The server's UPS goes **OB** (on battery). Nothing happens here yet.
2. The server reaches its low-battery threshold (nut-ups: ≤ 30% or ≤ 300 s runtime) and raises **FSD**.
3. This client sees FSD (or OB + LB) and runs `systemctl poweroff` on the node via `nsenter` (`hostPID` + privileged). upsmon stays logged in until the host is actually going down.
4. The server waits up to its `hostSync` (nut-ups: 60 s) for clients to log out, then tells the UPS to cut outlet power after `offDelay` (nut-ups: 300 s) and restore it when mains returns.

So this node must finish powering off within roughly `hostSync + offDelay` of FSD. For VMs, mind `libvirt-guests` (`ON_SHUTDOWN`, `SHUTDOWN_TIMEOUT`).

If contact with the server is lost while the UPS was last seen on battery, upsmon assumes the worst and shuts down.

Set the BIOS option "Restore on AC power loss" to **Power On** so the node comes back after an outage.

## Early shutdown (shedding non-critical load)

For a node that doesn't need to ride out an outage, shut it down early so the rest of the equipment on the UPS gets more runtime:

```yaml
earlyShutdown:
  afterSeconds: 120   # power off after 2 min on battery (0 = off)
  belowCharge: 0      # and/or at or below this battery % while on battery (0 = off)
```

- Most outages are short blips, so `afterSeconds` lets the node ride through them. If mains returns first, the countdown resets.
- Only this node shuts down; it doesn't set FSD on the server (which would shut down every client). The normal late shutdown above remains as a backstop.
- Alert: "*host* shutting down early".

**Coming back up:** after an early shutdown the UPS outlets usually never lose power, because the server only cuts them if the battery runs low. So "Restore on AC power loss" won't fire, and the node **stays off** when mains returns. Power it on by hand or with Wake-on-LAN. Only if the outage lasted long enough for the server to cut the outlets does it boot by itself.

## Install

The image is the nut-ups image (it already has `upsmon`, `nsenter` and `curl`). It isn't in any registry (see [nut-ups: The image is not in a registry](../nut-ups/README.md#the-image-is-not-in-a-registry)), so side-load it onto the node first. my-lab already has 1.1.0 cached; any nut-ups tag works.

```bash
docker save ghcr.io/billy27607/nut-ups:1.1.0 | ssh my-lab 'sudo k3s ctr images import -'
```

The server password and notification credentials (use the same provider as the server) are needed on first install only. They're stored in the chart's Secret and kept across upgrades.

```bash
sec() { kubectl --context bsmart -n ups get secret nut-ups -o jsonpath="{.data.$1}" | base64 -d; }
helm --kube-context my-lab upgrade --install nut-client charts/nut-client -n ups --create-namespace \
  --set server.password="$(sec monitor-password)" \
  --set notifications.pushover.userKey="$(sec pushover-user)" --set notifications.pushover.apiToken="$(sec pushover-token)"
# or, for ntfy: --set notifications.provider=ntfy --set notifications.ntfy.topic="$(sec ntfy-topic)"
```

It installs in **dry-run** mode (`shutdown.dryRun: true`): a shutdown is only logged. Test it, then switch:

```bash
helm --kube-context my-lab upgrade nut-client charts/nut-client -n ups --reuse-values --set shutdown.dryRun=false
```

### Testing

```bash
kubectl --context my-lab -n ups logs deploy/nut-client -f
# On the server, list the clients logged in to the UPS:
kubectl --context bsmart -n ups exec deploy/nut-ups -c nut -- upsc -c ups@localhost
```

To test a dry-run shutdown without an outage, set FSD on the server. **This shuts down the server and every other client for real** unless they're in dry-run too, so only do it when everything is in dry-run or you're ready for the whole UPS group to go down.

## Notifications

The server already alerts on power events, so by default this client only pushes (Pushover or ntfy, `notifications.provider`) what the server can't see:

| Event | Alert |
|---|---|
| `COMMBAD`, `NOCOMM` | *host* lost contact with UPS server (repeated every `lostContactRepeat`) |
| `COMMOK` | *host* reconnected to UPS server |
| `FSD`, `SHUTDOWN` | *host* ordered to shut down / shutting down |

Add `ONBATT`, `ONLINE` or `LOWBATT` to `notifications.events` for duplicate power alerts.

## Values

| Key | Default | |
|---|---|---|
| `server.host` / `server.port` | `192.168.100.25` / `3493` | NUT server |
| `server.upsName` | `ups` | UPS name on the server |
| `server.label` | `APC` | Shown in alert titles |
| `server.user` / `server.password` | `monuser` / required | Server account with `upsmon secondary` |
| `shutdown.powerValue` | `1` | Power supplies in this node fed by that UPS |
| `shutdown.hostCommand` | `systemctl poweroff` | Run on the host |
| `shutdown.dryRun` | `true` | Only log the shutdown |
| `earlyShutdown.afterSeconds` | `0` (off) | Power off after this long on battery |
| `earlyShutdown.belowCharge` | `0` (off) | Power off at or below this battery % on battery |
| `deadTime` | `25` | Seconds without contact before the server counts as lost |
| `notifications.provider` | `pushover` | `pushover` or `ntfy` (same as the server) |
| `notifications.pushover.userKey` / `apiToken` | required for pushover | Reuse the server's |
| `notifications.ntfy.topic` | required for ntfy | Reuse the server's |
