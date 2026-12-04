import json
from pathlib import Path

CONFIG_DIR = Path.home() / ".autokeypresser"
CONFIG_FILE = CONFIG_DIR / "config.json"
LEGACY_CONFIG_FILE = Path.home() / ".op_auto_clicker" / "config.json"

# Where the take from the last recording waits for the next launch. The leading
# dot keeps it out of a picker's listing on Linux and macOS - not on Windows,
# where the dialog shows dot files - so the macro studio's own path check, which
# is case-folded, is what stops a Save from landing on the draft anywhere.
MACRO_DRAFT_NAME = ".recording-draft.akp"


def macro_draft_path():
    """The draft macro's path, read from CONFIG_DIR when it is asked for.

    Reading the directory at call time lets a caller point CONFIG_DIR elsewhere
    - a test's temporary folder - and have the draft follow it.
    """
    return CONFIG_DIR / MACRO_DRAFT_NAME


DEFAULTS = {
    "input_type": "mouse",
    "mouse_button": "left",
    "key": "a",
    "text": "",
    "modifiers": [],
    "click_type": "single",
    "repeat_until_stopped": True,
    "repeat_count": 1,
    "hours": "0",
    "mins": "0",
    "secs": "0",
    "ms": "100",
    "use_fixed_position": False,
    "x": "0",
    "y": "0",
    "drag": {},
    "hold_mode": False,
    "hold_duration_ms": "50",
    "randomize_interval": False,
    "random_min_ms": "50",
    "random_max_ms": "150",
    "start_delay_s": "0",
    "stop_after_min": "0",
    "hotkey_mod": "None",
    "hotkey_key": "F6",
    "theme": "Aurora",
}


def load_config():
    data = dict(DEFAULTS)
    try:
        path = CONFIG_FILE if CONFIG_FILE.exists() else LEGACY_CONFIG_FILE
        with open(path, encoding="utf-8") as fh:
            saved = json.load(fh)
        data.update({key: saved[key] for key in data if key in saved})
    except (OSError, ValueError):
        pass
    return data


def save_config(config):
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        with open(CONFIG_FILE, "w", encoding="utf-8") as fh:
            json.dump(config, fh, indent=2)
    except OSError:
        pass
