#!/usr/bin/env python3
"""Serve a USB HID UPS to NUT through the kernel's hidraw driver.

For UPSes whose firmware breaks under NUT's usbhid-ups (which detaches the
kernel driver, takes the device over through libusb and sends a burst of
requests). Found on a Tripp Lite SMART1500LCDT (09ae:3016): it stops
answering seconds after usbhid-ups opens it, but works for hours when the
kernel's HID driver keeps reading its interrupt reports (as macOS does).

This process keeps /dev/hidrawN open, reads the reports the UPS sends on
its own, asks for a few feature reports every POLL seconds (spaced out), and
writes NUT variables to OUT, which NUT's dummy-ups driver (mode=dummy-once)
re-reads whenever it changes. The file is only rewritten while the UPS is
answering, so the chart can stop dummy-ups when it goes stale and upsmon
reports "lost contact" rather than old data.

Report IDs and bit offsets are for the Tripp Lite HID layout (NUT's
"TrippLite HID" subdriver). Only the stdlib modules in python3-minimal are used.

The firmware also wedges (USB error -71) a minute or so after a program that
had it open closes it, and sometimes on its own. When the UPS goes missing,
or sessions keep failing, the bridge turns its USB hub port off and on
through sysfs, which re-plugs it without anyone touching the cable.

The beeper (HID AudibleAlarmControl) is reported as ups.beeper.status. To
change it, write enable, disable or mute to <OUT without .dev>.cmd (see the
chart's beeper.sh). BEEPER, if set, is applied every time the UPS connects,
because the UPS may forget it after losing power.

Settings come from the environment: UPS_NAME, UPS_VENDOR, UPS_PRODUCT,
UPS_SERIAL (optional), CHARGE_LOW, RUNTIME_LOW, POLL, OUT, CYCLE_PORT, BEEPER.
"""
import errno
import fcntl
import os
import select
import sys
import time

NAME = os.environ.get("UPS_NAME", "ups")
VID = int(os.environ["UPS_VENDOR"], 16)
PID = int(os.environ["UPS_PRODUCT"], 16)
SERIAL = os.environ.get("UPS_SERIAL", "")
CHARGE_LOW = int(os.environ.get("CHARGE_LOW", "20"))
RUNTIME_LOW = int(os.environ.get("RUNTIME_LOW", "300"))
POLL = float(os.environ.get("POLL", "15"))
OUT = os.environ.get("OUT", f"/run/nut/{NAME}.dev")
NODE = os.path.join(os.path.dirname(OUT), f"{NAME}.hidraw")
CYCLE_PORT = os.environ.get("CYCLE_PORT", "true") == "true"
CYCLE_MIN_GAP = 120  # seconds between port power-cycles
CMD = os.path.splitext(OUT)[0] + ".cmd"
BEEPER = os.environ.get("BEEPER", "")

# UPS.PowerSummary.AudibleAlarmControl (HID Power Device usage 0x5A)
BEEPER_REPORT = 0x11
BEEPER_VALUES = {"disable": 1, "enable": 2, "mute": 3}
BEEPER_STATUS = {1: "disabled", 2: "enabled", 3: "muted"}

GAP = 0.3          # seconds between feature requests; faster bursts upset the firmware
WRITE_EVERY = 2.0  # seconds between .dev rewrites while healthy
FRESH = 10.0       # only write while the UPS answered within this many seconds
MAX_ERRORS = 8     # consecutive failed feature reads before reopening

# report id -> payload size in bytes (without the report id)
STATIC = {0x01: 1, 0x02: 1, 0x03: 2, 0x04: 2, 0x06: 2, 0x09: 2}
DYNAMIC = {0x32: 3, 0x34: 1, 0x35: 2, 0x18: 2, 0x19: 2, 0x1b: 2, 0x1c: 2,
           0x1e: 1, 0x20: 2, 0x22: 2, 0x47: 2, BEEPER_REPORT: 1}


def log(msg):
    print(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} [hidraw-bridge:{NAME}] {msg}", flush=True)


def hidiocgfeature(length):  # _IOC(_IOC_READ|_IOC_WRITE, 'H', 0x07, length)
    return (3 << 30) | (length << 16) | (ord("H") << 8) | 0x07


def hidiocsfeature(length):  # _IOC(_IOC_READ|_IOC_WRITE, 'H', 0x06, length)
    return (3 << 30) | (length << 16) | (ord("H") << 8) | 0x06


def find_device():
    """Return the sysfs hidraw name (e.g. 'hidraw0') of the matching UPS, or None."""
    base = "/sys/class/hidraw"
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return None
    for n in names:
        try:
            with open(f"{base}/{n}/device/uevent") as f:
                kv = dict(line.split("=", 1) for line in f.read().splitlines() if "=" in line)
        except OSError:
            continue
        hid = kv.get("HID_ID", "").split(":")
        if len(hid) != 3 or int(hid[1], 16) != VID or int(hid[2], 16) != PID:
            continue
        if SERIAL and kv.get("HID_UNIQ", "") != SERIAL:
            continue
        return n
    return None


def usb_strings(n):
    """Manufacturer, product and serial of the USB device behind hidraw n."""
    usbdev = os.path.dirname(os.path.dirname(os.path.realpath(f"/sys/class/hidraw/{n}/device")))
    out = {}
    for key in ("manufacturer", "product", "serial"):
        try:
            with open(f"{usbdev}/{key}") as f:
                out[key] = f.read().strip()
        except OSError:
            out[key] = ""
    return out


def make_node(n):
    """Create a device node for hidraw n. The pod's /dev is a snapshot from
    when the container started, so a replugged UPS wouldn't appear there."""
    with open(f"/sys/class/hidraw/{n}/dev") as f:
        major, minor = (int(x) for x in f.read().strip().split(":"))
    rdev = os.makedev(major, minor)
    try:
        if os.stat(NODE).st_rdev == rdev:
            return
        os.unlink(NODE)
    except FileNotFoundError:
        pass
    os.mknod(NODE, 0o600 | 0o020000, rdev)  # S_IFCHR


def le16(b):
    return b[0] | (b[1] << 8)


def bit(b, n):
    return bool(b) and len(b) * 8 > n and bool((b[n // 8] >> (n % 8)) & 1)


class Session:
    """One open hidraw handle. Raises OSError when the UPS needs reopening."""

    def __init__(self, n):
        make_node(n)
        self.fd = os.open(NODE, os.O_RDWR | os.O_NONBLOCK)
        self.ident = usb_strings(n)
        self.reports = {}
        self.last_ok = 0.0
        self.errors = 0

    def close(self):
        try:
            os.close(self.fd)
        except OSError:
            pass

    def pump(self, timeout):
        """Collect interrupt reports for up to `timeout` seconds."""
        end = time.time() + timeout
        while True:
            left = end - time.time()
            if left <= 0:
                return
            if not select.select([self.fd], [], [], left)[0]:
                return
            data = os.read(self.fd, 64)  # EIO/ENODEV here means the device went away
            if data:
                self.reports[data[0]] = bytes(data[1:])
                self.last_ok = time.time()

    def feature(self, rid, size):
        buf = bytearray(size + 1)
        buf[0] = rid
        try:
            fcntl.ioctl(self.fd, hidiocgfeature(len(buf)), buf, True)
        except OSError as e:
            if e.errno == errno.ENODEV:
                raise
            self.errors += 1
            if self.errors >= MAX_ERRORS:
                raise OSError(e.errno, f"{self.errors} feature reads failed in a row ({e.strerror})")
            return None
        self.errors = 0
        self.last_ok = time.time()
        self.reports[rid] = bytes(buf[1:])
        return self.reports[rid]

    def set_feature(self, rid, payload):
        """Send a feature report, retrying a few times (spaced out) because
        this firmware answers -71 to requests that come too close together."""
        buf = bytearray([rid]) + bytes(payload)
        for attempt in range(4):
            self.pump(GAP)
            try:
                fcntl.ioctl(self.fd, hidiocsfeature(len(buf)), buf, True)
                return True
            except OSError as e:
                if e.errno == errno.ENODEV:
                    raise
                err = e
            time.sleep(GAP * (attempt + 1))
        log(f"setting report 0x{rid:02x} failed: {err}")
        return False

    def set_beeper(self, action):
        if action not in BEEPER_VALUES:
            log(f"unknown beeper action {action!r} (use enable, disable or mute)")
            return
        if self.set_feature(BEEPER_REPORT, [BEEPER_VALUES[action]]):
            self.pump(GAP)
            now = self.feature(BEEPER_REPORT, 1)
            log(f"beeper {action}: now {BEEPER_STATUS.get(now[0], now[0]) if now else 'unknown'}")

    def read_all(self, wanted):
        for rid, size in wanted.items():
            self.feature(rid, size)
            self.pump(GAP)


def nut_vars(s):
    r = s.reports
    v = {
        "device.type": "ups",
        "device.mfr": s.ident["manufacturer"], "device.model": s.ident["product"],
        "device.serial": s.ident["serial"],
        "ups.mfr": s.ident["manufacturer"], "ups.model": s.ident["product"],
        "ups.serial": s.ident["serial"],
        "ups.vendorid": f"{VID:04x}", "ups.productid": f"{PID:04x}",
        "battery.charge.low": CHARGE_LOW, "battery.runtime.low": RUNTIME_LOW,
        "battery.type": "PbAc",
    }

    def put(key, rid, conv, size):
        b = r.get(rid)
        if b and len(b) >= size:
            v[key] = conv(b)

    put("input.voltage.nominal", 0x01, lambda b: b[0], 1)
    put("input.frequency.nominal", 0x02, lambda b: b[0], 1)
    put("ups.power.nominal", 0x03, le16, 2)
    put("battery.voltage.nominal", 0x04, le16, 2)
    put("input.transfer.low", 0x06, le16, 2)
    put("input.transfer.high", 0x09, le16, 2)
    put("battery.charge", 0x34, lambda b: b[0], 1)
    put("battery.runtime", 0x35, le16, 2)
    put("input.voltage", 0x18, lambda b: f"{le16(b) / 10:.1f}", 2)
    put("input.frequency", 0x19, lambda b: f"{le16(b) / 10:.1f}", 2)
    put("output.voltage", 0x1b, lambda b: f"{le16(b) / 10:.1f}", 2)
    put("output.frequency", 0x1c, lambda b: f"{le16(b) / 10:.1f}", 2)
    put("ups.load", 0x1e, lambda b: b[0], 1)
    put("ups.realpower", 0x47, le16, 2)
    put("battery.voltage", 0x20, lambda b: f"{le16(b) / 10:.1f}", 2)
    put("ups.beeper.status", BEEPER_REPORT, lambda b: BEEPER_STATUS.get(b[0], b[0]), 1)

    st = r.get(0x32)  # UPS.PowerSummary.PresentStatus
    conv = r.get(0x22, b"")  # UPS.PowerConverter.PresentStatus
    on_line = bit(st, 16)
    charge = v.get("battery.charge")
    runtime = v.get("battery.runtime")
    low = bit(st, 9) or (not on_line and (
        (charge is not None and charge <= CHARGE_LOW) or
        (runtime is not None and runtime <= RUNTIME_LOW)))
    flags = ["OL" if on_line else "OB"]
    if bit(st, 20):
        flags.append("CHRG")
    if bit(st, 21):
        flags.append("DISCHRG")
    if low:
        flags.append("LB")
    if bit(st, 23):
        flags.append("RB")
    if bit(conv, 4):
        flags.append("OVER")
    if bit(conv, 2):
        flags.append("BOOST")
    if bit(conv, 1):
        flags.append("TRIM")
    v["ups.status"] = " ".join(flags)
    v["ups.alarm"] = "Internal failure" if bit(st, 7) else ""
    if not v["ups.alarm"]:
        del v["ups.alarm"]
    return v


def write_dev(v):
    tmp = OUT + ".tmp"
    with open(tmp, "w") as f:
        f.write("# Written by hidraw-bridge.py; served by dummy-ups\n")
        for k, val in v.items():
            f.write(f"{k}: {val}\n")
    os.replace(tmp, OUT)


def run_session(n):
    s = Session(n)
    try:
        s.pump(1.0)
        # The first answer after opening is often stale or an error: discard it
        s.feature(0x34, 1)
        s.pump(GAP)
        s.reports.pop(0x34, None)
        s.read_all(STATIC)
        log(f"connected to {n}: {s.ident['manufacturer']} {s.ident['product']} serial {s.ident['serial']}")
        if BEEPER:
            current = s.feature(BEEPER_REPORT, 1)
            s.pump(GAP)
            if not current or current[0] != BEEPER_VALUES.get(BEEPER):
                s.set_beeper(BEEPER)
        last_status = None
        next_poll = next_write = 0.0
        while True:
            now = time.time()
            if now >= next_poll:
                s.read_all(DYNAMIC)
                next_poll = time.time() + POLL
            try:
                with open(CMD) as f:
                    action = f.read().strip()
                os.unlink(CMD)
                s.set_beeper(action)
                next_write = 0.0
            except FileNotFoundError:
                pass
            if time.time() >= next_write and time.time() - s.last_ok < FRESH and 0x32 in s.reports:
                v = nut_vars(s)
                write_dev(v)
                if v["ups.status"] != last_status:
                    log(f"status {v['ups.status']}, charge {v.get('battery.charge', '?')}%, "
                        f"runtime {v.get('battery.runtime', '?')}s")
                    last_status = v["ups.status"]
                next_write = time.time() + WRITE_EVERY
            if time.time() - s.last_ok > 30:
                raise OSError(errno.ETIMEDOUT, "no data from the UPS for 30s")
            s.pump(0.5)
            if find_device() != n:
                raise OSError(errno.ENODEV, "device disappeared")
    finally:
        s.close()


def find_usb_port():
    """sysfs 'disable' switch of the hub port the UPS is plugged into, found
    from the USB device itself (present even when the HID driver failed)."""
    base = "/sys/bus/usb/devices"
    for d in sorted(os.listdir(base)):
        if ":" in d or d.startswith("usb"):
            continue
        try:
            with open(f"{base}/{d}/idVendor") as f:
                vid = int(f.read(), 16)
            with open(f"{base}/{d}/idProduct") as f:
                pid = int(f.read(), 16)
        except (OSError, ValueError):
            continue
        if vid != VID or pid != PID:
            continue
        if SERIAL:
            try:
                with open(f"{base}/{d}/serial") as f:
                    if f.read().strip() != SERIAL:
                        continue
            except OSError:
                continue
        bus, path = d.split("-", 1)
        if "." in path:   # behind a hub: 2-4.2 -> 2-4:1.0/2-4-port2
            parent, port = d.rsplit(".", 1)
            return f"{base}/{parent}:1.0/{parent}-port{port}/disable"
        return f"{base}/{bus}-0:1.0/usb{bus}-port{path}/disable"
    return None


last_port = None
last_cycle = 0.0


def cycle_port(reason):
    """Turn the UPS's USB port off and on: a replug without touching the cable.
    The firmware sometimes wedges (-71/EPROTO) and only recovers this way."""
    global last_port, last_cycle
    if not CYCLE_PORT or time.time() - last_cycle < CYCLE_MIN_GAP:
        return
    port = find_usb_port() or last_port
    if not port or not os.path.exists(port):
        return
    last_port = port
    last_cycle = time.time()
    log(f"{reason}; power-cycling its USB port ({port})")
    try:
        with open(port, "w") as f:
            f.write("1")
        time.sleep(3)
        with open(port, "w") as f:
            f.write("0")
    except OSError as e:
        log(f"could not power-cycle the port: {e}")
    time.sleep(5)


def main():
    global last_port
    log(f"looking for {VID:04x}:{PID:04x}{' serial ' + SERIAL if SERIAL else ''}")
    missing_since = None
    quick_failures = 0
    while True:
        n = find_device()
        if not n:
            if missing_since is None:
                missing_since = time.time()
                log("UPS not found (unplugged, or the kernel's HID driver isn't attached); waiting")
            elif time.time() - missing_since > 20:
                cycle_port("UPS missing for 20s")
            time.sleep(2)
            continue
        missing_since = None
        last_port = find_usb_port() or last_port
        started = time.time()
        try:
            run_session(n)
        except OSError as e:
            log(f"lost {n}: {e}; reopening")
        quick_failures = quick_failures + 1 if time.time() - started < 120 else 1
        if quick_failures >= 2:
            cycle_port(f"{quick_failures} sessions failed within 2 minutes")
            quick_failures = 0
        time.sleep(2)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
