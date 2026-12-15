#!/usr/bin/env python3
"""Build the X-Carve pendant layout (cncjs-pendant-streamdeck config.json).

A 7x5 grid for a landscape tablet. The file browser, numpad, alarm, G-code
preview and sort/detail screens (and their buttons) are taken from the
pendant release's config.example.json; the jog and job screens are defined
here.

Usage:
  scripts/xcarve-pendant-layout.py path/to/config.example.json \
      > charts/xcarve/files/pendant-config.json

The probe / safe-Z / go-to-zero buttons send the G-code in MACROS and
probe_xy_gcode below. X/Y probing uses the Z touch plate held against the
left / front side of the stock; the BIT button picks the bit diameter (the
pendant cannot put a variable into G-code, so each size is its own button).
"""
import json
import sys

COLUMNS, ROWS = 7, 5

# Palette indexes (ui.palette below)
DARK, GREY, RED, ORANGE, GREEN, BLUE, PINK, TEAL, NAVY = range(9)
WHITE = "#ffffff"

# Everything below is in inches: the probe / safe-Z / go-to-zero G-code runs
# in G20 and the touch plate is typed in inches.
PLATE_IN = 0.757  # Z touch plate thickness: 19.23 mm. Measured 0.75 in; the
# extra 0.007 in is an empirical Z correction (cuts came out ~0.004 in shallow
# with 0.753 in, 2026-12-15). X/Y probing uses it too.
# The plate can be changed on the pendant (hold the BIT tile). The value lives
# in CNCjs's in-memory `global` object, so it is back to PLATE_IN after CNCjs
# restarts; values outside this range (typos, 0, blank, mm) also use PLATE_IN.
PLATE_MIN_IN, PLATE_MAX_IN = 0.2, 2
PLATE_LINE = (f"%PLATE=global.plate >= {PLATE_MIN_IN} && global.plate <= {PLATE_MAX_IN}"
              f" ? global.plate : {PLATE_IN}")
# The pendant cannot put a typed number into G-code, but its enterWcs action
# sends `G10 L20 P1 <argument><typed value>`. With this argument the G10 line
# has no axis word, so Grbl rejects it (error:26, harmless outside a job) and
# the next line stores the value: %global.plate=<typed value>.
PLATE_ENTRY_ARG = "\n%global.plate="
# Machine Z (G53, inches) to retract to before XY moves: just below the Z
# homing switch. X-Carve homes Z to the top, so machine Z is negative below;
# homing leaves Z at -$27 (pull-off, 1 mm = 0.04 in), so -0.06 almost never
# lowers Z.
SAFE_Z_MACHINE_IN = -0.06

# Start of the go-to-corner G-code: note units / distance mode / work
# coordinate system to restore, raise Z to SAFE_Z_MACHINE_IN.
CORNER_PRELUDE = f"""%UNITS=modal.units
%DIST=modal.distance
%WCS=modal.wcs === 'G59' ? 'G54' : modal.wcs
G20
G53 G0 Z{SAFE_Z_MACHINE_IN}"""
# Typing a corner coordinate (machine X or Y, in the current units) uses
# enterWcs like the plate entry: `G10 L20 P1 ` fails harmlessly (error:26)
# and the next line writes the G59 offset.
CORNER_ENTRY_ARG = "\nG10 L2 P6 {}"

# Multi-line G-code sent by the probe / safe-Z / go-to-zero buttons. CNCjs
# expands the %VAR= / [VAR] lines for plain G-code commands, so each runs in
# inches (G20) and restores the units/distance mode it found. (Sent as
# "gcode" actions: the pendant's "macro" action does not reach the machine
# with CNCjs 1.14.)
MACROS = {
    "Pendant: Probe Z": f"""; Probe Z with the touch plate (set on the pendant, default {PLATE_IN} in).
; Put the plate under the bit and the clip on the bit first.
{PLATE_LINE}
%UNITS=modal.units
%DIST=modal.distance
G20 G91
G38.2 Z-2 F6
G0 Z0.08
G38.2 Z-0.2 F1
G10 L20 P0 Z[PLATE]
G0 Z0.2
[UNITS] [DIST]
""",
    "Pendant: Safe Z": f"""; Raise Z to just below the top
%UNITS=modal.units
G20
G53 G0 Z{SAFE_Z_MACHINE_IN}
[UNITS]
""",
    "Pendant: Go to XY zero": f"""; Raise Z, then rapid to work X0 Y0
%UNITS=modal.units
%DIST=modal.distance
G20
G53 G0 Z{SAFE_Z_MACHINE_IN}
G90 G0 X0 Y0
[UNITS] [DIST]
""",
    # The registration corner: a fixed mechanical corner on the spoilboard
    # that stock is pushed into, reused across projects. Kept as the G59
    # work offset: Grbl stores it in EEPROM (kept across CNCjs restarts,
    # power cycles and projects; lost only if Grbl's settings are reset or
    # the firmware reflashed), and unlike the G28/G30 positions it can be
    # typed in (G10 L2 P6, machine coordinates) as well as taken from where
    # the bit is (G10 L20 P6 X0 Y0). Machine coordinates, so it is only the
    # same spot after homing. So G59 is not free for jobs to use.
    "Pendant: Corner here": """; Make this X/Y the registration corner (G59 X0 Y0)
G10 L20 P6 X0 Y0
""",
    "Pendant: Go to corner": f"""; Raise Z, then rapid to the registration corner (G59 X0 Y0)
{CORNER_PRELUDE}
G59 G90 G0 X0 Y0
[WCS] [UNITS] [DIST]
""",
    # Zeroes the work coordinate system in use (never G59 itself: from G59
    # it switches to G54 first, so the corner is not wiped).
    "Pendant: Go to corner and zero XY": f"""; Raise Z, rapid to the registration corner (G59 X0 Y0), set work X0 Y0 there
{CORNER_PRELUDE}
G59 G90 G0 X0 Y0
[WCS] [UNITS] [DIST]
G10 L20 P0 X0 Y0
""",
}

# Bit sizes for X/Y probing: (flag value, label, diameter in). The BIT button
# cycles the "bit" user flag through these; the first is used when it is unset
# (the flag resets when the pendant page reloads).
BITS = [("3.175", '1/8"', 0.125), ("6.35", '1/4"', 0.25), ("1.5875", '1/16"', 0.0625),
        ("3", "3 mm", 3 / 25.4), ("6", "6 mm", 6 / 25.4)]
PROBE_XY_SEARCH_IN = 0.8  # how far the probe travels looking for the plate


def bit_if(i):
    cond = f"ui.userFlags.bit === '{BITS[i][0]}'"
    return f"!ui.userFlags.bit || {cond}" if i == 0 else cond


def probe_xy_gcode(axis, label, dia):
    # Front-left corner: the plate is held flat against the left (X) or front
    # (Y) side of the stock and the bit probes toward it in +X / +Y. The stock
    # edge is then one plate thickness plus the bit radius past the contact.
    radius = round(dia / 2, 5)  # inches
    side = "left" if axis == "X" else "front"
    return f"""; Probe {axis} with the touch plate (default {PLATE_IN} in) against the {side} side of the stock,
; {label} bit ({round(dia, 4)} in). Bit below the top of the plate, within {PROBE_XY_SEARCH_IN} in of it, clip on.
{PLATE_LINE}
%UNITS=modal.units
%DIST=modal.distance
G20 G91
G38.2 {axis}{PROBE_XY_SEARCH_IN} F6
G0 {axis}-0.08
G38.2 {axis}0.2 F1
G10 L20 P0 {axis}-[PLATE + {radius}]
G0 {axis}-0.2
[UNITS] [DIST]
"""

# Stock scenes kept as-is (and every button they use)
KEEP_SCENES = ["alarm", "numpad", "currentGcode", "fileDetails", "sort"]
# Stock buttons used by the built-in file list (not in any scene)
KEEP_BUTTONS = ["fileListFile", "fileListFolder", "fileListPreviousFolder",
                "fileListDownArrow", "fileListUpArrow", "sortScene"]


def act(action, *args, event=None):
    a = {"action": action}
    if args:
        a["arguments"] = list(args)
    if event:
        a["event"] = event
    return a


def btn(bg, text=None, icon=None, actions=None, **kw):
    # Palette index 0 renders as no background, so give white tiles a colour
    b = {"bgColor": WHITE if bg == DARK else bg}
    if text is not None:
        b["text"] = text
    if icon:
        b["icon"] = icon
    if actions:
        b["actions"] = actions
    b.update(kw)
    return b


def jog_buttons():
    b = {}
    dirs = {"X": ("chevron_left_circle", "chevron_right_circle"),
            "Y": ("chevron_down_circle", "chevron_up_circle"),
            "Z": ("push_down", "push_up")}
    for axis, (minus_icon, plus_icon) in dirs.items():
        for sign, icon in (("-", minus_icon), ("+", plus_icon)):
            name = f"{axis}{'Plus' if sign == '+' else 'Minus'}"
            common = dict(text=f"{axis}{sign}", textAlignment="top left", textSize=1.3,
                          disabled="!cnc.idle && cnc.runState !== 'Jog'")
            b[f"xc_jog{name}"] = btn(
                BLUE, icon=f"system-uicons/{icon}.png",
                actions=[act("jog", sign, axis.lower())], **common)
            b[f"xc_smooth{name}"] = btn(
                TEAL, icon=f"system-uicons/{icon}.png",
                actions=[{**act("startSmoothJog", sign, axis.lower()), "modal": True},
                         act("stopSmoothJog", sign, axis.lower(), event="up")],
                **common)
    return b


def buttons():
    gcode_idle = "!cnc.idle"
    b = {
        # --- header (both main screens) -------------------------------------
        "xc_state": btn(NAVY, "{{ cnc.runState }}", textSize=1.5),
        "xc_unitsMm": btn(GREY, "UNITS\nmm\n\ntap = inch", textSize=1.1,
                          actions=[act("gcode", "G20")], disabled=gcode_idle,
                          **{"if": "cnc.modal.units !== 'G20'"}),
        "xc_unitsIn": btn(ORANGE, "UNITS\nINCH\n\ntap = mm", textSize=1.1,
                          actions=[act("gcode", "G21")], disabled=gcode_idle,
                          **{"if": "cnc.modal.units === 'G20'"}),
        "xc_spindleOff": btn(DARK, "ROUTER\nOFF\n\nhold = on", textSize=1.1,
                             actions=[act("gcode", "M3 S30000", event="hold")],
                             disabled="!cnc.idle",
                             **{"if": "cnc.modal.spindle !== 'M3' && cnc.modal.spindle !== 'M4'"}),
        "xc_spindleOn": btn(RED, "ROUTER\nON\n\ntap = off", textSize=1.1,
                            actions=[act("gcode", "M5")], disabled="cnc.running",
                            **{"if": "cnc.modal.spindle === 'M3' || cnc.modal.spindle === 'M4'"}),
        # The move screen opens in hold-to-move mode, in whatever units the
        # machine is in (the UNITS tile there switches them).
        "xc_toMove": btn(BLUE, "MOVE\nZERO\nPROBE\n▶", textSize=1.2,
                         actions=[act("swapScene", "moveSmooth", event="up")]),
        "xc_toDash": btn(GREEN, "◀\nFILES\n& RUN", textSize=1.2, actions=[act("swapScene", "home", event="up")]),

        # --- jog settings ---------------------------------------------------
        "xc_step": btn(TEAL, "Step\n{{ cnc.jogDistance }} {{ cnc.distanceUnit }}", textSize=1.3),
        "xc_stepDown": btn(TEAL, icon="system-uicons/minus.png", actions=[act("jogDistance", "-")]),
        "xc_stepUp": btn(TEAL, icon="system-uicons/plus.png", actions=[act("jogDistance", "+")]),
        "xc_speed": btn(TEAL, "Speed\n{{ cnc.jogSpeed }}\n{{ cnc.distanceUnit }}/min", textSize=1.2),
        "xc_speedDown": btn(TEAL, icon="system-uicons/minus.png", actions=[act("jogSpeed", "-")]),
        "xc_speedUp": btn(TEAL, icon="system-uicons/plus.png", actions=[act("jogSpeed", "+")]),
        "xc_modeStep": btn(GREY, "MODE\nSTEP\n\ntap = hold\nto move", textSize=1.0,
                           actions=[act("swapScene", "moveSmooth", event="up")]),
        "xc_modeSmooth": btn(ORANGE, "MODE\nHOLD TO\nMOVE\n\ntap = step", textSize=1.0,
                             actions=[act("swapScene", "move", event="up")]),

        # --- axis rows (like the CNCjs Axes widget) --------------------------
        **{f"xc_axis{a}": btn(NAVY,
                              f"{a}  {{{{ ui.userFlags.showMachinePos ? cnc.mpos.{a.lower()} : cnc.wpos.{a.lower()} }}}}\n"
                              f"   {{{{ ui.userFlags.showMachinePos ? 'work ' + cnc.wpos.{a.lower()} : 'machine ' + cnc.mpos.{a.lower()} }}}}",
                              columns=2, textAlignment="left", textSize=1.6,
                              actions=[act("toggleUserFlag", "showMachinePos")])
           for a in "XYZ"},
        **{f"xc_goto{a}0": btn(NAVY, f"GO {a}0\n\nhold", textSize=1.2,
                               actions=[act("gcode", f"G90 G0 {a}0", event="hold")], disabled="!cnc.idle")
           for a in "XYZ"},
        # --- registration corner (G59 offset, see MACROS) --------------------
        "xc_toCorner": btn(PINK, "CORNER\n▶", textSize=1.3,
                           actions=[act("navigate", "corner", event="up")]),
        "xc_cornerBack": btn(BLUE, "◀\nBACK", textSize=1.3,
                             actions=[act("backScene", event="up")]),
        "xc_cornerTitle": btn(WHITE, "REGISTRATION CORNER\n"
                                     "kept on the X-Carve (G59 offset)\n"
                                     "machine coordinates: home first",
                              columns=4, textAlignment="left", textSize=1.1),
        # The pendant shows positions as Grbl reports them: mm here ($13=0),
        # whatever the G20/G21 mode.
        **{f"xc_mpos{a}": btn(NAVY, f"machine {a}  {{{{ cnc.mpos.{a.lower()} }}}} mm\n"
                                    f"   work {{{{ cnc.wpos.{a.lower()} }}}} mm",
                              columns=2, textAlignment="left", textSize=1.3)
           for a in "XY"},
        # Hold, then type the corner's machine X / Y. G10 reads it in the
        # current units (G20/G21), so the tile names them.
        **{f"xc_cornerType{a}": btn(GREY, f"TYPE\nCORNER {a}\nmachine, {{{{ cnc.distanceUnit }}}}\nhold",
                                    textSize=1.0,
                                    actions=[act("setUserFlag", "numpad", f"corner{a}", event="hold"),
                                             act("enterWcs", CORNER_ENTRY_ARG.format(a), event="hold")],
                                    disabled=gcode_idle)
           for a in "XY"},
        # Kept for months, so setting it from the bit position takes two
        # steps: hold to arm (the "corner" flag), then hold SAVE in the same
        # cell; a tap cancels.
        "xc_setCorner": btn(GREY, "CORNER\nHERE\n(this X Y)\nhold", textSize=1.1,
                            actions=[act("setUserFlag", "corner", "armed", event="hold")],
                            disabled=gcode_idle, **{"if": "ui.userFlags.corner !== 'armed'"}),
        "xc_saveCorner": btn(RED, "SAVE THIS\nX Y AS\nCORNER?\nhold = yes\ntap = no", textSize=0.95,
                             actions=[act("setUserFlag", "corner", "", event="up"),
                                      act("gcode", MACROS["Pendant: Corner here"], event="hold"),
                                      act("setUserFlag", "corner", "", event="hold")],
                             disabled=gcode_idle, **{"if": "ui.userFlags.corner === 'armed'"}),
        "xc_gotoCornerZero": btn(PINK, "CORNER\n= X0 Y0\n(Z up, go)\nhold", textSize=1.1,
                                 actions=[act("gcode", MACROS["Pendant: Go to corner and zero XY"], event="hold")],
                                 disabled=gcode_idle),
        "xc_gotoCorner": btn(NAVY, "GO TO\nCORNER\n(Z up)\nhold", textSize=1.1,
                             actions=[act("gcode", MACROS["Pendant: Go to corner"], event="hold")],
                             disabled=gcode_idle),

        # --- zero / probe / home --------------------------------------------
        "xc_zeroX": btn(PINK, "ZERO X", textSize=1.3,
                        actions=[act("gcode", "G10 L20 P0 X0")], disabled=gcode_idle),
        "xc_zeroY": btn(PINK, "ZERO Y", textSize=1.3,
                        actions=[act("gcode", "G10 L20 P0 Y0")], disabled=gcode_idle),
        "xc_zeroZ": btn(PINK, "ZERO Z", textSize=1.3,
                        actions=[act("gcode", "G10 L20 P0 Z0")], disabled=gcode_idle),
        "xc_probeZ": btn(GREEN, "PROBE Z\n\nhold", textSize=1.3,
                         actions=[act("gcode", MACROS["Pendant: Probe Z"], event="hold")], disabled=gcode_idle),
        "xc_home": btn(BLUE, "HOME\n\nhold", textSize=1.3,
                       actions=[act("homing", event="hold")], disabled="cnc.running"),
        "xc_safeZ": btn(NAVY, "SAFE Z\n(to top)\n\nhold", textSize=1.2,
                        actions=[act("gcode", MACROS["Pendant: Safe Z"], event="hold")], disabled=gcode_idle),
        "xc_gotoXY0": btn(NAVY, "GO TO\nX0 Y0\n(Z up)\nhold", textSize=1.1,
                          actions=[act("gcode", MACROS["Pendant: Go to XY zero"], event="hold")], disabled=gcode_idle),
        # Tap: next bit size. Hold: type the touch plate thickness (see
        # PLATE_ENTRY_ARG); the "numpad" flag relabels the numpad display.
        **{f"xc_bit{i}": btn(DARK, f"BIT {label}\ntap = next\n\nhold =\nplate in", textSize=1.0,
                             actions=[act("setUserFlag", "bit", BITS[(i + 1) % len(BITS)][0], event="up"),
                                      act("setUserFlag", "numpad", "plate", event="hold"),
                                      act("enterWcs", PLATE_ENTRY_ARG, event="hold")],
                             disabled=gcode_idle, **{"if": bit_if(i)})
           for i, (_, label, _) in enumerate(BITS)},
        # Stock numpad display, relabelled for plate and corner entry
        "numpadValue": btn(NAVY,
                           "{{ ui.userFlags.numpad === 'plate' ? 'Touch plate in'"
                           " : ui.userFlags.numpad === 'cornerX' ? 'Corner machine X ' + cnc.distanceUnit"
                           " : ui.userFlags.numpad === 'cornerY' ? 'Corner machine Y ' + cnc.distanceUnit"
                           " : ui.input.type }}:\n"
                           "{{ ui.input.value }}\n"
                           "{{ ui.userFlags.numpad === 'plate' ? '" + f"{PLATE_MIN_IN}-{PLATE_MAX_IN}, else" + "'"
                           " : (ui.userFlags.numpad === 'cornerX' || ui.userFlags.numpad === 'cornerY') ? '' : 'was:' }}\n"
                           "{{ ui.userFlags.numpad === 'plate' ? '" + f"{PLATE_IN}" + "'"
                           " : (ui.userFlags.numpad === 'cornerX' || ui.userFlags.numpad === 'cornerY') ? '' : ui.input.previous }}"),
        **{f"xc_probe{a}{i}": btn(GREEN, f"PROBE {a}\n{label} bit\n\nhold", textSize=1.1,
                                  actions=[act("gcode", probe_xy_gcode(a, label, dia), event="hold")],
                                  disabled=gcode_idle, **{"if": bit_if(i)})
           for a in "XY" for i, (_, label, dia) in enumerate(BITS)},
        "xc_reset": btn(GREY, "RESET", textSize=1.3,
                        actions=[act("reset")]),
        "xc_fullscreen": btn(DARK, "FULL\nSCREEN", textSize=1.1, actions=[act("fullscreen")], **{"if": "ui.web"}),
        # No pendant action opens a page: the chart's open-camera.js finds this
        # tile by its description (the cell's aria-label) and opens camera.html
        # in a separate tab. Keep the description in step with that script.
        "xc_camera": btn(DARK, "CAMERA\n\u2197", textSize=1.2, description="Open camera", **{"if": "ui.web"}),

        # --- job ------------------------------------------------------------
        "xc_preview": {"type": "gcodePreview", "columns": 2, "rows": 2,
                       "text": "{{ gcode.name }}", "textAlignment": "bottom left",
                       "actions": [act("navigate", "currentGcode", event="up")],
                       "if": "gcode.name"},
        "xc_noFile": btn(NAVY, "G-code preview", columns=2, rows=2, textSize=0.9, **{"if": "!gcode.name"}),
        # The pendant caches the file list after its first fetch, so files
        # added later (e.g. over the SMB share) only appear after a refresh:
        # refresh on every tap. It reopens at the top of the watch folder.
        "xc_load": btn(ORANGE, "LOAD\nFILE", textSize=1.3,
                       actions=[act("refreshWatchFolder", event="up")]),
        "xc_time": btn(NAVY, "Elapsed  {{ cnc.elapsedTimeText }}\nLeft     {{ cnc.remainingTimeText }}",
                       columns=2, textAlignment="left", textSize=1.2,
                       **{"if": "!cnc.idle || cnc.elapsedTime"}),
        "xc_timeIdle": btn(NAVY, "{{ gcode.name ? 'Ready' : '' }}", columns=2, **{"if": "cnc.idle && !cnc.elapsedTime"}),
        "xc_feed": btn(TEAL, "Feed\n{{ cnc.overrides.feed }}%\n(±{{ ui.feedrateInterval }})", textSize=1.2,
                       actions=[act("toggleFeedrateInterval")], disabled="!cnc.connected"),
        "xc_feedDown": btn(TEAL, icon="system-uicons/minus.png", actions=[act("decreaseFeedrate")],
                           disabled="!cnc.connected"),
        "xc_feedUp": btn(TEAL, icon="system-uicons/plus.png", actions=[act("increaseFeedrate")],
                         disabled="!cnc.connected"),
        "xc_feedReset": btn(TEAL, "Feed\n100%", actions=[act("resetFeedrate")], disabled="!cnc.connected"),
        **{f"xc_rapid{p}": btn(GREY, f"Rapids\n{{{{ cnc.overrides.rapid === {p} ? '● ' : '' }}}}{p}%", textSize=1.2,
                                actions=[act("setRapids", str(p))], disabled="!cnc.connected")
           for p in (25, 50, 100)},

        # --- dashboard tiles -------------------------------------------------
        "xc_conn": btn(DARK, "CONTROLLER\nconnected\nGrbl · ttyACM0", textSize=1.0,
                       **{"if": "cnc.connected"}),
        "xc_connecting": btn(ORANGE, "CONTROLLER\nconnecting…", textSize=1.0, **{"if": "cnc.connecting"}),
        "xc_disconnected": btn(RED, "CONTROLLER\nDISCONNECTED\n\ntap = connect", textSize=1.0,
                               actions=[act("connect")], **{"if": "!cnc.connected && !cnc.connecting"}),
        "xc_fileInfo3": btn(WHITE, "{{ gcode.name }}\n"
                                   "W {{ gcode.displayDimensions.width }}  D {{ gcode.displayDimensions.depth }}"
                                   "  H {{ gcode.displayDimensions.height }}",
                            columns=3, textAlignment="left", textSize=1.1,
                            actions=[act("navigate", "currentGcode", event="up")], **{"if": "gcode.name"}),
        "xc_fileNone3": btn(WHITE, "No file loaded\nLoad one here or from CNCjs", columns=3,
                            textAlignment="left", textSize=1.1, **{"if": "!gcode.name"}),
        "xc_runMessage": btn(ORANGE, "{{ cnc.feedPauseText || cnc.pauseText }}", columns=3, textSize=1.1,
                             **{"if": "cnc.paused && (cnc.feedPauseText || cnc.pauseText)"}),
        "xc_runIdle": btn(NAVY, "{{ cnc.running ? 'Running' : (gcode.name ? 'Ready to run' : '') }}",
                          columns=3, textSize=1.1, **{"if": "!(cnc.paused && (cnc.feedPauseText || cnc.pauseText))"}),
        "xc_alarmTile": btn(RED, "ALARM\n{{ cnc.alarmText }}\n\nhold = unlock", textSize=1.0,
                            actions=[act("unlock", event="hold")], **{"if": "cnc.alarm"}),
        "xc_run": btn(GREEN, "▶  RUN   (hold)", textSize=1.6, columns=2,
                      actions=[act("run", event="hold")], disabled="!gcode.gcode || cnc.running",
                      **{"if": "!cnc.paused"}),
        "xc_resume": btn(ORANGE, "▶  RESUME   (hold)", textSize=1.6,
                         columns=2, actions=[act("run", event="hold")], disabled="!gcode.gcode || cnc.running",
                         **{"if": "cnc.paused"}),
        "xc_pause": btn(ORANGE, "❚❚  PAUSE", textSize=1.6, columns=2,
                        actions=[act("pause")], disabled="!cnc.running"),
        "xc_stop": btn(RED, "■  STOP\npause first, then hold", textSize=1.3,
                       columns=2, actions=[act("stop", event="hold")], disabled="!cnc.paused"),
        "xc_clear": btn(GREY, "UNLOAD\nFILE", textSize=1.2,
                        actions=[act("clearGcode", event="up")], disabled="!gcode.gcode || !cnc.idle"),
        "xc_outline": btn(BLUE, "TRACE\nOUTLINE\n\nhold", textSize=1.1,
                          actions=[act("outline", event="hold")], disabled="!gcode.gcode || !cnc.idle"),
    }
    b.update(jog_buttons())
    return b


# Move-screen header: corner screen, bit, state, units, router, hold, back.
# Stacks show the last visible button.
def header(switch):
    return ["xc_toCorner",
            [f"xc_bit{i}" for i in range(len(BITS))],
            ["xc_state", "alarm", "disconnected"],
            ["xc_unitsMm", "xc_unitsIn"],
            ["xc_spindleOff", "xc_spindleOn"],
            ["hold", "unhold", "stopFeed"],
            switch]


# Move / zero / probe screen, in step or hold-to-move flavour. Laid out like
# the CNCjs Axes widget: one row per axis with its position, jog buttons and
# zero / set / go-to buttons; shared controls along the bottom.
def move_scene(kind):
    j = (lambda n: f"xc_{kind}{n}")
    probes = (lambda a: [f"xc_probe{a}{i}" for i in range(len(BITS))])
    smooth = kind == "smooth"
    return {"buttons": [
        header("xc_toDash"),
        ["xc_axisX", None, j("XMinus"), j("XPlus"), "xc_zeroX", probes("X"), "xc_gotoX0"],
        ["xc_axisY", None, j("YMinus"), j("YPlus"), "xc_zeroY", probes("Y"), "xc_gotoY0"],
        ["xc_axisZ", None, j("ZMinus"), j("ZPlus"), "xc_zeroZ", "xc_probeZ", "xc_gotoZ0"],
        ["xc_speedDown" if smooth else "xc_stepDown",
         "xc_speed" if smooth else "xc_step",
         "xc_speedUp" if smooth else "xc_stepUp",
         "xc_modeSmooth" if smooth else "xc_modeStep",
         "xc_safeZ", "xc_gotoXY0", "xc_home"],
    ]}


def scenes():
    return {
        # Dashboard (start screen): status strip; file block (left) and run
        # block (right); overrides along the bottom
        "home": {"buttons": [
            [["xc_conn", "xc_connecting", "xc_disconnected"],
             ["xc_state", "alarm"],
             ["xc_reset", "xc_alarmTile"],
             ["xc_timeIdle", "xc_time"], None,
             ["hold", "unhold", "stopFeed"],
             "xc_toMove"],
            ["xc_load", ["xc_noFile", "xc_preview"], None, ["xc_run", "xc_resume"], None, "xc_pause", None],
            ["xc_clear", None, None, "xc_stop", None, "xc_outline", "xc_camera"],
            [["xc_fileNone3", "xc_fileInfo3"], None, None, ["xc_runIdle", "xc_runMessage"], None, None,
             "xc_fullscreen"],
            ["xc_feed", "xc_feedDown", "xc_feedUp", "xc_feedReset", "xc_rapid25", "xc_rapid50", "xc_rapid100"],
        ]},
        "move": move_scene("jog"),
        "moveSmooth": move_scene("smooth"),
        # Registration corner: set it here or type it, go there at safe Z
        "corner": {"buttons": [
            ["xc_cornerBack", "xc_cornerTitle", None, None, None,
             ["xc_state", "alarm", "disconnected"], ["hold", "unhold", "stopFeed"]],
            ["xc_mposX", None, "xc_cornerTypeX", None, None, None, None],
            ["xc_mposY", None, "xc_cornerTypeY", None, None, None, None],
            [None] * COLUMNS,
            [["xc_setCorner", "xc_saveCorner"], None, None,
             "xc_safeZ", "xc_gotoCorner", "xc_gotoCornerZero", "xc_home"],
        ]},
    }


def ids(cell):
    if cell is None:
        return []
    return cell if isinstance(cell, list) else [cell]


def main():
    stock = json.load(open(sys.argv[1]))
    new_buttons = buttons()
    new_scenes = scenes()
    all_scenes = {**{s: stock["scenes"][s] for s in KEEP_SCENES}, **new_scenes}

    # Buttons used by kept scenes + header stacks pull from stock
    used = set(KEEP_BUTTONS)
    for scene in all_scenes.values():
        for row in scene["buttons"]:
            for cell in row:
                used.update(ids(cell))
    out_buttons = {k: v for k, v in stock["buttons"].items() if k in used}
    unused = sorted(set(new_buttons) - used)
    if unused:
        sys.exit("defined but not used in any scene: " + ", ".join(unused))
    out_buttons.update(new_buttons)

    # Validate: every referenced button exists, scenes fit the grid, and
    # multi-cell buttons only cover empty cells.
    errors = []
    for name, scene in all_scenes.items():
        rows = scene["buttons"]
        if len(rows) > ROWS:
            errors.append(f"{name}: {len(rows)} rows > {ROWS}")
        covered = set()
        for r, row in enumerate(rows):
            if len(row) > COLUMNS:
                errors.append(f"{name} row {r}: {len(row)} columns > {COLUMNS}")
            for c, cell in enumerate(row):
                for bid in ids(cell):
                    if bid not in out_buttons:
                        errors.append(f"{name}: unknown button {bid}")
                if cell is not None and (r, c) in covered:
                    errors.append(f"{name} ({r},{c}): {cell} sits under a multi-cell button")
                for bid in ids(cell):
                    bd = out_buttons.get(bid, {})
                    for dr in range(bd.get("rows", 1)):
                        for dc in range(bd.get("columns", 1)):
                            if (dr, dc) != (0, 0):
                                covered.add((r + dr, c + dc))
                                if c + dc >= COLUMNS or r + dr >= ROWS:
                                    errors.append(f"{name}: {bid} spans off the grid")
    for k, b in out_buttons.items():
        for a in b.get("actions", []):
            if a["action"] in ("navigate", "swapScene", "setScene"):
                target = a["arguments"][0]
                if target not in all_scenes and target != "gcodeList":
                    errors.append(f"{k}: navigates to unknown scene {target}")
    if errors:
        sys.exit("\n".join(errors))

    ui = dict(stock["ui"])
    ui.update({
        "columns": COLUMNS, "rows": ROWS, "textSize": 1,
        # Light theme: pale page, light buttons, dark text. Order matches
        # DARK, GREY, RED, ORANGE, GREEN, BLUE, PINK, TEAL, NAVY above
        # (DARK = plain white card, NAVY = pale info panel).
        "pageColor": "#e9edf2",
        "bgColor": "#e9edf2",
        "textColor": "#14181f",
        "textShadow": False,
        "palette": ["#ffffff", "#cfd6de", "#f26b6b", "#fbbf3c", "#5fd68a",
                    "#8cc3f2", "#f6a6cc", "#7fe0d0", "#dfe7f1"],
        "gcodeColors": {"G0": "#16a34a", "G1": "#2346c8", "G2G3": "#2346c8"},
    })
    config = {
        "cncjs": stock["cncjs"],
        "machine": {"axes": ["x", "y", "z"], "axisSpeeds": {"x": 1, "y": 1, "z": 0.25}},
        "ui": ui,
        "streamdeckUi": stock.get("streamdeckUi", {}),
        "scenes": all_scenes,
        "buttons": dict(sorted(out_buttons.items())),
    }
    if len(sys.argv) > 2 and sys.argv[2] == "--macros":
        json.dump(MACROS, sys.stdout, indent=2)
    else:
        json.dump(config, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
