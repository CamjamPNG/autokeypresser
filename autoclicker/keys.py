import sys

MODIFIERS = ["Ctrl", "Shift", "Alt", "Win/Cmd"]


def os_modifier(display_name):
    if sys.platform == "darwin" and display_name == "Win/Cmd":
        return "command"
    return display_name.lower().split("/")[0].strip()


def _build_map():
    mapping = []
    for c in "abcdefghijklmnopqrstuvwxyz":
        mapping.append((c.upper(), c))
    for d in "0123456789":
        mapping.append((d, d))
    for i in range(1, 21):
        mapping.append((f"F{i}", f"f{i}"))
    mapping.extend(
        [
            ("Space", "space"),
            ("Enter", "enter"),
            ("Tab", "tab"),
            ("Esc", "esc"),
            ("Backspace", "backspace"),
            ("Delete", "delete"),
            ("Insert", "insert"),
            ("Home", "home"),
            ("End", "end"),
            ("Page Up", "pageup"),
            ("Page Down", "pagedown"),
            ("Up", "up"),
            ("Down", "down"),
            ("Left", "left"),
            ("Right", "right"),
            ("Print Screen", "printscreen"),
            ("Scroll Lock", "scrolllock"),
            ("Pause", "pause"),
            ("Num Lock", "numlock"),
            ("Caps Lock", "capslock"),
            # pyautogui names the context-menu key "apps" and rejects "menu".
            ("Menu", "apps"),
            # The modifiers the recorder stores are keys in their own right, so
            # the card can name one that arrives on its own.
            ("Ctrl", "ctrl"),
            ("Shift", "shift"),
            ("Alt", "alt"),
            ("Win/Cmd", os_modifier("Win/Cmd")),
        ]
    )
    return mapping


KEY_MAP = _build_map()
DISPLAY_KEYS = [display for display, _ in KEY_MAP]
DISPLAY_TO_KEY = dict(KEY_MAP)
KEY_TO_DISPLAY = {key: display for display, key in KEY_MAP}
# The modifier names the card's four checkboxes send, which is not every name
# pyautogui understands: "command" is a macOS name, "win" a Windows one.
CARD_MODIFIERS = frozenset(os_modifier(name) for name in MODIFIERS)


def display_to_key(display_name):
    return DISPLAY_TO_KEY.get(display_name, display_name.lower())


def key_display(key):
    """The card's name for a pyautogui key, or None when the card has no field for it."""
    return KEY_TO_DISPLAY.get(key)


def modifier_fits_card(name):
    """True when the card's modifier checkboxes can express this pyautogui name."""
    return name in CARD_MODIFIERS
