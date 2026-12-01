import copy
import json
import math
from pathlib import Path

from .keys import key_display, modifier_fits_card

PROFILE_DIR = Path.home() / ".autokeypresser"
PROFILE_FILE = PROFILE_DIR / "profiles.json"

DELAY_FIELD = "delay_ms"
HOTKEY_FIELD = "hotkey"
# A drag rides on a mouse step as this one key, so a build that does not know it
# reads the step as the click it already was.
DRAG_FIELD = "drag"
DRAG_DEFAULT_MS = 400
DRAG_MAX_MS = 60000


def load_profiles():
    try:
        with open(PROFILE_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_profiles(profiles):
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    with open(PROFILE_FILE, "w", encoding="utf-8") as fh:
        json.dump(profiles, fh, indent=2)


def move_step(actions, index, offset):
    """Return a copy of actions with one step shifted by offset.

    An index outside the list, or a move that would leave it, returns the order
    unchanged instead of wrapping a step to the other end.
    """
    steps = list(actions)
    if not 0 <= index < len(steps):
        return steps
    target = index + offset
    if not 0 <= target < len(steps):
        return steps
    steps.insert(target, steps.pop(index))
    return steps


def remove_step(actions, index):
    """Return a copy of actions without the step at index."""
    steps = list(actions)
    if not 0 <= index < len(steps):
        return steps
    del steps[index]
    return steps


def replace_step(actions, index, action):
    """Return a copy of actions with the step at index swapped for action."""
    steps = list(actions)
    if not 0 <= index < len(steps):
        return steps
    steps[index] = action
    return steps


def step_delay_seconds(action):
    """Return the step's own delay in seconds, or None for the global interval.

    An action without the field, or with a value this build cannot read, falls
    back to the global interval instead of failing, so a file written by hand or
    by a newer build still runs.
    """
    raw = (
        action.get(DELAY_FIELD)
        if isinstance(action, dict)
        else getattr(action, DELAY_FIELD, None)
    )
    if raw is None or raw == "":
        return None
    try:
        milliseconds = float(raw)
    except (TypeError, ValueError):
        return None
    # inf would reach threading.Event.wait and raise OverflowError mid-run, so a
    # value that is not a finite number is as unreadable as "soon".
    if not math.isfinite(milliseconds) or milliseconds < 0:
        return None
    return milliseconds / 1000.0


def with_step_delay(actions, index, milliseconds):
    """Return a copy of actions with one step's own delay set, or cleared when None.

    The copy keeps the working list apart from the stored snapshot, so staging a
    delay never changes what unsaved_changes() compares against.
    """
    steps = copy.deepcopy(list(actions))
    if not 0 <= index < len(steps):
        return steps
    if milliseconds is None:
        steps[index].pop(DELAY_FIELD, None)
    else:
        steps[index][DELAY_FIELD] = int(milliseconds)
    return steps


def drag_spec(action):
    """The drag a step carries as (to_x, to_y, seconds), or None for a plain press.

    A step without the key, or with a payload this build cannot read, is the
    click it was before: the start point comes from the step's own fixed
    position, so an unreadable payload never turns into a drag across the screen.
    """
    raw = (
        action.get(DRAG_FIELD)
        if isinstance(action, dict)
        else getattr(action, DRAG_FIELD, None)
    )
    if not isinstance(raw, dict):
        return None
    try:
        to_x = int(raw["to_x"])
        to_y = int(raw["to_y"])
        milliseconds = float(raw.get("duration_ms", DRAG_DEFAULT_MS))
    except (KeyError, TypeError, ValueError):
        return None
    if not math.isfinite(milliseconds):
        return None
    # A negative travel cannot be honoured and an absurd one would hold the
    # button down for minutes, so the payload is clamped to what a drag can mean.
    milliseconds = min(max(milliseconds, 0.0), DRAG_MAX_MS)
    return (to_x, to_y, milliseconds / 1000.0)


def action_fits_card(action):
    """True when the action card can name this action's key and every modifier.

    A single-step profile is loaded into the card and run from what the card
    collects, and the card falls back to its own defaults for anything it cannot
    name - a keyboard step whose key it has no entry for would send "A" instead,
    and a modifier it has no checkbox for would be dropped. Such a step stays
    queued, so the engine receives what the profile stores. A drag needs the same
    care: the card always presses at a fixed point and can only express a travel
    it can put in its field, so any other drag stays queued too.
    """
    if not isinstance(action, dict):
        return True
    if action.get("input_type") == "keyboard":
        if key_display(action.get("key")) is None:
            return False
        return all(modifier_fits_card(name) for name in action.get("modifiers") or [])
    if action.get("input_type", "mouse") != "mouse":
        return True
    spec = drag_spec(action)
    if spec is None:
        return True
    stored = (action.get(DRAG_FIELD) or {}).get("duration_ms", DRAG_DEFAULT_MS)
    return (
        bool(action.get("use_fixed_position"))
        and action.get("mouse_button", "left") in ("left", "right", "middle")
        # The card's own field, not drag_spec's clamp: a travel it cannot hold is
        # a step it cannot run, and saying otherwise lets it fail at Start.
        and 1 <= round(float(stored)) <= DRAG_MAX_MS
    )


def sequence_actions(actions):
    """The queued steps a run needs, or an empty list for one plain step.

    A single step that carries its own delay stays in the queue, because the
    delay lives on the step and the action card has no field of its own. So does
    a step the card cannot name, which would otherwise run as the card's default.
    """
    steps = list(actions)
    if len(steps) > 1:
        return copy.deepcopy(steps)
    if steps and (
        step_delay_seconds(steps[0]) is not None or not action_fits_card(steps[0])
    ):
        return copy.deepcopy(steps)
    return []


def with_steps(profiles, name, actions):
    """Return a copy of profiles where name holds exactly actions as its steps.

    Only the "actions" key is replaced, so a profile keeps any other fields it
    already stores and the profile JSON shape stays what it was.
    """
    updated = dict(profiles)
    profile = dict(updated.get(name) or {})
    profile["actions"] = copy.deepcopy(list(actions))
    updated[name] = profile
    return updated


def unique_profile_name(profiles, base):
    """A name no profile holds yet, so a new one is never written over an old one.

    The first free name is the base itself, then "base (2)", "base (3)", and so
    on, which reads as a new profile instead of a silent replacement.
    """
    name = (base or "").strip() or "Converted macro"
    if name not in profiles:
        return name
    suffix = 2
    while "%s (%d)" % (name, suffix) in profiles:
        suffix += 1
    return "%s (%d)" % (name, suffix)


def stored_hotkey(profile):
    """The hotkey a profile stores, or None when it stores none.

    Anything that is not a non-blank string is handed back untouched, so a
    hand-edited file gets told that value is unusable instead of being read as
    "this profile has no hotkey".
    """
    if not isinstance(profile, dict):
        return None
    raw = profile.get(HOTKEY_FIELD)
    if isinstance(raw, str):
        return raw.strip() or None
    return raw


def with_hotkey(profiles, name, hotkey):
    """Return a copy of profiles where name stores hotkey, or none when it is blank.

    Only that one profile's hotkey changes, so its steps and every other profile
    stay what they were.
    """
    updated = dict(profiles)
    profile = dict(updated.get(name) or {})
    if isinstance(hotkey, str) and hotkey.strip():
        profile[HOTKEY_FIELD] = hotkey.strip()
    else:
        profile.pop(HOTKEY_FIELD, None)
    updated[name] = profile
    return updated
