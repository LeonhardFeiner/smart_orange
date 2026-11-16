# EB7000 Modbus protocol — findings

Measured against the live controller (Modbus TCP 502, this install at 192.168.0.19) on
2026-09-07, plus the web UI's own JavaScript (`web_ui_dump/`, e.g. `gui_hk.js`).

## Function codes

The controller implements standard **0x03, 0x04, 0x06, 0x10** and the proprietary
**0x4A** (live read), **0x4C** (write mode / Urlaub), **0x51 / 0x52** (schedule read / write).
0x41–0x49 and 0x4B return illegal-function exceptions.

## FC 0x4A — live values (the only way to get them)

- Request: `unit + 4A + objectAddr`, no count. Only the exact object selector works; any other
  address returns an exception. It is a per-object snapshot, **not** offset-addressable.
- Objects: unit 0x50 → hk1 `0x2800`, hk2 `0x3000`, fwe `0x3800`, sk `0x4000`, wq `0x4800`,
  sp `0x5000`, wpint `0xB800`, wpsiem `0xC000`; EB1000 unit 17 (0x11) → hk3 `0x2000`.
- Reply: fixed 20 bytes / 10 words. word0 = status bits, word1 = mode, word3–5 = temperatures
  (/10), word6 = demand.
- Flow/return temperatures, current mode, demand and pause exist at **no** standard register
  (full address space of units 17 and 80 scanned, zero hits).

## FC 0x03 / 0x04 — configuration block, not live values

At the same object addresses, FC03 and FC04 return the same, **different** bank: the
configuration block (name string, version, heating curves, setpoints, limits), readable to about
word 64 for hk1/hk2/fwe and `0x2000–0x203F` for the EB1000. This is the FEATURE-06 data
(`extract_hk_settings()` offsets 15/20/21/59, `extract_fwe_settings()` offsets 9/10/51/52,
confirmed against panel photos). The rest of the block is still unmapped.

Consequences:

- HA's native `modbus:` integration **cannot** replace the bridge for live values or mode control.
- `core.py`'s `use_standard_modbus=True` path is broken: it reads the configuration block and
  interprets those words as live values.

## FC 0x4C — writes (production path)

Byte-for-byte what the web UI sends. Separate address space from the FC03 holding registers (the
web UI reads the name via FC03 @ `0x2000` and writes the mode via FC4C @ `0x2000` in one session).

| Write | Payload at objectAddr |
|-------|-----------------------|
| HK mode | `00 02 04 00 0M 00 00` |
| HK Urlaub | `00 02 04 00 03 <days:2>` |
| FWE mode | `00 01 02 00 0M` |

Verified with a no-op write on hk3 (`set_hk_mode(3, 2)` → ACK, mode, config block and name
unchanged). A real mode change (2→0→2) has not been verified on the wire yet.

`set_hk_mode_std()` / `set_fwe_mode_std()` (FC06/16 to register block+1) are **wrong**: register
`0x2001` in the FC03 map is the second word of the circuit's name string, so they would corrupt
the name and not change the mode. There is no standard-FC way to set the mode. They are only
wired as an Urlaub fallback in `mqtt_bridge.py` that never fires; delete them.

## This install

AK reports `wp_exist=0`, `eb1000_count=1` (type HK → hk3). Present objects: fwe, hk1, hk2, hk3,
sp, wq. **No heat pump.**

## Why keep the container + MQTT

It fits the Pi's Portainer/git stack pattern, mosquitto is core infrastructure anyway, and MQTT
discovery decouples the entities from HA restarts. A HA custom component would drop the MQTT hop
but costs more maintenance than it's worth for one device.
