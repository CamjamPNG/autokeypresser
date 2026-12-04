import hashlib
import json
import math
import os
import platform
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import pyautogui

from .keys import os_modifier

MACRO_MAGIC = b"AKPMACRO"
MACRO_VERSION = 1

# A recorded mouse press held longer than this becomes a hold click; anything
# shorter is the click the recording meant.
CLICK_HOLD_MS = 500

_SPECIAL_KEYS = {
    "Key.space": "space",
    "Key.enter": "enter",
    "Key.tab": "tab",
    "Key.esc": "esc",
    "Key.backspace": "backspace",
    "Key.delete": "delete",
    "Key.insert": "insert",
    "Key.home": "home",
    "Key.end": "end",
    "Key.page_up": "pageup",
    "Key.page_down": "pagedown",
    "Key.up": "up",
    "Key.down": "down",
    "Key.left": "left",
    "Key.right": "right",
    "Key.shift": "shift",
    "Key.shift_r": "shift",
    "Key.ctrl": "ctrl",
    "Key.ctrl_r": "ctrl",
    "Key.alt": "alt",
    "Key.alt_r": "alt",
    "Key.cmd": "command" if platform.system() == "Darwin" else "win",
    "Key.cmd_r": "command" if platform.system() == "Darwin" else "win",
    "Key.caps_lock": "capslock",
    "Key.num_lock": "numlock",
    "Key.scroll_lock": "scrolllock",
    "Key.print_screen": "printscreen",
    "Key.pause": "pause",
    # pyautogui names the context-menu key "apps" and rejects "menu".
    "Key.menu": "apps",
}
for _number in range(1, 21):
    _SPECIAL_KEYS["Key.f%d" % _number] = "f%d" % _number


class MacroFormatError(ValueError):
    """Raised when a file is not a valid AutoKeyPresser macro."""


def key_to_name(key):
    name = _SPECIAL_KEYS.get(str(key))
    if name:
        return name
    char = getattr(key, "char", None)
    return char.lower() if char else None


def _button_to_name(button):
    return str(button).removeprefix("Button.")


class MacroRecorder:
    def __init__(self):
        self.actions = []
        self.recording = False
        self._lock = threading.Lock()
        self._started_at = None
        self._keyboard_listener = None
        self._mouse_listener = None

    def start(self):
        self.stop()
        from pynput import keyboard as pynput_keyboard
        from pynput import mouse as pynput_mouse

        with self._lock:
            self.actions = []
            self._started_at = time.monotonic()
            self.recording = True
        self._keyboard_listener = pynput_keyboard.Listener(
            on_press=self._on_key_press,
            on_release=self._on_key_release,
        )
        self._mouse_listener = pynput_mouse.Listener(
            on_click=self._on_click,
            on_scroll=self._on_scroll,
        )
        self._keyboard_listener.start()
        self._mouse_listener.start()

    def stop(self):
        with self._lock:
            was_recording = self.recording
            self.recording = False
            actions = list(self.actions)
        if self._keyboard_listener:
            self._keyboard_listener.stop()
        if self._mouse_listener:
            self._mouse_listener.stop()
        self._keyboard_listener = None
        self._mouse_listener = None
        if not was_recording:
            return actions

        previous = 0
        for action in actions:
            absolute = action.pop("_time_ms", 0)
            action["delay_ms"] = max(absolute - previous, 0)
            previous = absolute
        return actions

    def _record(self, action):
        with self._lock:
            if not self.recording or self._started_at is None:
                return
            action["_time_ms"] = int((time.monotonic() - self._started_at) * 1000)
            self.actions.append(action)

    def _on_key_press(self, key):
        name = key_to_name(key)
        if name:
            self._record({"type": "key", "action": "press", "key": name})

    def _on_key_release(self, key):
        name = key_to_name(key)
        if name:
            self._record({"type": "key", "action": "release", "key": name})

    def _on_click(self, x, y, button, pressed):
        self._record(
            {
                "type": "mouse",
                "action": "press" if pressed else "release",
                "button": _button_to_name(button),
                "x": int(x),
                "y": int(y),
            }
        )

    def _on_scroll(self, x, y, dx, dy):
        self._record(
            {"type": "scroll", "x": int(x), "y": int(y), "dx": int(dx), "dy": int(dy)}
        )


class MacroPlayer:
    def __init__(self, actions, repeat_count, repeat_until_stopped, on_status):
        self.actions = list(actions)
        self.repeat_count = repeat_count
        self.repeat_until_stopped = repeat_until_stopped
        self.on_status = on_status
        self.count = 0
        self._stop_event = threading.Event()
        self._thread = None

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if self.running:
            return
        self._stop_event.clear()
        self.count = 0
        self._thread = threading.Thread(target=self._run, daemon=True, name="macro-player")
        self._thread.start()

    def stop(self):
        self._stop_event.set()

    def _run(self):
        pyautogui.FAILSAFE = False
        pyautogui.PAUSE = 0
        cycles = 0
        limit = None if self.repeat_until_stopped else max(self.repeat_count, 1)
        try:
            while not self._stop_event.is_set():
                for action in self.actions:
                    if self._stop_event.wait(max(action.get("delay_ms", 0), 0) / 1000):
                        break
                    self._perform(action)
                    self.count += 1
                    self.on_status(("macro_status", self.count))
                cycles += 1
                if limit is not None and cycles >= limit:
                    break
        finally:
            self.on_status(("macro_done", self.count))

    @staticmethod
    def _perform(action):
        action_type = action.get("type")
        if action_type == "key":
            if action.get("action") == "press":
                pyautogui.keyDown(action["key"])
            else:
                pyautogui.keyUp(action["key"])
        elif action_type == "mouse":
            x, y = action.get("x"), action.get("y")
            pyautogui.moveTo(x, y)
            method = pyautogui.mouseDown if action.get("action") == "press" else pyautogui.mouseUp
            method(button=action.get("button", "left"))
        elif action_type == "scroll":
            pyautogui.scroll(action.get("dy", 0), action.get("x"), action.get("y"))


def save_macro(actions, path, name="Shared macro"):
    payload = {
        "format": "AutoKeyPresser Macro",
        "version": MACRO_VERSION,
        "name": name,
        "recorded": datetime.now(timezone.utc).isoformat(),
        "actions": actions,
    }
    data = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
    content = MACRO_MAGIC + bytes([MACRO_VERSION]) + data
    checksum = hashlib.sha256(content).hexdigest().encode("ascii")
    with open(path, "wb") as handle:
        handle.write(content + b"\n" + checksum)


def save_macro_atomic(actions, path, name="Shared macro"):
    """Write a macro so a failed write cannot truncate the file already there.

    The payload is built in memory and written to a temporary file in the
    target's own directory, flushed to disk, and renamed over the target with
    os.replace, which is atomic within one filesystem. A crash or a full disk
    during the write leaves the previous file exactly as it was instead of a
    half-written one that the checksum would reject on the next launch, and the
    flush keeps a power cut from leaving the rename pointing at nothing.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _descriptor, temporary = tempfile.mkstemp(
        dir=str(path.parent), prefix=path.name + ".", suffix=".tmp"
    )
    os.close(_descriptor)
    try:
        save_macro(actions, temporary, name=name)
        # The rename replaces the only other copy, so the new file is flushed
        # first and the directory entry after it: without both, a power cut can
        # leave the target renamed but empty.
        with open(temporary, "r+b") as handle:
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        _sync_directory(path.parent)
    finally:
        # After a successful replace the temporary name is already gone.
        if os.path.exists(temporary):
            try:
                os.unlink(temporary)
            except OSError:
                pass


def _sync_directory(directory):
    """Flush the rename itself. POSIX needs it; Windows cannot do it."""
    if os.name == "nt":
        return
    try:
        descriptor = os.open(str(directory), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        os.close(descriptor)


def load_macro(path):
    with open(path, "rb") as handle:
        raw = handle.read()
    if len(raw) < len(MACRO_MAGIC) + 1 + 1 + 64:
        raise MacroFormatError("The file is too small to be an AutoKeyPresser macro.")
    content, checksum = raw[:-65], raw[-64:]
    if hashlib.sha256(content).hexdigest().encode("ascii") != checksum:
        raise MacroFormatError("Macro checksum mismatch; the file may be corrupt or modified.")
    if not content.startswith(MACRO_MAGIC):
        raise MacroFormatError("This is not an AutoKeyPresser macro file.")
    if content[len(MACRO_MAGIC)] != MACRO_VERSION:
        raise MacroFormatError("This macro version is not supported by this AutoKeyPresser build.")
    try:
        payload = json.loads(content[len(MACRO_MAGIC) + 1 :].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MacroFormatError("The macro payload is invalid.") from exc
    if payload.get("format") != "AutoKeyPresser Macro" or not isinstance(payload.get("actions"), list):
        raise MacroFormatError("This is not an AutoKeyPresser macro file.")
    return payload


# Every field the action card writes, so a converted step edits and runs exactly
# like a hand-built one.
_ACTION_DEFAULTS = {
    "input_type": "mouse",
    "mouse_button": "left",
    "key": "a",
    "text": "",
    "modifiers": [],
    "click_type": "single",
    "use_fixed_position": False,
    "fixed_x": 0,
    "fixed_y": 0,
    "hold_mode": False,
    "hold_duration_seconds": 0.05,
    "randomize_interval": False,
    "random_min_seconds": 0.05,
    "random_max_seconds": 0.15,
}


@dataclass(frozen=True)
class ConversionReport:
    """What a conversion produced, and what the profile cannot express yet."""

    holds: int = 0
    clicks: int = 0
    scroll_events: int = 0
    unclosed_presses: int = 0
    unclosed_clicks: int = 0
    unmatched_releases: int = 0
    unsupported_events: int = 0

    @property
    def steps(self):
        return self.holds + self.clicks

    def summary(self):
        """One line naming the steps built and everything the profile left out."""
        parts = [
            "Converted %s: %s and %s."
            % (
                _count(self.steps, "step"),
                _count(self.holds, "hold"),
                _count(self.clicks, "click"),
            )
        ]
        if self.scroll_events:
            parts.append(
                "%s could not be converted." % _count(self.scroll_events, "scroll event")
            )
        if self.unclosed_presses:
            parts.append(
                "%s with no release %s kept as %s."
                % (
                    _count(self.unclosed_presses, "press", "presses"),
                    "was" if self.unclosed_presses == 1 else "were",
                    "a zero-length hold" if self.unclosed_presses == 1 else "zero-length holds",
                )
            )
        if self.unclosed_clicks:
            parts.append(
                "%s with no release %s kept as %s."
                % (
                    _count(self.unclosed_clicks, "click", "clicks"),
                    "was" if self.unclosed_clicks == 1 else "were",
                    "a single click" if self.unclosed_clicks == 1 else "single clicks",
                )
            )
        if self.unmatched_releases:
            parts.append(
                "%s with no press %s ignored."
                % (
                    _count(self.unmatched_releases, "release"),
                    "was" if self.unmatched_releases == 1 else "were",
                )
            )
        if self.unsupported_events:
            verb = "was" if self.unsupported_events == 1 else "were"
            parts.append(
                "%s %s not recognised and %s ignored."
                % (_count(self.unsupported_events, "event"), verb, verb)
            )
        return " ".join(parts)


def _count(amount, noun, plural=None):
    """`1 hold` and `2 holds`, so a report never reads "1 holds" or "2 presss"."""
    if amount == 1:
        return "%d %s" % (amount, noun)
    return "%d %s" % (amount, plural or noun + "s")


def _milliseconds(raw):
    """A recorded delta in whole milliseconds; unreadable values count as none."""
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return 0
    return int(value) if math.isfinite(value) else 0


def _point(raw):
    """A recorded coordinate as an int, because a dict may hold anything."""
    try:
        return int(raw)
    except (TypeError, ValueError):
        return 0


def _action(**fields):
    action = dict(_ACTION_DEFAULTS)
    action.update(fields)
    return action


def _take_press(held, name):
    """Remove and return the newest press of name, or None when none is held."""
    for index in range(len(held) - 1, -1, -1):
        if held[index][0] == name:
            return held.pop(index)
    return None


def convert_to_steps(events):
    """Fold recorded macro events into editable profile steps and a report.

    Each key press/release pair becomes one hold action with the measured press
    duration, each mouse press/release pair one click at the recorded point, and
    every scroll event is counted instead of emitted because a profile step
    cannot scroll yet. Returns ``(steps, ConversionReport)``.

    Timings come from the ``delay_ms`` deltas MacroRecorder.stop() writes, summed
    into absolute times here: a hold lasts the gap between its two recorded
    events, never a live measurement, so Windows' 15.625 ms monotonic clock
    cannot round it. A step's own ``delay_ms`` is the pause after it, which is
    what the engine waits for, so the recorded rhythm survives; a plain click
    spends no time inside the action, so the gap before the next step is measured
    from its press rather than its release. The pause before the first event is
    not carried, because a profile step has no field for it.

    The edges are defined rather than discovered:

    - a key press with no release (recording stopped mid-press) stays a
      zero-length hold instead of a dropped step or a negative duration, and a
      mouse press with no release stays a single click at its press point;
    - a release with no press is ignored and counted;
    - a press released somewhere else stays a click at the press point, because
      the recorder sees no moves and a drag is not invented;
    - a mouse press held longer than CLICK_HOLD_MS becomes a hold click;
    - a chord such as Ctrl+A becomes its two holds in press order, which the step
      editor can then recombine, because a recorded modifier is not folded into
      the action that used it.
    """
    emitted = []
    holds = clicks = scrolls = unclosed_keys = unclosed_mouse = 0
    unmatched = unsupported = 0
    elapsed = 0
    presses = 0
    held_keys = []
    held_mouse = None

    def emit(step, start_ms, end_ms, order):
        emitted.append((start_ms, order, end_ms, step))

    for event in events:
        if not isinstance(event, dict):
            unsupported += 1
            continue
        elapsed += max(_milliseconds(event.get("delay_ms")), 0)
        kind = event.get("type")
        action = event.get("action")
        if kind == "key":
            name = event.get("key")
            if not isinstance(name, str) or not name:
                unsupported += 1
            elif action == "press":
                held_keys.append((name, elapsed, presses))
                presses += 1
            elif action == "release":
                pressed = _take_press(held_keys, name)
                if pressed is None:
                    unmatched += 1
                    continue
                emit(
                    _action(
                        input_type="keyboard",
                        key=name,
                        hold_mode=True,
                        hold_duration_seconds=(elapsed - pressed[1]) / 1000.0,
                    ),
                    pressed[1],
                    elapsed,
                    pressed[2],
                )
                holds += 1
            else:
                unsupported += 1
        elif kind == "mouse":
            button = str(event.get("button") or "left")
            point = (_point(event.get("x")), _point(event.get("y")))
            if action == "press":
                if held_mouse is not None:
                    # A second press with no release in between: the older press
                    # closes as a click at its own point and is reported.
                    emit(
                        _mouse_click(held_mouse, 0),
                        held_mouse["at"],
                        held_mouse["at"],
                        held_mouse["order"],
                    )
                    clicks += 1
                    unclosed_mouse += 1
                held_mouse = {
                    "button": button,
                    "x": point[0],
                    "y": point[1],
                    "at": elapsed,
                    "order": presses,
                }
                presses += 1
            elif action == "release":
                if held_mouse is None or held_mouse["button"] != button:
                    unmatched += 1
                    continue
                pressed = held_mouse
                held_mouse = None
                step = _mouse_click(pressed, elapsed - pressed["at"])
                # A plain click costs the engine no time at all, so the gap before
                # the next step is measured from the press; a hold click spends
                # its duration inside the action, so its gap starts at the release.
                settled = elapsed if step["hold_mode"] else pressed["at"]
                emit(step, pressed["at"], settled, pressed["order"])
                clicks += 1
            else:
                unsupported += 1
        elif kind == "scroll":
            scrolls += 1
        else:
            unsupported += 1

    for name, pressed_at, order in held_keys:
        emit(
            _action(input_type="keyboard", key=name, hold_mode=True, hold_duration_seconds=0.0),
            pressed_at,
            pressed_at,
            order,
        )
        holds += 1
        unclosed_keys += 1
    if held_mouse is not None:
        emit(
            _mouse_click(held_mouse, 0),
            held_mouse["at"],
            held_mouse["at"],
            held_mouse["order"],
        )
        clicks += 1
        unclosed_mouse += 1

    # A chord closes in release order - Ctrl held around A releases A first -
    # but the recording reads in press order, so the steps are ordered by the
    # press that opened them and the slower key is not pushed behind the faster
    # one, even when both presses landed in the same millisecond.
    emitted.sort(key=lambda item: (item[0], item[1]))
    steps = [step for _start, _order, _end, step in emitted]
    for index, (_start, _order, end, step) in enumerate(emitted[:-1]):
        step["delay_ms"] = max(emitted[index + 1][0] - end, 0)

    report = ConversionReport(
        holds=holds,
        clicks=clicks,
        scroll_events=scrolls,
        unclosed_presses=unclosed_keys,
        unclosed_clicks=unclosed_mouse,
        unmatched_releases=unmatched,
        unsupported_events=unsupported,
    )
    return steps, report


def _mouse_click(pressed, duration_ms):
    """A fixed-point click at a recorded press, held when it lasted."""
    step = _action(
        mouse_button=pressed["button"],
        use_fixed_position=True,
        fixed_x=pressed["x"],
        fixed_y=pressed["y"],
    )
    if duration_ms > CLICK_HOLD_MS:
        step["hold_mode"] = True
        step["hold_duration_seconds"] = duration_ms / 1000.0
    return step
