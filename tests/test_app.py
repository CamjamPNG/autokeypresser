import json
import pathlib
import re
import shutil
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import ttk
import unittest
from unittest import mock

from autoclicker import app as app_module
from autoclicker import config as config_module
from autoclicker import keys
from autoclicker import macro as macro_module
from autoclicker import preflight
from autoclicker import profiles as profiles_module
from autoclicker import themes as themes_module
from autoclicker import updater
from autoclicker.app import (
    APP_NAME,
    InvalidHotkey,
    InvalidSettings,
    build_hotkey,
    checked_delay,
    checked_drag,
    checked_step_delay,
    checked_stop_after,
    checked_text,
    describe_duration,
    describe_step,
    hotkey_label,
    input_type_for,
    mode_for,
    parse_hotkey,
    parse_profile_hotkey,
    profile_hotkey_plan,
    run_progress,
    running_status,
    settings_to_action,
)
from autoclicker.engine import PressSettings


class KeyMappingTests(unittest.TestCase):
    def test_the_recorder_modifiers_and_high_function_keys_are_named(self):
        named = [
            ("Ctrl", "ctrl"),
            ("Shift", "shift"),
            ("Alt", "alt"),
            ("F13", "f13"),
            ("F20", "f20"),
        ]
        for display, key in named:
            self.assertEqual(keys.display_to_key(display), key)
            self.assertEqual(keys.key_display(key), display)
        self.assertEqual(keys.display_to_key("Win/Cmd"), keys.os_modifier("Win/Cmd"))

    def test_the_context_menu_key_is_the_name_pyautogui_accepts(self):
        import pyautogui

        self.assertEqual(keys.display_to_key("Menu"), "apps")
        self.assertIn(keys.display_to_key("Menu"), pyautogui.KEYBOARD_KEYS)

    def test_letters_and_digits(self):
        self.assertEqual(keys.display_to_key("A"), "a")
        self.assertEqual(keys.display_to_key("5"), "5")

    def test_function_keys(self):
        self.assertEqual(keys.display_to_key("F12"), "f12")

    def test_special_keys(self):
        self.assertEqual(keys.display_to_key("Space"), "space")
        self.assertEqual(keys.display_to_key("Page Up"), "pageup")
        self.assertEqual(keys.display_to_key("Print Screen"), "printscreen")

    def test_unknown_falls_back(self):
        self.assertEqual(keys.display_to_key("Nope"), "nope")

    def test_modifier_os_names(self):
        self.assertEqual(keys.os_modifier("Ctrl"), "ctrl")
        self.assertIn(keys.os_modifier("Win/Cmd"), ("win", "command"))


class HotkeyBuilderTests(unittest.TestCase):
    def test_plain_f_key(self):
        self.assertEqual(build_hotkey("None", "F6"), "<f6>")

    def test_two_digit_f_key(self):
        self.assertEqual(build_hotkey("None", "F12"), "<f12>")

    def test_special_key(self):
        self.assertEqual(build_hotkey("None", "Page Up"), "<page_up>")

    def test_letter(self):
        self.assertEqual(build_hotkey("None", "H"), "h")

    def test_with_modifier(self):
        self.assertEqual(build_hotkey("Ctrl", "F6"), "<ctrl>+<f6>")

    def test_with_multiple_modifiers(self):
        self.assertEqual(build_hotkey("Ctrl+Alt", "H"), "<ctrl>+<alt>+h")


class SettingsTests(unittest.TestCase):
    def test_defaults(self):
        s = PressSettings()
        self.assertTrue(s.repeat_until_stopped)
        self.assertEqual(s.mouse_button, "left")
        self.assertEqual(s.interval_seconds, 0.1)


class TextValidationTests(unittest.TestCase):
    def test_rejects_empty_string(self):
        with self.assertRaises(InvalidSettings):
            checked_text("")

    def test_rejects_whitespace_only(self):
        with self.assertRaises(InvalidSettings):
            checked_text("   ")

    def test_rejects_control_characters(self):
        for raw in ("two\nlines", "tab\there", "bell\a"):
            with self.assertRaises(InvalidSettings):
                checked_text(raw)

    def test_rejects_non_ascii(self):
        for raw in ("caf\u00e9", "smart \u201cquotes\u201d", "\U0001f600"):
            with self.assertRaises(InvalidSettings):
                checked_text(raw)

    def test_keeps_punctuation_and_spacing(self):
        raw = "  Hello, world! 100% + (yes) = done?  "
        self.assertEqual(checked_text(raw), raw)


class TextActionTests(unittest.TestCase):
    def test_mode_labels_map_to_input_types(self):
        self.assertEqual(input_type_for("Text"), "text")
        self.assertEqual(mode_for("text"), "Text")
        self.assertEqual(mode_for("keyboard"), "Keyboard")
        self.assertEqual(mode_for("mouse"), "Mouse")

    def test_unknown_input_type_falls_back_to_mouse(self):
        self.assertEqual(mode_for("touch"), "Mouse")
        self.assertEqual(input_type_for("Pen"), "mouse")

    def test_settings_to_action_keeps_text(self):
        action = settings_to_action(PressSettings(input_type="text", text="npm run build"))
        self.assertEqual(action["input_type"], "text")
        self.assertEqual(action["text"], "npm run build")

    def test_settings_to_action_keeps_legacy_fields(self):
        action = settings_to_action(
            PressSettings(input_type="keyboard", key="c", modifiers=["ctrl"], click_type="double")
        )
        self.assertEqual(action["input_type"], "keyboard")
        self.assertEqual(action["key"], "c")
        self.assertEqual(action["modifiers"], ["ctrl"])
        self.assertEqual(action["click_type"], "double")
        self.assertEqual(action["text"], "")


class ProfileStepHelperTests(unittest.TestCase):
    """The step list keeps its order in pure list arithmetic, with no Tk involved."""

    def steps(self):
        return [{"input_type": "keyboard", "key": key} for key in ("a", "b", "c")]

    def keys(self, steps):
        return [step["key"] for step in steps]

    def test_a_key_the_card_cannot_name_does_not_fit_it(self):
        named = settings_to_action(PressSettings(input_type="keyboard", key="ctrl"))
        unnamed = settings_to_action(PressSettings(input_type="keyboard", key="media_play"))

        self.assertTrue(profiles_module.action_fits_card(named))
        self.assertFalse(profiles_module.action_fits_card(unnamed))
        self.assertEqual(profiles_module.sequence_actions([unnamed]), [unnamed])

    def test_a_modifier_the_card_has_no_checkbox_for_does_not_fit_it(self):
        stranger = "command" if keys.os_modifier("Win/Cmd") == "win" else "win"
        known = settings_to_action(
            PressSettings(input_type="keyboard", key="a", modifiers=[keys.os_modifier("Ctrl")])
        )
        unknown = settings_to_action(
            PressSettings(input_type="keyboard", key="a", modifiers=[stranger])
        )

        self.assertTrue(profiles_module.action_fits_card(known))
        self.assertFalse(profiles_module.action_fits_card(unknown))
        self.assertEqual(profiles_module.sequence_actions([unknown]), [unknown])

    def test_a_mouse_step_always_fits_the_card(self):
        self.assertTrue(
            profiles_module.action_fits_card(
                settings_to_action(PressSettings(input_type="mouse", key="nonsense"))
            )
        )

    def test_move_swaps_neighbours_and_leaves_the_input_alone(self):
        steps = self.steps()

        self.assertEqual(self.keys(profiles_module.move_step(steps, 1, -1)), ["b", "a", "c"])
        self.assertEqual(self.keys(profiles_module.move_step(steps, 1, 1)), ["a", "c", "b"])
        self.assertEqual(self.keys(steps), ["a", "b", "c"])

    def test_moving_beyond_either_end_does_nothing(self):
        steps = self.steps()

        for index, offset in ((0, -1), (2, 1), (3, -1), (-1, 1)):
            self.assertEqual(profiles_module.move_step(steps, index, offset), steps)

    def test_remove_drops_only_the_named_step(self):
        steps = self.steps()

        self.assertEqual(self.keys(profiles_module.remove_step(steps, 1)), ["a", "c"])
        self.assertEqual(self.keys(profiles_module.remove_step(steps, 9)), ["a", "b", "c"])
        self.assertEqual(self.keys(steps), ["a", "b", "c"])

    def test_removing_the_only_step_leaves_an_empty_list(self):
        self.assertEqual(profiles_module.remove_step(self.steps()[:1], 0), [])

    def test_replace_swaps_in_the_new_step_and_keeps_the_rest(self):
        new = {"input_type": "text", "text": "hello"}

        replaced = profiles_module.replace_step(self.steps(), 2, new)

        self.assertEqual(replaced[2], new)
        self.assertEqual(self.keys(replaced[:2]), ["a", "b"])
        self.assertEqual(self.keys(profiles_module.replace_step(self.steps(), 5, new)), ["a", "b", "c"])

    def test_with_steps_keeps_the_other_profile_fields(self):
        profiles = {"Sequence": {"actions": [{"input_type": "keyboard", "key": "a"}], "note": "keep"}}

        updated = profiles_module.with_steps(
            profiles, "Sequence", [{"input_type": "keyboard", "key": "b"}]
        )

        self.assertEqual(updated["Sequence"]["note"], "keep")
        self.assertEqual(self.keys(updated["Sequence"]["actions"]), ["b"])
        self.assertEqual(self.keys(profiles["Sequence"]["actions"]), ["a"])

    def test_with_steps_does_not_share_step_dicts_with_the_caller(self):
        steps = [{"input_type": "keyboard", "key": "a"}]

        updated = profiles_module.with_steps({}, "Sequence", steps)
        updated["Sequence"]["actions"][0]["key"] = "z"

        self.assertEqual(steps[0]["key"], "a")

    def test_an_action_without_a_delay_has_no_delay_seconds(self):
        step = {"input_type": "keyboard", "key": "a"}

        self.assertIsNone(profiles_module.step_delay_seconds(step))
        self.assertIsNone(profiles_module.step_delay_seconds({"delay_ms": None}))
        self.assertIsNone(profiles_module.step_delay_seconds({"delay_ms": ""}))

    def test_a_step_delay_reads_as_seconds(self):
        self.assertEqual(profiles_module.step_delay_seconds({"delay_ms": 2000}), 2.0)
        self.assertEqual(profiles_module.step_delay_seconds({"delay_ms": 250}), 0.25)
        self.assertEqual(profiles_module.step_delay_seconds({"delay_ms": 0}), 0.0)

    def test_an_unreadable_delay_falls_back_to_the_global_interval(self):
        for raw in ("soon", -5, "nan", [2000], float("inf"), "1e400", float("-inf")):
            self.assertIsNone(profiles_module.step_delay_seconds({"delay_ms": raw}))

    def test_with_step_delay_copies_instead_of_mutating_the_caller(self):
        steps = [{"input_type": "keyboard", "key": "a"}]

        updated = profiles_module.with_step_delay(steps, 0, 2000)

        self.assertEqual(updated[0]["delay_ms"], 2000)
        self.assertEqual(steps[0], {"input_type": "keyboard", "key": "a"})

    def test_with_step_delay_clears_the_field_for_None(self):
        steps = [{"input_type": "keyboard", "key": "a", "delay_ms": 2000}]

        self.assertEqual(profiles_module.with_step_delay(steps, 0, None), [{"input_type": "keyboard", "key": "a"}])
        self.assertEqual(steps[0]["delay_ms"], 2000)

    def test_sequence_needs_the_queue_for_several_steps_or_a_step_delay(self):
        plain = [{"input_type": "keyboard", "key": "a"}]
        delayed = [{"input_type": "keyboard", "key": "a", "delay_ms": 2000}]

        self.assertEqual(profiles_module.sequence_actions([]), [])
        self.assertEqual(profiles_module.sequence_actions(plain), [])
        self.assertEqual(profiles_module.sequence_actions(delayed), delayed)
        self.assertEqual(profiles_module.sequence_actions(plain * 2), plain * 2)


class ProfileStepPersistenceTests(unittest.TestCase):
    """What the step editor writes to disk, checked against the file itself."""

    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        patcher = mock.patch.multiple(
            profiles_module,
            PROFILE_DIR=self.directory,
            PROFILE_FILE=self.directory / "profiles.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def action(self, key):
        return settings_to_action(PressSettings(input_type="keyboard", key=key))

    def seed(self):
        profiles_module.save_profiles(
            {"Sequence": {"actions": [self.action("a"), self.action("b"), self.action("c")]}}
        )

    def stored_keys(self):
        return [step["key"] for step in profiles_module.load_profiles()["Sequence"]["actions"]]

    def test_the_helpers_keep_step_order_through_a_save(self):
        self.seed()

        steps = profiles_module.load_profiles()["Sequence"]["actions"]
        reordered = profiles_module.move_step(profiles_module.move_step(steps, 2, -1), 0, 1)
        profiles_module.save_profiles(
            profiles_module.with_steps(profiles_module.load_profiles(), "Sequence", reordered)
        )

        self.assertEqual(self.stored_keys(), ["c", "a", "b"])

    def test_a_removed_step_is_gone_from_disk_after_save(self):
        self.seed()

        steps = profiles_module.remove_step(
            profiles_module.load_profiles()["Sequence"]["actions"], 1
        )
        profiles_module.save_profiles(
            profiles_module.with_steps(profiles_module.load_profiles(), "Sequence", steps)
        )

        self.assertEqual(self.stored_keys(), ["a", "c"])

    def test_replacing_a_step_persists_the_new_action(self):
        self.seed()
        replacement = settings_to_action(PressSettings(input_type="text", text="hello"))

        steps = profiles_module.replace_step(
            profiles_module.load_profiles()["Sequence"]["actions"], 0, replacement
        )
        profiles_module.save_profiles(
            profiles_module.with_steps(profiles_module.load_profiles(), "Sequence", steps)
        )

        stored = profiles_module.load_profiles()["Sequence"]["actions"]
        self.assertEqual(stored[0], replacement)
        self.assertEqual(stored[1]["key"], "b")


class ProfileHotkeyFieldTests(unittest.TestCase):
    """The stored hotkey is one optional field on the profile that owns it."""

    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        patcher = mock.patch.multiple(
            profiles_module,
            PROFILE_DIR=self.directory,
            PROFILE_FILE=self.directory / "profiles.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_profile_without_the_field_has_no_hotkey(self):
        self.assertIsNone(profiles_module.stored_hotkey({"actions": []}))
        self.assertIsNone(profiles_module.stored_hotkey({"hotkey": "   "}))
        self.assertIsNone(profiles_module.stored_hotkey("not a profile"))

    def test_a_value_that_is_not_text_is_handed_back(self):
        self.assertEqual(profiles_module.stored_hotkey({"hotkey": 7}), 7)

    def test_setting_a_hotkey_keeps_the_steps_and_the_neighbours(self):
        saved = {"Night": {"actions": [{"key": "a"}]}, "Dawn": {"actions": []}}

        updated = profiles_module.with_hotkey(saved, "Night", "Ctrl+Alt+5")

        self.assertEqual(
            updated["Night"],
            {"actions": [{"key": "a"}], "hotkey": "Ctrl+Alt+5"},
        )
        self.assertEqual(updated["Dawn"], {"actions": []})
        self.assertNotIn("hotkey", saved["Night"])

    def test_clearing_a_hotkey_removes_the_field(self):
        saved = {"Night": {"actions": [], "hotkey": "F9"}}

        cleared = profiles_module.with_hotkey(saved, "Night", None)

        self.assertNotIn("hotkey", cleared["Night"])
        self.assertEqual(saved["Night"]["hotkey"], "F9")

    def test_a_hotkey_round_trips_through_the_file(self):
        profiles_module.save_profiles({"Night": {"actions": [{"key": "a"}]}})

        profiles_module.save_profiles(
            profiles_module.with_hotkey(
                profiles_module.load_profiles(), "Night", "Ctrl+F9"
            )
        )

        raw = json.loads((self.directory / "profiles.json").read_text(encoding="utf-8"))
        self.assertEqual(raw["Night"]["hotkey"], "Ctrl+F9")
        self.assertEqual([step["key"] for step in raw["Night"]["actions"]], ["a"])


class StepLabelTests(unittest.TestCase):
    def test_keyboard_step_names_modifiers_and_key(self):
        action = settings_to_action(
            PressSettings(input_type="keyboard", key="c", modifiers=["ctrl", "shift"])
        )

        self.assertEqual(describe_step(0, action), "1. Key Ctrl + Shift + C")

    def test_mouse_step_names_the_button_and_the_place(self):
        action = settings_to_action(
            PressSettings(
                input_type="mouse",
                mouse_button="left",
                use_fixed_position=True,
                fixed_x=12,
                fixed_y=34,
            )
        )

        self.assertEqual(describe_step(2, action), "3. Mouse Left single click, at (12, 34)")

    def test_text_step_shortens_a_long_string(self):
        action = settings_to_action(PressSettings(input_type="text", text="x" * 50))

        label = describe_step(0, action)

        self.assertTrue(label.startswith("1. Type xxx"))
        self.assertTrue(label.endswith("..."))

    def test_a_step_with_its_own_delay_says_so(self):
        action = settings_to_action(
            PressSettings(
                input_type="mouse",
                mouse_button="left",
                use_fixed_position=True,
                fixed_x=640,
                fixed_y=480,
            )
        )
        action["delay_ms"] = 2000

        self.assertEqual(
            describe_step(1, action),
            "2. Mouse Left single click, at (640, 480) · then waits 2000 ms",
        )

    def test_a_step_without_a_delay_names_no_pause(self):
        action = settings_to_action(PressSettings(input_type="keyboard", key="c"))

        self.assertEqual(describe_step(0, action), "1. Key C")


class ProfileTextRoundTripTests(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        patcher = mock.patch.multiple(
            profiles_module,
            PROFILE_DIR=self.directory,
            PROFILE_FILE=self.directory / "profiles.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_text_action_round_trips_through_a_profile(self):
        action = settings_to_action(
            PressSettings(input_type="text", text="Type this sentence: once.")
        )
        profiles_module.save_profiles({"Greeting": {"actions": [action]}})

        restored = profiles_module.load_profiles()["Greeting"]["actions"][0]

        self.assertEqual(restored, action)
        self.assertEqual(restored["input_type"], "text")
        self.assertEqual(restored["text"], "Type this sentence: once.")

    def test_action_saved_before_text_mode_still_loads(self):
        legacy = {
            "input_type": "keyboard",
            "mouse_button": "left",
            "key": "a",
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
        profiles_module.save_profiles({"Old": {"actions": [legacy]}})

        restored = profiles_module.load_profiles()["Old"]["actions"][0]

        self.assertEqual(restored, legacy)
        self.assertEqual(restored.get("text", ""), "")

    def test_a_step_delay_round_trips_and_stays_out_of_plain_steps(self):
        plain = settings_to_action(PressSettings(input_type="keyboard", key="a"))
        delayed = settings_to_action(PressSettings(input_type="text", text="hello"))
        steps = profiles_module.with_step_delay([plain, delayed], 1, 2000)
        profiles_module.save_profiles({"Greeting": {"actions": steps}})

        restored = profiles_module.load_profiles()["Greeting"]["actions"]

        self.assertEqual(restored[0], plain)
        self.assertNotIn("delay_ms", restored[0])
        self.assertEqual(restored[1]["delay_ms"], 2000)
        self.assertEqual(
            profiles_module.step_delay_seconds(restored[1]),
            2.0,
        )
        self.assertIsNone(profiles_module.step_delay_seconds(restored[0]))

    def test_a_hand_written_infinite_delay_still_loads_and_falls_back(self):
        (self.directory / "profiles.json").write_text(
            '{"Odd": {"actions": [{"input_type": "keyboard", "key": "a",'
            ' "delay_ms": 1e400}]}}',
            encoding="utf-8",
        )

        restored = profiles_module.load_profiles()["Odd"]["actions"][0]

        self.assertEqual(restored["delay_ms"], float("inf"))
        self.assertIsNone(profiles_module.step_delay_seconds(restored))


class ConfigTextTests(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        patcher = mock.patch.multiple(
            config_module,
            CONFIG_DIR=self.directory,
            CONFIG_FILE=self.directory / "config.json",
            LEGACY_CONFIG_FILE=self.directory / "legacy.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_saved_text_restores_on_the_next_launch(self):
        saved = config_module.load_config()
        saved.update({"input_type": "text", "text": "echo hello world"})
        config_module.save_config(saved)

        restored = config_module.load_config()

        self.assertEqual(restored["input_type"], "text")
        self.assertEqual(restored["text"], "echo hello world")

    def test_config_saved_before_text_mode_still_loads(self):
        legacy = {"input_type": "keyboard", "key": "b", "ms": "250"}
        (self.directory / "config.json").write_text(json.dumps(legacy), encoding="utf-8")

        restored = config_module.load_config()

        self.assertEqual(restored["key"], "b")
        self.assertEqual(restored["ms"], "250")
        self.assertEqual(restored["text"], "")

    def test_defaults_carry_an_empty_text_field(self):
        self.assertEqual(config_module.DEFAULTS["text"], "")


class DelayValidationTests(unittest.TestCase):
    def test_accepts_the_whole_range(self):
        self.assertEqual(checked_delay("0"), 0)
        self.assertEqual(checked_delay(" 7 "), 7)
        self.assertEqual(checked_delay("30"), 30)

    def test_range_has_its_own_message(self):
        for raw in ("-1", "31", "600"):
            with self.assertRaises(InvalidSettings) as raised:
                checked_delay(raw)
            self.assertEqual(
                str(raised.exception),
                "Start delay must be between 0 and 30 seconds.",
            )

    def test_non_numeric_has_its_own_message(self):
        for raw in ("", "soon", "2.5"):
            with self.assertRaises(InvalidSettings) as raised:
                checked_delay(raw)
            self.assertEqual(
                str(raised.exception),
                "Start delay must be a whole number from 0 to 30.",
            )


class StepDelayValidationTests(unittest.TestCase):
    def test_a_blank_field_keeps_the_global_interval(self):
        self.assertIsNone(checked_step_delay(""))
        self.assertIsNone(checked_step_delay("   "))

    def test_accepts_the_whole_range(self):
        self.assertEqual(checked_step_delay("0"), 0)
        self.assertEqual(checked_step_delay(" 2000 "), 2000)
        self.assertEqual(checked_step_delay("60000"), 60000)

    def test_non_numeric_has_its_own_message(self):
        for raw in ("soon", "2.5", "ms 20"):
            with self.assertRaises(InvalidSettings) as raised:
                checked_step_delay(raw)
            self.assertEqual(
                str(raised.exception),
                "Step delay must be a whole number of milliseconds from 0 to 60000.",
            )

    def test_range_has_its_own_message(self):
        for raw in ("-1", "60001", "-2000"):
            with self.assertRaises(InvalidSettings) as raised:
                checked_step_delay(raw)
            self.assertEqual(
                str(raised.exception),
                "Step delay must be between 0 and 60000 milliseconds.",
            )


class ConfigStartDelayTests(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        patcher = mock.patch.multiple(
            config_module,
            CONFIG_DIR=self.directory,
            CONFIG_FILE=self.directory / "config.json",
            LEGACY_CONFIG_FILE=self.directory / "legacy.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_saved_delay_restores_on_the_next_launch(self):
        saved = config_module.load_config()
        saved["start_delay_s"] = "5"
        config_module.save_config(saved)

        self.assertEqual(config_module.load_config()["start_delay_s"], "5")

    def test_defaults_start_with_no_delay(self):
        self.assertEqual(config_module.DEFAULTS["start_delay_s"], "0")

    def test_config_saved_before_the_delay_key_still_loads(self):
        (self.directory / "config.json").write_text(
            json.dumps({"input_type": "mouse", "ms": "250"}), encoding="utf-8"
        )

        restored = config_module.load_config()

        self.assertEqual(restored["ms"], "250")
        self.assertEqual(restored["start_delay_s"], "0")


class StartDelayAppTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Tk display unavailable: %s" % exc)
        self.addCleanup(self.root.destroy)
        with mock.patch.object(app_module.AutoClickerApp, "_start_hotkey_listener"), \
             mock.patch.object(app_module.AutoClickerApp, "_check_for_updates"):
            self.app = app_module.AutoClickerApp(self.root)

    def test_delay_reaches_the_engine_on_start(self):
        self.app.start_delay_var.set("5")

        with mock.patch.object(app_module, "PressEngine") as engine_class:
            self.app._start()

        self.assertEqual(self.app.settings.start_delay_seconds, 5.0)
        self.assertEqual(
            engine_class.call_args.args[0].start_delay_seconds, 5.0
        )

    def test_out_of_range_delay_is_reported_by_its_own_message(self):
        self.app.start_delay_var.set("45")

        with mock.patch.object(app_module, "messagebox") as box, \
             mock.patch.object(app_module, "PressEngine") as engine_class:
            self.app._start()

        self.assertEqual(
            box.showerror.call_args.args[1],
            "Start delay must be between 0 and 30 seconds.",
        )
        engine_class.assert_not_called()

    def test_non_numeric_delay_is_reported_by_its_own_message(self):
        self.app.start_delay_var.set("soon")

        with mock.patch.object(app_module, "messagebox") as box, \
             mock.patch.object(app_module, "PressEngine") as engine_class:
            self.app._start()

        self.assertEqual(
            box.showerror.call_args.args[1],
            "Start delay must be a whole number from 0 to 30.",
        )
        engine_class.assert_not_called()

    def test_macro_playback_ignores_an_invalid_delay(self):
        self.app.input_type_var.set("Text")
        self.app.text_var.set("")
        self.app.start_delay_var.set("45")
        self.app.last_macro = [{"kind": "key", "key": "a", "action": "press", "at": 0.0}]

        with mock.patch.object(app_module, "messagebox") as box, \
             mock.patch.object(app_module.macro, "MacroPlayer") as player:
            self.app._play_macro()

        box.showerror.assert_not_called()
        player.assert_called_once()

    def test_summary_names_the_delay_before_the_repeat_rule(self):
        self.app.start_delay_var.set("5")
        self.assertIn("after a 5 s delay, until you stop it", self.app.summary_var.get())

        self.app.start_delay_var.set("0")
        self.assertNotIn("delay", self.app.summary_var.get())

    def test_countdown_shows_in_the_run_plan_and_clears_on_done(self):
        self.app.start_delay_var.set("5")
        with mock.patch.object(app_module, "PressEngine"):
            self.app._start()
        self.assertEqual(
            self.app.countdown_var.get(), "5 s left · Stop or F12 cancels"
        )
        self.assertEqual(self.app.status_var.get(), "Starting in 5 s")

        self.app.queue.put(("countdown", 3))
        self.app._poll_queue()
        self.assertEqual(
            self.app.countdown_var.get(), "3 s left · Stop or F12 cancels"
        )
        self.assertEqual(self.app.status_var.get(), "Starting in 3 s")

        # The first action ends the pre-roll, so the countdown line goes away.
        self.app.queue.put(("status", 1, 1, 1))
        self.app._poll_queue()
        self.assertEqual(self.app.countdown_var.get(), "")

        self.app.queue.put(("done", 1))
        self.app._poll_queue()
        self.assertEqual(self.app.countdown_var.get(), "")
        self.assertEqual(self.app.status_var.get(), "Stopped · 1 actions")


class MacroPlaybackTests(unittest.TestCase):
    """Playback needs only the repeat rules, and names a range that cannot work."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Tk display unavailable: %s" % exc)
        self.addCleanup(self.root.destroy)
        with mock.patch.object(app_module.AutoClickerApp, "_start_hotkey_listener"), \
             mock.patch.object(app_module.AutoClickerApp, "_check_for_updates"):
            self.app = app_module.AutoClickerApp(self.root)
        self.app.last_macro = [{"kind": "key", "key": "a", "action": "press", "at": 0.0}]

    def test_random_range_conflict_blocks_playback_with_its_own_message(self):
        self.app.input_type_var.set("Text")
        self.app.randomize_var.set(True)
        self.app.random_min_var.set("300")
        self.app.random_max_var.set("100")

        with mock.patch.object(app_module, "messagebox") as box, \
             mock.patch.object(app_module.macro, "MacroPlayer") as player:
            self.app._play_macro()

        self.assertEqual(
            box.showerror.call_args.args[1],
            "Random maximum must not be lower than minimum.",
        )
        player.assert_not_called()

    def test_playback_ignores_an_unfinished_text_entry(self):
        self.app.input_type_var.set("Text")
        self.app.text_var.set("")

        with mock.patch.object(app_module, "messagebox") as box, \
             mock.patch.object(app_module.macro, "MacroPlayer") as player:
            self.app._play_macro()

        box.showerror.assert_not_called()
        player.assert_called_once()


class MacroDraftPathTests(unittest.TestCase):
    """The draft is recognised by the file system's rules, not by exact text."""

    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        patcher = mock.patch.multiple(
            config_module,
            CONFIG_DIR=self.directory,
            CONFIG_FILE=self.directory / "config.json",
            LEGACY_CONFIG_FILE=self.directory / "legacy.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_draft_path_is_recognised_in_any_case(self):
        self.assertTrue(
            app_module._is_draft_path(str(config_module.macro_draft_path()).upper())
        )

    def test_a_trailing_dot_or_space_is_still_the_draft(self):
        draft = str(config_module.macro_draft_path())

        self.assertTrue(app_module._is_draft_path(draft + "."))
        self.assertTrue(app_module._is_draft_path(draft + " "))

    def test_a_different_name_beside_the_draft_is_not_it(self):
        draft = str(config_module.macro_draft_path())

        self.assertFalse(app_module._is_draft_path(draft + "-2.akp"))
        self.assertFalse(app_module._is_draft_path(draft.replace(".akp", ".bak")))


def _notice_box(window):
    """(width, x, y, height) from a notice's geometry string.

    The string is what the app sets, so it reads the same on X11 and on Windows,
    where an unmapped Toplevel still reports 0 for winfo_y().
    """
    match = re.fullmatch(r"(\d+)x(\d+)([+-]\d+)([+-]\d+)", window.geometry())
    if match is None:
        raise AssertionError("unexpected geometry: %s" % window.geometry())
    width, height, x, y = (int(value) for value in match.groups())
    return width, x, y, height


class FakeRecorder:
    """A recorder whose take is handed to stop(), with no pynput thread involved."""

    def __init__(self, actions):
        self.actions = list(actions)
        self.recording = True

    def stop(self):
        self.recording = False
        return list(self.actions)


class MacroDraftTests(unittest.TestCase):
    """The recording stops into a draft in the config directory, never into a saved file."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Tk display unavailable: %s" % exc)
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        patcher = mock.patch.multiple(
            config_module,
            CONFIG_DIR=self.directory,
            CONFIG_FILE=self.directory / "config.json",
            LEGACY_CONFIG_FILE=self.directory / "legacy.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        with mock.patch.object(app_module.AutoClickerApp, "_start_hotkey_listener"), \
             mock.patch.object(app_module.AutoClickerApp, "_check_for_updates"):
            self.app = app_module.AutoClickerApp(self.root)

    def draft(self):
        return config_module.macro_draft_path()

    def take(self, count=2):
        return [
            {"type": "key", "action": "press", "key": "a", "delay_ms": index}
            for index in range(count)
        ]

    def record(self, actions):
        self.app.recorder = FakeRecorder(actions)
        self.app._stop_record()

    def saved_actions(self, path):
        return macro_module.load_macro(path)["actions"]

    def test_the_draft_is_written_when_recording_stops(self):
        take = self.take(3)

        self.record(take)

        self.assertEqual(self.draft().parent, self.directory)
        self.assertEqual(self.saved_actions(self.draft()), take)
        self.assertTrue(self.app.take_in_draft)
        self.assertIn("draft saved", self.app.macro_status_var.get())

    def test_the_draft_is_the_macro_format_the_loader_already_reads(self):
        self.record(self.take(2))

        payload = macro_module.load_macro(self.draft())

        self.assertEqual(payload["format"], "AutoKeyPresser Macro")
        self.assertEqual(payload["name"], app_module.DRAFT_NAME)

    def test_an_empty_recording_leaves_the_previous_draft_alone(self):
        self.record(self.take(3))

        self.record([])

        self.assertEqual(len(self.saved_actions(self.draft())), 3)
        self.assertFalse(self.app.take_in_draft)

    def test_a_new_recording_replaces_the_draft_and_says_so(self):
        self.record(self.take(7))
        self.assertIn("draft saved", self.app.macro_status_var.get())

        self.record(self.take(2))

        self.assertEqual(len(self.saved_actions(self.draft())), 2)
        self.assertIn("2 actions", self.app.macro_status_var.get())
        self.assertIn(
            "draft replaced the earlier unsaved take", self.app.macro_status_var.get()
        )

    def test_the_draft_is_written_through_the_atomic_writer(self):
        calls = []
        real_atomic = macro_module.save_macro_atomic
        real_plain = macro_module.save_macro

        def atomic(actions, path, name="Shared macro"):
            calls.append(("atomic", pathlib.Path(path)))
            real_atomic(actions, path, name=name)

        def plain(actions, path, name="Shared macro"):
            calls.append(("plain", pathlib.Path(path)))
            real_plain(actions, path, name=name)

        with mock.patch.object(app_module.macro, "save_macro_atomic", side_effect=atomic), \
             mock.patch.object(app_module.macro, "save_macro", side_effect=plain):
            self.record(self.take(2))

        # The app goes through the atomic writer, which is the only writer that
        # targets the draft path; its own inner save lands on a temporary name
        # beside the draft, the observable difference from a plain write.
        self.assertEqual([kind for kind, _path in calls], ["atomic", "plain"])
        self.assertEqual(calls[0][1], self.draft())
        self.assertNotEqual(calls[1][1], self.draft())
        self.assertEqual(calls[1][1].parent, self.draft().parent)

    def test_a_recording_never_writes_over_a_macro_the_user_saved(self):
        chosen = self.directory / "morning.akp"
        self.app.last_macro = self.take(1)
        with mock.patch.object(app_module, "filedialog") as dialog:
            dialog.asksaveasfilename.return_value = str(chosen)
            self.app._save_macro()
        before = chosen.read_bytes()

        self.record(self.take(5))

        self.assertEqual(chosen.read_bytes(), before)
        self.assertEqual(len(self.saved_actions(self.draft())), 5)

    def test_saving_under_a_name_removes_the_draft(self):
        self.record(self.take(2))
        chosen = self.directory / "kept.akp"

        with mock.patch.object(app_module, "filedialog") as dialog:
            dialog.asksaveasfilename.return_value = str(chosen)
            self.app._save_macro()

        self.assertFalse(self.draft().exists())
        self.assertEqual(len(self.saved_actions(chosen)), 2)
        self.assertEqual(self.app.macro_status_var.get(), "Macro saved")

    def test_a_cancelled_save_leaves_the_draft(self):
        self.record(self.take(2))

        with mock.patch.object(app_module, "filedialog") as dialog:
            dialog.asksaveasfilename.return_value = ""
            self.app._save_macro()

        self.assertTrue(self.draft().exists())
        self.assertTrue(self.app.take_in_draft)

    def test_saving_onto_the_draft_path_is_refused(self):
        self.record(self.take(2))
        before = self.draft().read_bytes()
        self.app.last_macro = self.take(1)

        with mock.patch.object(app_module, "filedialog") as dialog, \
             mock.patch.object(app_module, "messagebox") as box:
            dialog.asksaveasfilename.return_value = str(self.draft())
            self.app._save_macro()

        self.assertIn("draft from the last session", box.showwarning.call_args.args[1])
        self.assertEqual(self.draft().read_bytes(), before)

    def test_closing_the_window_while_recording_writes_the_draft(self):
        self.app.recorder = FakeRecorder(self.take(2))

        with mock.patch.object(self.app.root, "destroy") as destroy:
            self.app._on_close()

        destroy.assert_called_once()
        self.assertEqual(len(self.saved_actions(self.draft())), 2)

    def test_the_draft_is_written_on_the_thread_that_stops_the_recording(self):
        written_on = []
        real = macro_module.save_macro_atomic

        def record(actions, path, name="Shared macro"):
            written_on.append(threading.current_thread())
            real(actions, path, name=name)

        with mock.patch.object(app_module.macro, "save_macro_atomic", side_effect=record):
            self.record(self.take(1))

        self.assertEqual(written_on, [threading.current_thread()])

    def test_a_draft_that_cannot_be_written_says_so_and_keeps_the_take(self):
        with mock.patch.object(
            app_module.macro, "save_macro_atomic", side_effect=OSError(28, "No space left on device")
        ):
            self.record(self.take(2))

        self.assertIn("draft not saved", self.app.macro_status_var.get())
        self.assertIn("No space left on device", self.app.macro_status_var.get())
        self.assertEqual(len(self.app.last_macro), 2)
        self.assertFalse(self.app.take_in_draft)


class MacroDraftRestoreTests(unittest.TestCase):
    """The next launch offers the draft back and leaves it until a named save."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Tk display unavailable: %s" % exc)
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        patcher = mock.patch.multiple(
            config_module,
            CONFIG_DIR=self.directory,
            CONFIG_FILE=self.directory / "config.json",
            LEGACY_CONFIG_FILE=self.directory / "legacy.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        with mock.patch.object(app_module.AutoClickerApp, "_start_hotkey_listener"), \
             mock.patch.object(app_module.AutoClickerApp, "_check_for_updates"):
            self.app = app_module.AutoClickerApp(self.root)

    def draft(self):
        return config_module.macro_draft_path()

    def take(self, count=2):
        return [
            {"type": "key", "action": "press", "key": "a", "delay_ms": index}
            for index in range(count)
        ]

    def write_draft(self, count=3):
        actions = self.take(count)
        macro_module.save_macro(actions, self.draft(), name=app_module.DRAFT_NAME)
        return actions

    def notices(self):
        self.root.update_idletasks()
        return [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)]

    def body(self, window):
        return window.winfo_children()[0]

    def labels(self, window):
        return " ".join(
            child.cget("text")
            for child in self.body(window).winfo_children()
            if isinstance(child, ttk.Label)
        )

    def buttons(self, window):
        found = []
        for child in self.body(window).winfo_children():
            if isinstance(child, ttk.Frame):
                found.extend(w for w in child.winfo_children() if isinstance(w, ttk.Button))
        return found

    def test_the_offer_names_the_action_count(self):
        self.write_draft(3)

        self.app._offer_draft()

        windows = self.notices()
        self.assertEqual(len(windows), 1)
        self.assertEqual(windows[0].title(), app_module.DRAFT_TITLE)
        self.assertIn("3 actions", self.labels(windows[0]))
        self.assertEqual(
            [button.cget("text") for button in self.buttons(windows[0])],
            ["Restore", "Not now"],
        )

    def test_declining_keeps_the_draft_and_never_asks_again(self):
        self.write_draft(2)
        self.app._offer_draft()
        window = self.notices()[0]

        self.buttons(window)[1].invoke()
        self.root.update_idletasks()

        self.assertFalse(window.winfo_exists())
        self.assertTrue(self.draft().exists())
        self.app._offer_draft()
        self.assertEqual(self.notices(), [])

    def test_restoring_puts_the_take_in_the_studio_as_unsaved_work(self):
        actions = self.write_draft(2)
        self.app._offer_draft()

        self.buttons(self.notices()[0])[0].invoke()

        self.assertEqual(self.app.last_macro, actions)
        self.assertEqual(self.app.last_macro_name, "")
        self.assertTrue(self.app.take_in_draft)
        self.assertIn("2 actions", self.app.macro_status_var.get())
        self.assertTrue(self.draft().exists())

    def test_a_restored_take_saved_under_a_name_takes_the_draft_with_it(self):
        actions = self.write_draft(2)
        self.app._offer_draft()
        self.buttons(self.notices()[0])[0].invoke()
        chosen = self.directory / "restored.akp"

        with mock.patch.object(app_module, "filedialog") as dialog:
            dialog.asksaveasfilename.return_value = str(chosen)
            self.app._save_macro()

        self.assertEqual(macro_module.load_macro(chosen)["actions"], actions)
        self.assertFalse(self.draft().exists())

    def test_an_unreadable_draft_is_reported_and_left_where_it_is(self):
        self.draft().write_bytes(b"not a macro at all")

        self.app._offer_draft()

        windows = self.notices()
        self.assertEqual(len(windows), 1)
        self.assertEqual(windows[0].title(), app_module.DRAFT_BROKEN_TITLE)
        self.assertTrue(self.draft().exists())
        self.assertEqual(self.app.last_macro, [])
        self.assertIn("could not be read", self.app.macro_status_var.get())

    def test_a_corrupt_draft_reports_the_checksum_rather_than_a_generic_reason(self):
        self.write_draft(1)
        data = bytearray(self.draft().read_bytes())
        data[12] ^= 1
        self.draft().write_bytes(bytes(data))

        self.app._offer_draft()

        self.assertIn("checksum", self.labels(self.notices()[0]))

    def test_a_take_already_in_the_studio_is_not_replaced(self):
        self.write_draft(2)
        self.app.last_macro = self.take(1)

        self.app._offer_draft()

        self.assertEqual(self.notices(), [])
        self.assertEqual(len(self.app.last_macro), 1)

    def test_restoring_after_a_new_take_reads_the_draft_not_the_notice(self):
        self.write_draft(3)
        self.app._offer_draft()
        window = self.notices()[0]
        newer = self.take(2)
        self.app.recorder = FakeRecorder(newer)
        self.app._stop_record()

        self.buttons(window)[0].invoke()

        self.assertEqual(self.app.last_macro, newer)
        self.assertTrue(self.app.take_in_draft)
        chosen = self.directory / "kept.akp"
        with mock.patch.object(app_module, "filedialog") as dialog:
            dialog.asksaveasfilename.return_value = str(chosen)
            self.app._save_macro()
        self.assertEqual(macro_module.load_macro(chosen)["actions"], newer)
        self.assertFalse(self.draft().exists())

    def test_restoring_a_draft_that_has_gone_says_so(self):
        self.write_draft(2)
        self.app._offer_draft()
        window = self.notices()[0]
        self.draft().unlink()

        self.buttons(window)[0].invoke()

        self.assertEqual(self.app.last_macro, [])
        self.assertFalse(self.app.take_in_draft)
        self.assertIn("draft is gone", self.app.macro_status_var.get())

    def place_both(self, screen_height=None, root_geometry=None):
        """The input warning and the draft notice, as the app places them.

        The root is shown first: both notices are placed against the main
        window's geometry, and a withdrawn root answers 1x1 for it. Nothing here
        waits for the notices themselves to map, because the assertions read the
        geometry strings the app sets.
        """
        self.write_draft(2)
        if root_geometry is not None:
            self.root.geometry(root_geometry)
        self.root.deiconify()
        self.root.update_idletasks()
        warning = preflight.Preflight(preflight.UNSUPPORTED, preflight.WAYLAND_MESSAGE)
        with mock.patch.object(app_module.preflight, "startup_notice", return_value=warning):
            self.app._check_input_support()
        if screen_height is None:
            self.app._offer_draft()
        else:
            with mock.patch.object(
                self.app.root, "winfo_screenheight", return_value=screen_height
            ):
                self.app._offer_draft()
        self.root.update_idletasks()
        warning_window, draft_window = self.notices()
        return warning_window, draft_window

    def test_the_draft_notice_sits_below_the_input_warning(self):
        warning_window, draft_window = self.place_both()

        warning_x, warning_y, warning_height = _notice_box(warning_window)[1:]
        draft_x, draft_y, draft_height = _notice_box(draft_window)[1:]

        self.assertEqual(draft_x, warning_x)
        self.assertGreaterEqual(draft_y, warning_y + warning_height)
        self.assertLessEqual(draft_y + draft_height, draft_window.winfo_screenheight())

    def test_a_screen_too_short_for_both_raises_the_pair_instead_of_overlapping(self):
        # The 768-high display and 780-high window of the Windows runner, where
        # "below the warning" alone puts this notice's top above the warning's
        # bottom and both would be clipped.
        warning_window, draft_window = self.place_both(screen_height=768)

        _warning_width, warning_x, warning_y, warning_height = _notice_box(warning_window)
        _draft_width, draft_x, draft_y, draft_height = _notice_box(draft_window)

        self.assertEqual(draft_x, warning_x)
        self.assertGreaterEqual(warning_y, 8)
        self.assertGreaterEqual(draft_y, warning_y + warning_height)
        self.assertLessEqual(draft_y + draft_height, 760)

    def test_a_screen_too_short_even_for_the_pair_still_keeps_both_on_it(self):
        # Below the height of the two notices together the warning starts at the
        # top of the screen and the clamp, not the raise, decides where this one
        # goes; overlap is unavoidable there, being off screen is not.
        warning_window, draft_window = self.place_both(screen_height=600)

        _warning_width, _warning_x, warning_y, _warning_height = _notice_box(warning_window)
        _draft_width, _draft_x, draft_y, draft_height = _notice_box(draft_window)

        # Where the window manager puts the warning is its business - macOS
        # shifts it - so the thing asserted is where this notice ended up.
        self.assertGreaterEqual(warning_y, 0)
        self.assertGreaterEqual(draft_y, 8)
        self.assertLessEqual(draft_y + draft_height, 592)

    def test_the_draft_notice_is_pulled_onto_a_1366x768_display(self):
        # The app window and display sizes that used to hang the notice past the
        # bottom of the screen and take the button row with it.
        warning_window, draft_window = self.place_both(
            screen_height=768, root_geometry="960x720+120+122"
        )

        _warning_width, _warning_x, warning_y, warning_height = _notice_box(warning_window)
        _width, _x, draft_y, draft_height = _notice_box(draft_window)

        self.assertEqual(draft_y, 768 - draft_height - 8)
        self.assertGreaterEqual(draft_y, warning_y + warning_height)
        # The button row is packed inside the notice below its message, so a
        # notice whose bottom is on the screen keeps the row on it too.
        self.assertLessEqual(draft_y + draft_height, 768)

    def test_the_draft_notice_follows_where_the_warning_was_placed(self):
        """The placement comes from the rect the app set, not live window state.

        A warning that has not mapped reports 0 for its position on Windows and
        its real position on X11, so the draft notice is placed from the rect
        _center_dialog handed back; moving the window behind the app's back must
        not move the next notice with it.
        """
        warning_window, _draft = self.place_both()
        warning_window.geometry("560x481+300+50")
        self.root.update_idletasks()

        second = self.app._draft_notice("Second notice", "Short", [])

        _width, x, y, height = _notice_box(second)
        rect_x, rect_y, _rect_width, rect_height = self.app.preflight_rect
        self.assertEqual(x, rect_x)
        self.assertEqual(
            y,
            min(rect_y + rect_height + 12, self.root.winfo_screenheight() - height - 8),
        )
        self.assertNotEqual(rect_x, 300)

    def test_the_draft_notice_recentres_when_the_warning_closes(self):
        warning_window, draft_window = self.place_both()
        placed = _notice_box(draft_window)[2]

        warning_window.destroy()
        self.root.update_idletasks()

        centred = _notice_box(draft_window)[2]
        self.assertTrue(draft_window.winfo_exists())
        self.assertLess(centred, placed)

    def test_the_unreadable_notice_says_how_to_clear_it(self):
        self.draft().write_bytes(b"not a macro at all")

        self.app._offer_draft()

        text = self.labels(self.notices()[0])
        self.assertIn(str(self.draft()), text)
        self.assertIn("Deleting that file", text)

    def test_loading_a_named_macro_leaves_the_draft_alone(self):
        self.write_draft(2)
        other = self.directory / "other.akp"
        macro_module.save_macro(self.take(1), other)

        self.app._load_macro(str(other))
        chosen = self.directory / "saved-other.akp"
        with mock.patch.object(app_module, "filedialog") as dialog:
            dialog.asksaveasfilename.return_value = str(chosen)
            self.app._save_macro()

        self.assertFalse(self.app.take_in_draft)
        self.assertTrue(macro_module.load_macro(chosen))
        self.assertTrue(self.draft().exists())


class ProfileStepDialogTests(unittest.TestCase):
    """The dialog itself: selection, reordering, and what Save does to the file."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Tk display unavailable: %s" % exc)
        self.addCleanup(self.root.destroy)
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        patcher = mock.patch.multiple(
            profiles_module,
            PROFILE_DIR=self.directory,
            PROFILE_FILE=self.directory / "profiles.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        profiles_module.save_profiles(
            {
                "Sequence": {
                    "actions": [self.step("a"), self.step("b"), self.step("c")]
                },
                "Solo": {"actions": [self.step("d")]},
            }
        )
        with mock.patch.object(app_module.AutoClickerApp, "_start_hotkey_listener"), \
             mock.patch.object(app_module.AutoClickerApp, "_check_for_updates"):
            self.app = app_module.AutoClickerApp(self.root)
        self.dialog = app_module.ProfileDialog(self.app)
        self.addCleanup(self._close_dialog)

    def _close_dialog(self):
        try:
            self.dialog.win.destroy()
        except tk.TclError:
            pass

    def step(self, key):
        return settings_to_action(PressSettings(input_type="keyboard", key=key))

    def dialog_keys(self):
        return [step["key"] for step in self.dialog.steps]

    def stored_keys(self, name="Sequence"):
        return [step["key"] for step in profiles_module.load_profiles()[name]["actions"]]

    def test_the_list_shows_every_step_in_order(self):
        self.dialog.select_profile("Sequence")

        shown = [
            self.dialog.step_list.get(index)
            for index in range(self.dialog.step_list.size())
        ]

        self.assertEqual(
            shown, ["1. Key A", "2. Key B", "3. Key C"]
        )

    def test_move_down_then_save_writes_the_new_order(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(0)

        self.dialog.move_down()

        self.assertEqual(self.dialog_keys(), ["b", "a", "c"])
        self.assertTrue(self.dialog.unsaved_changes())
        self.assertEqual(self.stored_keys(), ["a", "b", "c"])

        self.dialog.save_steps()

        self.assertFalse(self.dialog.unsaved_changes())
        self.assertEqual(self.stored_keys(), ["b", "a", "c"])

    def test_move_up_on_the_first_step_does_nothing(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(0)

        self.dialog.move_up()

        self.assertEqual(self.dialog_keys(), ["a", "b", "c"])
        self.assertFalse(self.dialog.unsaved_changes())
        self.assertIn("already first", self.dialog.preview_var.get())

    def test_move_down_on_the_last_step_does_nothing(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(2)

        self.dialog.move_down()

        self.assertEqual(self.dialog_keys(), ["a", "b", "c"])
        self.assertIn("already last", self.dialog.preview_var.get())

    def test_remove_then_save_drops_the_step_from_disk(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(1)

        self.dialog.remove_step()

        self.assertEqual(self.dialog_keys(), ["a", "c"])
        self.assertEqual(self.stored_keys(), ["a", "b", "c"])

        self.dialog.save_steps()

        self.assertEqual(self.stored_keys(), ["a", "c"])

    def test_removing_the_only_step_leaves_an_empty_profile(self):
        self.dialog.select_profile("Solo")
        self.dialog.select_step(0)

        self.dialog.remove_step()

        self.assertEqual(self.dialog.steps, [])
        self.assertEqual(self.dialog.step_list.get(0), "No steps yet - use Add action.")

        self.dialog.save_steps()

        self.assertEqual(self.stored_keys("Solo"), [])

    def test_replace_with_the_current_action_persists_it(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(1)
        self.app.input_type_var.set("Keyboard")
        self.app.key_var.set("Enter")
        self.app.modifier_vars["Ctrl"].set(True)

        self.dialog.replace_step()
        self.dialog.save_steps()

        stored = profiles_module.load_profiles()["Sequence"]["actions"]
        self.assertEqual(stored[1]["key"], "enter")
        self.assertEqual(stored[1]["modifiers"], ["ctrl"])
        self.assertEqual([step["key"] for step in stored], ["a", "enter", "c"])

    def test_replace_with_no_step_selected_says_so(self):
        self.dialog.select_profile("Sequence")

        with mock.patch.object(app_module, "messagebox") as box:
            self.dialog.replace_step()

        self.assertEqual(box.showwarning.call_args.args[1], "Select the step to replace first.")
        self.assertEqual(self.dialog_keys(), ["a", "b", "c"])
        box.showerror.assert_not_called()

    def test_an_invalid_current_action_keeps_its_own_message(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(0)
        self.app.input_type_var.set("Text")
        self.app.text_var.set("")

        with mock.patch.object(app_module, "messagebox") as box:
            self.dialog.replace_step()

        self.assertEqual(
            box.showerror.call_args.args[1], "Enter the text to type first."
        )
        self.assertEqual(self.dialog_keys(), ["a", "b", "c"])
        self.assertFalse(self.dialog.unsaved_changes())

    def test_closing_with_unsaved_edits_asks_and_writes_nothing(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(2)
        self.dialog.remove_step()

        with mock.patch.object(app_module, "messagebox") as box:
            box.askyesno.return_value = True
            self.dialog.close()

        self.assertEqual(self.stored_keys(), ["a", "b", "c"])

    def test_cancelling_the_close_discard_keeps_the_edits(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(2)
        self.dialog.remove_step()

        with mock.patch.object(app_module, "messagebox") as box:
            box.askyesno.return_value = False
            self.dialog.close()

        self.assertTrue(self.dialog.unsaved_changes())
        self.assertEqual(self.dialog_keys(), ["a", "b"])
        self.assertEqual(self.stored_keys(), ["a", "b", "c"])

    def test_saving_keeps_the_profile_json_shape(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(0)
        self.dialog.move_down()
        self.dialog.save_steps()

        raw = json.loads((self.directory / "profiles.json").read_text(encoding="utf-8"))

        self.assertEqual(sorted(raw), ["Sequence", "Solo"])
        self.assertEqual(list(raw["Sequence"]), ["actions"])
        self.assertEqual(list(raw["Sequence"]["actions"][0]), list(self.step("a")))


    def test_answering_no_to_the_discard_prompt_keeps_the_staged_steps(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(0)
        self.dialog.move_down()

        self.dialog.listing.selection_clear(0, tk.END)
        self.dialog.listing.selection_set(sorted(self.dialog.profiles).index("Solo"))
        with mock.patch.object(app_module, "messagebox") as box:
            box.askyesno.return_value = False
            self.dialog._on_profile_select()

        self.assertEqual(self.dialog.selected, "Sequence")
        self.assertEqual(self.dialog_keys(), ["b", "a", "c"])
        self.assertTrue(self.dialog.unsaved_changes())
        self.assertEqual(self.stored_keys(), ["a", "b", "c"])
        self.assertEqual(self.dialog.listing.curselection(), (0,))
        self.assertIn("Unsaved changes", self.dialog.state_var.get())

    def test_save_current_asks_before_replacing_staged_steps(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(0)
        self.dialog.move_down()
        self.app.input_type_var.set("Keyboard")
        self.app.key_var.set("Enter")

        with mock.patch.object(app_module, "messagebox") as box:
            box.askyesno.return_value = False
            self.dialog.save_current()

        self.assertEqual(
            box.askyesno.call_args.args[1],
            "Save current drops the staged steps of 'Sequence' for this action?",
        )
        self.assertEqual(self.stored_keys(), ["a", "b", "c"])
        self.assertEqual(self.dialog_keys(), ["b", "a", "c"])

    def test_save_current_asks_before_shrinking_a_saved_sequence(self):
        self.app.input_type_var.set("Keyboard")
        self.app.key_var.set("Enter")
        self.dialog.select_profile("Sequence")

        with mock.patch.object(app_module, "messagebox") as box:
            box.askyesno.return_value = True
            self.dialog.save_current()

        self.assertEqual(
            box.askyesno.call_args.args[1],
            "Save current replaces the 3 steps of 'Sequence' with this action?",
        )
        self.assertEqual(self.stored_keys(), ["enter"])

    def test_the_window_manager_close_asks_like_the_close_button(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(2)
        self.dialog.remove_step()

        with mock.patch.object(app_module, "messagebox") as box:
            box.askyesno.return_value = False
            self.root.tk.call(self.dialog.win.protocol("WM_DELETE_WINDOW"))

        self.assertTrue(self.dialog.win.winfo_exists())
        self.assertEqual(self.dialog_keys(), ["a", "b"])
        self.assertEqual(self.stored_keys(), ["a", "b", "c"])

    def test_save_current_asks_about_staged_steps_under_a_new_name(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(0)
        self.dialog.move_down()
        self.app.input_type_var.set("Keyboard")
        self.app.key_var.set("Enter")
        self.dialog.name_var.set("Fresh")

        with mock.patch.object(app_module, "messagebox") as box:
            box.askyesno.return_value = False
            self.dialog.save_current()

        self.assertEqual(
            box.askyesno.call_args.args[1],
            "Save current drops the staged steps of 'Sequence' for this action?",
        )
        self.assertNotIn("Fresh", profiles_module.load_profiles())
        self.assertEqual(self.dialog_keys(), ["b", "a", "c"])
        self.assertTrue(self.dialog.unsaved_changes())

    def test_saving_after_a_start_does_not_requeue_the_sequence(self):
        self.dialog.select_profile("Sequence")
        self.dialog.load_profile()
        self.dialog.select_step(0)
        self.dialog.move_down()
        with mock.patch.object(app_module, "PressEngine"):
            self.app._start()
        self.assertEqual(self.app.pending_actions, [])

        self.dialog.save_steps()

        self.assertEqual(self.app.pending_actions, [])
        self.assertEqual(self.stored_keys(), ["b", "a", "c"])

    def test_saving_a_loaded_profile_requeues_the_new_order(self):
        self.dialog.select_profile("Sequence")
        self.dialog.load_profile()
        self.assertEqual(
            [step["key"] for step in self.app.pending_actions], ["a", "b", "c"]
        )

        self.dialog.select_step(0)
        self.dialog.move_down()
        self.dialog.save_steps()

        self.assertEqual([step["key"] for step in self.app.pending_actions], ["b", "a", "c"])

    def test_editing_a_step_in_place_shows_up_as_unsaved(self):
        self.dialog.select_profile("Sequence")

        self.dialog.steps[0]["key"] = "z"

        self.assertTrue(self.dialog.unsaved_changes())
        self.assertEqual([step["key"] for step in self.dialog.saved_steps], ["a", "b", "c"])

    def test_an_unmapped_key_is_named_rather_than_called_a(self):
        self.dialog.select_profile("Sequence")

        label = describe_step(0, {"input_type": "keyboard", "key": "f13"})

        self.assertEqual(label, "1. Key F13")

    def test_add_action_says_when_it_saved_staged_edits_too(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(0)
        self.dialog.move_down()
        self.app.input_type_var.set("Keyboard")
        self.app.key_var.set("Enter")

        self.dialog.add_action()

        self.assertEqual(
            self.app.status_var.get(),
            "Action added to Sequence - staged step changes were saved too",
        )
        self.assertFalse(self.dialog.unsaved_changes())


class ProfileStepDelayDialogTests(unittest.TestCase):
    """The step editor's delay field: it stages like every other edit."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Tk display unavailable: %s" % exc)
        self.addCleanup(self.root.destroy)
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        patcher = mock.patch.multiple(
            profiles_module,
            PROFILE_DIR=self.directory,
            PROFILE_FILE=self.directory / "profiles.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        profiles_module.save_profiles(
            {
                "Sequence": {
                    "actions": [self.step("a"), self.step("b"), self.step("c")]
                },
                "Solo": {"actions": [self.step("d")]},
            }
        )
        with mock.patch.object(app_module.AutoClickerApp, "_start_hotkey_listener"), \
             mock.patch.object(app_module.AutoClickerApp, "_check_for_updates"):
            self.app = app_module.AutoClickerApp(self.root)
        self.dialog = app_module.ProfileDialog(self.app)
        self.addCleanup(self._close_dialog)

    def _close_dialog(self):
        try:
            self.dialog.win.destroy()
        except tk.TclError:
            pass

    def step(self, key):
        return settings_to_action(PressSettings(input_type="keyboard", key=key))

    def stored_delays(self, name="Sequence"):
        return [step.get("delay_ms") for step in profiles_module.load_profiles()[name]["actions"]]

    def reseed(self, saved):
        """Replace what is on disk and let the dialog's library follow it."""
        profiles_module.save_profiles(saved)
        self.dialog.profiles = profiles_module.load_profiles()
        self.dialog.names.set(tuple(sorted(self.dialog.profiles)))

    def test_a_new_delay_is_staged_and_only_Save_steps_writes_it(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(1)
        self.dialog.delay_var.set("2000")

        self.dialog.apply_delay()

        self.assertEqual(self.dialog.steps[1]["delay_ms"], 2000)
        self.assertTrue(self.dialog.unsaved_changes())
        self.assertIn("Unsaved changes", self.dialog.state_var.get())
        self.assertEqual(self.dialog.step_list.get(1), "2. Key B · then waits 2000 ms")
        self.assertEqual(self.stored_delays(), [None, None, None])

        self.dialog.save_steps()

        self.assertFalse(self.dialog.unsaved_changes())
        self.assertEqual(self.stored_delays(), [None, 2000, None])
        self.assertIn("on disk: 3 steps", self.dialog.state_var.get())

    def test_staging_a_delay_leaves_the_snapshot_and_the_disk_alone(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(0)
        self.dialog.delay_var.set("500")

        self.dialog.apply_delay()

        self.assertTrue(self.dialog.unsaved_changes())
        self.assertNotIn("delay_ms", self.dialog.profiles["Sequence"]["actions"][0])
        self.assertNotIn("delay_ms", self.dialog.saved_steps[0])
        raw = json.loads((self.directory / "profiles.json").read_text(encoding="utf-8"))
        self.assertEqual([step.get("delay_ms") for step in raw["Sequence"]["actions"]], [None, None, None])

    def test_the_entry_shows_the_delay_of_the_selected_step(self):
        self.reseed(
            {"Sequence": {"actions": [dict(self.step("a"), delay_ms=750), self.step("b")]}}
        )
        self.dialog.select_profile("Sequence")

        self.dialog.select_step(0)
        self.assertEqual(self.dialog.delay_var.get(), "750")
        self.dialog.select_step(1)
        self.assertEqual(self.dialog.delay_var.get(), "")

    def test_a_blank_field_clears_the_delay(self):
        self.reseed(
            {"Sequence": {"actions": [dict(self.step("a"), delay_ms=750), self.step("b")]}}
        )
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(0)

        self.dialog.delay_var.set("")
        self.dialog.apply_delay()
        self.dialog.save_steps()

        self.assertNotIn("delay_ms", profiles_module.load_profiles()["Sequence"]["actions"][0])
        self.assertEqual(self.dialog.step_list.get(0), "1. Key A")

    def test_an_invalid_delay_keeps_its_own_message(self):
        self.dialog.select_profile("Sequence")
        self.dialog.select_step(0)

        with mock.patch.object(app_module, "messagebox") as box:
            self.dialog.delay_var.set("soon")
            self.dialog.apply_delay()
            self.dialog.delay_var.set("-1")
            self.dialog.apply_delay()

        messages = [call.args[1] for call in box.showerror.call_args_list]
        self.assertEqual(
            messages,
            [
                "Step delay must be a whole number of milliseconds from 0 to 60000.",
                "Step delay must be between 0 and 60000 milliseconds.",
            ],
        )
        self.assertFalse(self.dialog.unsaved_changes())
        self.assertEqual(self.stored_delays(), [None, None, None])

    def test_applying_a_delay_with_no_step_selected_says_so(self):
        self.dialog.select_profile("Sequence")
        self.dialog.delay_var.set("2000")

        with mock.patch.object(app_module, "messagebox") as box:
            self.dialog.apply_delay()

        self.assertEqual(
            box.showwarning.call_args.args[1], "Select the step to give a delay first."
        )
        box.showerror.assert_not_called()
        self.assertFalse(self.dialog.unsaved_changes())

    def test_saving_a_loaded_profile_requeues_the_delays(self):
        self.dialog.select_profile("Sequence")
        self.dialog.load_profile()
        self.dialog.select_step(0)
        self.dialog.delay_var.set("2000")
        self.dialog.apply_delay()

        self.dialog.save_steps()

        self.assertEqual(
            [step.get("delay_ms") for step in self.app.pending_actions],
            [2000, None, None],
        )
        self.assertEqual(self.stored_delays(), [2000, None, None])

    def test_saving_after_a_start_does_not_requeue_a_delayed_sequence(self):
        self.dialog.select_profile("Sequence")
        self.dialog.load_profile()
        self.dialog.select_step(0)
        self.dialog.delay_var.set("2000")
        self.dialog.apply_delay()
        with mock.patch.object(app_module, "PressEngine"):
            self.app._start()

        self.dialog.save_steps()

        self.assertEqual(self.app.pending_actions, [])
        self.assertEqual(self.stored_delays(), [2000, None, None])

    def test_loading_a_single_delayed_step_keeps_it_in_the_queue(self):
        self.reseed({"Solo": {"actions": [dict(self.step("d"), delay_ms=1500)]}})
        self.dialog.select_profile("Solo")

        self.dialog.load_profile()

        self.assertEqual(
            [step.get("delay_ms") for step in self.app.pending_actions], [1500]
        )

    def test_loading_a_single_plain_step_leaves_the_queue_empty(self):
        self.dialog.select_profile("Solo")

        self.dialog.load_profile()

        self.assertEqual(self.app.pending_actions, [])


class StopAfterValidationTests(unittest.TestCase):
    def test_a_blank_field_means_no_limit(self):
        self.assertIsNone(checked_stop_after(""))
        self.assertIsNone(checked_stop_after("   "))
        self.assertIsNone(checked_stop_after("0"))

    def test_accepts_the_whole_range(self):
        self.assertEqual(checked_stop_after("1"), 1)
        self.assertEqual(checked_stop_after(" 45 "), 45)
        self.assertEqual(checked_stop_after("1440"), 1440)

    def test_non_numeric_has_its_own_message(self):
        for raw in ("soon", "2.5", "45 min"):
            with self.assertRaises(InvalidSettings) as raised:
                checked_stop_after(raw)
            self.assertEqual(
                str(raised.exception),
                "Stop after must be a whole number of minutes from 0 to 1440.",
            )

    def test_range_has_its_own_message(self):
        for raw in ("-1", "1441", "100000"):
            with self.assertRaises(InvalidSettings) as raised:
                checked_stop_after(raw)
            self.assertEqual(
                str(raised.exception),
                "Stop after must be between 0 and 1440 minutes.",
            )


class DurationLabelTests(unittest.TestCase):
    def test_seconds_under_a_minute(self):
        self.assertEqual(describe_duration(0), "0 s")
        self.assertEqual(describe_duration(45), "45 s")

    def test_whole_minutes(self):
        self.assertEqual(describe_duration(60), "1 min")
        self.assertEqual(describe_duration(2700), "45 min")

    def test_fractional_minutes(self):
        self.assertEqual(describe_duration(90), "1.5 min")


class RunProgressLabelTests(unittest.TestCase):
    def test_a_sequence_names_the_step_and_the_total(self):
        self.assertEqual(run_progress(2, 5), "Step 2 of 5")
        self.assertEqual(run_progress(1, 2), "Step 1 of 2")

    def test_a_single_action_names_no_position(self):
        self.assertEqual(run_progress(1, 1), "")

    def test_an_empty_sequence_never_reads_step_zero_of_zero(self):
        self.assertEqual(run_progress(0, 0), "")
        self.assertEqual(run_progress(1, 0), "")

    def test_an_index_outside_the_run_is_clamped_to_it(self):
        self.assertEqual(run_progress(0, 5), "Step 1 of 5")
        self.assertEqual(run_progress(6, 5), "Step 5 of 5")
        self.assertEqual(run_progress(-3, 4), "Step 1 of 4")

    def test_the_status_line_carries_the_step_beside_the_count(self):
        self.assertEqual(
            running_status(12, 2, 5), "Running · Step 2 of 5 · 12 actions"
        )
        self.assertEqual(running_status(3, 1, 1), "Running · 3 actions")


class ConfigStopAfterTests(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        patcher = mock.patch.multiple(
            config_module,
            CONFIG_DIR=self.directory,
            CONFIG_FILE=self.directory / "config.json",
            LEGACY_CONFIG_FILE=self.directory / "legacy.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_saved_limit_restores_on_the_next_launch(self):
        saved = config_module.load_config()
        saved["stop_after_min"] = "45"
        config_module.save_config(saved)

        self.assertEqual(config_module.load_config()["stop_after_min"], "45")

    def test_defaults_start_with_no_limit(self):
        self.assertEqual(config_module.DEFAULTS["stop_after_min"], "0")

    def test_config_saved_before_the_limit_key_still_loads(self):
        (self.directory / "config.json").write_text(
            json.dumps({"input_type": "mouse", "ms": "250", "start_delay_s": "5"}),
            encoding="utf-8",
        )

        restored = config_module.load_config()

        self.assertEqual(restored["ms"], "250")
        self.assertEqual(restored["start_delay_s"], "5")
        self.assertEqual(restored["stop_after_min"], "0")


class StopAfterAppTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Tk display unavailable: %s" % exc)
        self.addCleanup(self.root.destroy)
        with mock.patch.object(app_module.AutoClickerApp, "_start_hotkey_listener"), \
             mock.patch.object(app_module.AutoClickerApp, "_check_for_updates"):
            self.app = app_module.AutoClickerApp(self.root)

    def test_limit_reaches_the_engine_on_start(self):
        self.app.stop_after_var.set("45")

        with mock.patch.object(app_module, "PressEngine") as engine_class:
            self.app._start()

        self.assertEqual(self.app.settings.stop_after_seconds, 2700.0)
        self.assertEqual(engine_class.call_args.args[0].stop_after_seconds, 2700.0)

    def test_a_blank_limit_leaves_the_repeat_until_stopped_run_unbounded(self):
        self.app.stop_after_var.set("")

        with mock.patch.object(app_module, "PressEngine") as engine_class:
            self.app._start()

        self.assertEqual(engine_class.call_args.args[0].stop_after_seconds, 0.0)

    def test_out_of_range_limit_is_reported_by_its_own_message(self):
        self.app.stop_after_var.set("1441")

        with mock.patch.object(app_module, "messagebox") as box, \
             mock.patch.object(app_module, "PressEngine") as engine_class:
            self.app._start()

        self.assertEqual(
            box.showerror.call_args.args[1],
            "Stop after must be between 0 and 1440 minutes.",
        )
        engine_class.assert_not_called()

    def test_non_numeric_limit_is_reported_by_its_own_message(self):
        self.app.stop_after_var.set("soon")

        with mock.patch.object(app_module, "messagebox") as box, \
             mock.patch.object(app_module, "PressEngine") as engine_class:
            self.app._start()

        self.assertEqual(
            box.showerror.call_args.args[1],
            "Stop after must be a whole number of minutes from 0 to 1440.",
        )
        engine_class.assert_not_called()

    def test_macro_playback_ignores_an_invalid_limit(self):
        self.app.stop_after_var.set("soon")
        self.app.last_macro = [{"kind": "key", "key": "a", "action": "press", "at": 0.0}]

        with mock.patch.object(app_module, "messagebox") as box, \
             mock.patch.object(app_module.macro, "MacroPlayer") as player:
            self.app._play_macro()

        box.showerror.assert_not_called()
        player.assert_called_once()

    def test_the_field_follows_the_repeat_mode(self):
        self.app.repeat_mode_var.set("until")
        self.app._refresh_repeat_fields()
        self.assertFalse(self.app.stop_after_spin.instate(["disabled"]))

        self.app.repeat_mode_var.set("count")
        self.app._refresh_repeat_fields()
        self.assertTrue(self.app.stop_after_spin.instate(["disabled"]))

    def test_the_status_line_names_the_limit_that_ended_the_run(self):
        self.app.stop_after_var.set("45")
        with mock.patch.object(app_module, "PressEngine"):
            self.app._start()

        self.app.queue.put(("limit", 2700))
        self.app.queue.put(("done", 120))
        self.app._poll_queue()

        self.assertEqual(
            self.app.status_var.get(), "Stopped · 45 min limit · 120 actions"
        )

    def test_a_manual_stop_keeps_the_plain_status_line(self):
        with mock.patch.object(app_module, "PressEngine"):
            self.app._start()

        self.app.queue.put(("done", 1))
        self.app._poll_queue()

        self.assertEqual(self.app.status_var.get(), "Stopped · 1 actions")

    def test_a_later_run_does_not_inherit_the_last_runs_limit_note(self):
        self.app.queue.put(("limit", 2700))
        self.app.queue.put(("done", 12))
        self.app._poll_queue()
        self.assertEqual(
            self.app.status_var.get(), "Stopped · 45 min limit · 12 actions"
        )

        with mock.patch.object(app_module, "PressEngine"):
            self.app._start()
        self.app.queue.put(("done", 3))
        self.app._poll_queue()

        self.assertEqual(self.app.status_var.get(), "Stopped · 3 actions")

    def test_the_summary_names_the_limit_only_while_repeating_until_stopped(self):
        self.app.stop_after_var.set("45")
        self.app.repeat_mode_var.set("until")
        self.app._update_summary()
        self.assertIn("until you stop it, at most 45 min", self.app.summary_var.get())

        self.app.repeat_mode_var.set("count")
        self.app.repeat_count_var.set("3")
        self.app._update_summary()
        self.assertIn("3 times", self.app.summary_var.get())
        self.assertNotIn("at most", self.app.summary_var.get())

    def test_an_invalid_limit_does_not_block_saving_an_action(self):
        self.app.stop_after_var.set("soon")

        action = self.app._current_action()

        self.assertEqual(action["input_type"], "mouse")
        self.assertNotIn("stop_after_seconds", action)

    def test_an_out_of_range_limit_does_not_block_saving_an_action(self):
        self.app.stop_after_var.set("9999")

        self.assertEqual(self.app._current_action()["input_type"], "mouse")

    def test_the_limit_round_trips_through_the_saved_config(self):
        self.app.stop_after_var.set("90")
        saved = self.app._collect_config()

        self.assertEqual(saved["stop_after_min"], "90")

        self.app.stop_after_var.set("0")
        self.app.config = dict(saved)
        self.app._apply_config()

        self.assertEqual(self.app.stop_after_var.get(), "90")


class ProfileNameHelperTests(unittest.TestCase):
    def test_a_free_name_is_kept(self):
        self.assertEqual(profiles_module.unique_profile_name({}, "Chores"), "Chores")

    def test_a_taken_name_gets_the_next_number(self):
        stored = {"Chores": {}, "Chores (2)": {}}
        self.assertEqual(
            profiles_module.unique_profile_name(stored, "Chores"), "Chores (3)"
        )

    def test_a_blank_name_falls_back_to_one_that_reads(self):
        self.assertEqual(profiles_module.unique_profile_name({}, "  "), "Converted macro")
        self.assertEqual(
            profiles_module.unique_profile_name({"Converted macro": {}}, ""),
            "Converted macro (2)",
        )


class MacroConvertAppTests(unittest.TestCase):
    """Convert to profile turns the take into steps and opens them as a draft."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Tk display unavailable: %s" % exc)
        self.addCleanup(self.root.destroy)
        with mock.patch.object(app_module.AutoClickerApp, "_start_hotkey_listener"), \
             mock.patch.object(app_module.AutoClickerApp, "_check_for_updates"):
            self.app = app_module.AutoClickerApp(self.root)

    def press_release(self, key="a", held=90):
        return [
            {"type": "key", "action": "press", "key": key, "delay_ms": 0},
            {"type": "key", "action": "release", "key": key, "delay_ms": held},
        ]

    def scrolls(self, count):
        return [
            {"type": "scroll", "x": 0, "y": 0, "dx": 0, "dy": -1, "delay_ms": 5}
            for _index in range(count)
        ]

    def test_nothing_recorded_warns_before_any_dialog(self):
        self.app.last_macro = []

        with mock.patch.object(app_module, "messagebox") as box, \
             mock.patch.object(app_module, "ProfileDialog") as dialog:
            self.app._convert_macro()

        self.assertEqual(box.showwarning.call_args.args[1], "Record or load a macro first.")
        dialog.assert_not_called()

    def test_a_recording_of_only_scrolls_warns_and_counts_them(self):
        self.app.last_macro = self.scrolls(4)

        with mock.patch.object(app_module, "messagebox") as box, \
             mock.patch.object(app_module, "ProfileDialog") as dialog:
            self.app._convert_macro()

        message = box.showwarning.call_args.args[1]
        self.assertIn("no clicks or key presses", message)
        self.assertIn("4 scroll events could not be converted", message)
        dialog.assert_not_called()

    def test_the_steps_are_staged_under_the_macro_name(self):
        self.app.last_macro = self.press_release()
        self.app.last_macro_name = "Morning routine"

        with mock.patch.object(app_module, "ProfileDialog") as dialog:
            self.app._convert_macro()

        staged_name, steps = dialog.call_args.kwargs["staged"]
        self.assertEqual(staged_name, "Morning routine")
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0]["key"], "a")
        self.assertTrue(steps[0]["hold_mode"])

    def test_an_unnamed_take_is_staged_under_a_readable_default(self):
        self.app.last_macro = self.press_release()
        self.app.last_macro_name = ""

        with mock.patch.object(app_module, "ProfileDialog") as dialog:
            self.app._convert_macro()

        self.assertEqual(dialog.call_args.kwargs["staged"][0], "Recorded macro")

    def test_the_report_rides_along_with_the_dialog(self):
        self.app.last_macro = self.press_release() + self.scrolls(12)

        with mock.patch.object(app_module, "ProfileDialog") as dialog:
            self.app._convert_macro()

        self.assertIn(
            "12 scroll events could not be converted",
            dialog.call_args.kwargs["note"],
        )

    def test_a_converted_step_carries_every_action_card_field(self):
        self.app.last_macro = self.press_release()

        with mock.patch.object(app_module, "ProfileDialog") as dialog:
            self.app._convert_macro()

        converted = dialog.call_args.kwargs["staged"][1][0]
        self.assertEqual(
            set(converted), set(settings_to_action(PressSettings()))
        )


class MacroConvertDialogTests(unittest.TestCase):
    """The converted steps land in the editor's working list, not on disk."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Tk display unavailable: %s" % exc)
        self.addCleanup(self.root.destroy)
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        patcher = mock.patch.multiple(
            profiles_module,
            PROFILE_DIR=self.directory,
            PROFILE_FILE=self.directory / "profiles.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        profiles_module.save_profiles(
            {
                "Recorded macro": {
                    "actions": [
                        settings_to_action(PressSettings(input_type="keyboard", key="z"))
                    ]
                }
            }
        )
        with mock.patch.object(app_module.AutoClickerApp, "_start_hotkey_listener"), \
             mock.patch.object(app_module.AutoClickerApp, "_check_for_updates"):
            self.app = app_module.AutoClickerApp(self.root)
        self.steps, self.report = macro_module.convert_to_steps(
            [
                {"type": "key", "action": "press", "key": "a", "delay_ms": 0},
                {"type": "key", "action": "release", "key": "a", "delay_ms": 90},
                {"type": "scroll", "x": 0, "y": 0, "dx": 0, "dy": -1, "delay_ms": 10},
            ]
        )
        self.dialog = app_module.ProfileDialog(
            self.app, staged=("Recorded macro", self.steps), note=self.report.summary()
        )
        self.addCleanup(self._close_dialog)

    def _close_dialog(self):
        try:
            self.dialog.win.destroy()
        except tk.TclError:
            pass

    def test_the_draft_gets_a_name_no_stored_profile_holds(self):
        self.assertEqual(self.dialog.selected, "Recorded macro (2)")
        self.assertEqual(self.dialog.name_var.get(), "Recorded macro (2)")

    def test_the_working_list_is_a_copy_of_the_conversion(self):
        self.assertEqual(self.dialog.steps, self.steps)
        self.assertIsNot(self.dialog.steps, self.steps)
        self.assertIsNot(self.dialog.steps[0], self.steps[0])

    def test_the_draft_counts_as_unsaved_work(self):
        self.assertTrue(self.dialog.unsaved_changes())

    def test_nothing_is_written_until_save_steps(self):
        stored = profiles_module.load_profiles()

        self.assertEqual(list(stored), ["Recorded macro"])
        self.assertEqual(
            [step["key"] for step in stored["Recorded macro"]["actions"]], ["z"]
        )

    def test_the_report_shows_over_the_step_list(self):
        self.assertIn(
            "1 scroll event could not be converted", self.dialog.preview_var.get()
        )

    def test_save_steps_writes_the_new_profile_and_leaves_the_old_one_alone(self):
        self.dialog.save_steps()

        stored = profiles_module.load_profiles()
        self.assertEqual(sorted(stored), ["Recorded macro", "Recorded macro (2)"])
        self.assertEqual(
            [step["key"] for step in stored["Recorded macro"]["actions"]], ["z"]
        )
        saved = stored["Recorded macro (2)"]["actions"]
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["key"], "a")
        self.assertTrue(saved[0]["hold_mode"])
        self.assertFalse(self.dialog.unsaved_changes())
        self.assertEqual(self.dialog.step_list.get(0), "1. Key A · hold 90 ms")


class ConvertedSingleStepLoadTests(unittest.TestCase):
    """A one-step profile runs the key it stores, not whatever the card defaults to."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Tk display unavailable: %s" % exc)
        self.addCleanup(self.root.destroy)
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        patcher = mock.patch.multiple(
            profiles_module,
            PROFILE_DIR=self.directory,
            PROFILE_FILE=self.directory / "profiles.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        profiles_module.save_profiles({})
        with mock.patch.object(app_module.AutoClickerApp, "_start_hotkey_listener"), \
             mock.patch.object(app_module.AutoClickerApp, "_check_for_updates"):
            self.app = app_module.AutoClickerApp(self.root)

    def recordable_keys(self):
        """Every key name a recording can hold: the named keys and plain characters."""
        names = set(macro_module._SPECIAL_KEYS.values())
        names.update("abz09")
        return sorted(names)

    def loaded_key(self):
        """The key the engine would receive for the profile just loaded."""
        settings = self.app._collect_settings()
        if self.app.pending_actions:
            return [step["key"] for step in self.app.pending_actions], None
        return [settings.key], settings.hold_duration_seconds

    def test_every_recorded_key_reaches_the_engine(self):
        for key in self.recordable_keys():
            with self.subTest(key=key):
                steps, _report = macro_module.convert_to_steps(
                    [
                        {"type": "key", "action": "press", "key": key, "delay_ms": 0},
                        {"type": "key", "action": "release", "key": key, "delay_ms": 90},
                    ]
                )
                profiles_module.save_profiles(
                    profiles_module.with_steps({}, "Converted", steps)
                )
                dialog = app_module.ProfileDialog(self.app)
                self.addCleanup(dialog.win.destroy)
                dialog.select_profile("Converted")

                dialog.load_profile()

                self.assertEqual(self.loaded_key()[0], [key])

    def test_a_step_the_card_cannot_name_is_not_written_into_the_card(self):
        step = settings_to_action(PressSettings(input_type="keyboard", key="media_play"))
        step["hold_mode"] = True
        step["hold_duration_seconds"] = 0.09
        profiles_module.save_profiles(profiles_module.with_steps({}, "Converted", [step]))
        dialog = app_module.ProfileDialog(self.app)
        self.addCleanup(dialog.win.destroy)
        dialog.select_profile("Converted")
        self.app.key_var.set("B")

        dialog.load_profile()

        keyed, _hold = self.loaded_key()
        self.assertEqual(keyed, ["media_play"])
        self.assertEqual(self.app.key_var.get(), "B")
        self.assertIn("step 1 runs from the sequence", self.app.status_var.get())

    def test_a_step_the_card_can_name_still_fills_the_card(self):
        step = settings_to_action(PressSettings(input_type="keyboard", key="ctrl"))
        profiles_module.save_profiles(profiles_module.with_steps({}, "Converted", [step]))
        dialog = app_module.ProfileDialog(self.app)
        self.addCleanup(dialog.win.destroy)
        dialog.select_profile("Converted")

        dialog.load_profile()

        self.assertEqual(self.app.key_var.get(), "Ctrl")
        self.assertEqual(self.loaded_key()[0], ["ctrl"])

    def test_a_one_step_profile_keeps_its_hold_duration(self):
        steps, _report = macro_module.convert_to_steps(
            [
                {"type": "key", "action": "press", "key": "a", "delay_ms": 0},
                {"type": "key", "action": "release", "key": "a", "delay_ms": 250},
            ]
        )
        profiles_module.save_profiles(profiles_module.with_steps({}, "Converted", steps))
        dialog = app_module.ProfileDialog(self.app)
        self.addCleanup(dialog.win.destroy)
        dialog.select_profile("Converted")

        dialog.load_profile()

        keyed, hold = self.loaded_key()
        self.assertEqual(keyed, ["a"])
        self.assertAlmostEqual(hold, 0.25)


class VersionTests(unittest.TestCase):
    def test_app_reports_the_version_the_updater_checks(self):
        self.assertEqual(updater.CURRENT_VERSION, "2.0.14")
        self.assertEqual(APP_NAME, "AutoKeyPresser 2.0.14")


class UpdaterTests(unittest.TestCase):
    def test_version_comparison(self):
        self.assertTrue(updater.is_newer("v2.1"))
        self.assertFalse(updater.is_newer("v2.0"))
        self.assertFalse(updater.is_newer("v1.9"))
        self.assertFalse(updater.is_newer("not-a-version"))

    def test_windows_installer_asset(self):
        release = {"assets": [{"name": "AutoKeyPresser-Setup.exe", "browser_download_url": "url"}]}
        with mock.patch.object(updater.platform, "system", return_value="Windows"):
            self.assertEqual(updater.installer_asset(release), "url")

class StartupNoticeTests(unittest.TestCase):
    """The notice window itself: one per launch, dismissible, and silent otherwise."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Tk display unavailable: %s" % exc)
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        with mock.patch.object(app_module.AutoClickerApp, "_start_hotkey_listener"), \
             mock.patch.object(app_module.AutoClickerApp, "_check_for_updates"):
            self.app = app_module.AutoClickerApp(self.root)

    def notices(self):
        self.root.update_idletasks()
        return [w for w in self.root.winfo_children() if isinstance(w, tk.Toplevel)]

    def test_an_unsupported_session_opens_one_dismissible_notice(self):
        notice = preflight.Preflight(preflight.UNSUPPORTED, preflight.WAYLAND_MESSAGE)
        with mock.patch.object(app_module.preflight, "startup_notice", return_value=notice):
            self.app._check_input_support()

        windows = self.notices()
        self.assertEqual(len(windows), 1)
        window = windows[0]
        self.assertEqual(window.title(), preflight.TITLE)

        buttons = [
            w for w in window.winfo_children()[0].winfo_children() if isinstance(w, ttk.Button)
        ]
        self.assertEqual([button.cget("text") for button in buttons], ["Dismiss"])
        buttons[0].invoke()

        self.root.update_idletasks()
        self.assertFalse(window.winfo_exists())
        self.assertEqual(self.notices(), [])

    def test_a_supported_session_opens_nothing(self):
        with mock.patch.object(app_module.preflight, "startup_notice", return_value=None):
            self.app._check_input_support()

        self.assertEqual(self.notices(), [])


class HotkeyParsingTests(unittest.TestCase):
    """A stored hotkey reads as one combination, or is named as unreadable."""

    def test_modifiers_come_back_in_one_order(self):
        self.assertEqual(parse_hotkey("Alt+Ctrl+5"), ("Ctrl+Alt", "5"))
        self.assertEqual(parse_hotkey("ctrl+alt+shift+h"), ("Ctrl+Alt+Shift", "H"))

    def test_a_plain_key_needs_no_modifier(self):
        self.assertEqual(parse_hotkey(" F9 "), ("None", "F9"))
        self.assertEqual(parse_hotkey("page up"), ("None", "Page Up"))

    def test_a_profile_binding_needs_a_modifier_for_a_typed_key(self):
        self.assertEqual(parse_profile_hotkey("Ctrl+F9"), ("Ctrl", "F9"))
        self.assertEqual(parse_profile_hotkey("F9"), ("None", "F9"))
        for raw in ("A", "5", "Space", "Esc"):
            with self.assertRaises(InvalidHotkey) as raised:
                parse_profile_hotkey(raw)
            self.assertEqual(
                str(raised.exception),
                "%s needs a modifier, or it would fire while you type" % raw,
            )

    def test_an_unknown_key_is_named(self):
        with self.assertRaises(InvalidHotkey) as raised:
            parse_hotkey("Ctrl+Nope")
        self.assertEqual(
            str(raised.exception), "'Nope' is not a key this app can bind"
        )

    def test_an_unknown_modifier_is_named(self):
        with self.assertRaises(InvalidHotkey) as raised:
            parse_hotkey("Hyper+5")
        self.assertEqual(
            str(raised.exception), "'Hyper' is not a modifier this app can bind"
        )

    def test_an_empty_part_is_named(self):
        for raw in ("Ctrl+", "", "Ctrl++5"):
            with self.assertRaises(InvalidHotkey):
                parse_hotkey(raw)

    def test_a_value_that_is_not_text_is_named(self):
        with self.assertRaises(InvalidHotkey) as raised:
            parse_hotkey(7)
        self.assertEqual(str(raised.exception), "only text can be a hotkey")

    def test_a_pair_reads_the_way_the_picker_shows_it(self):
        self.assertEqual(hotkey_label("Ctrl+Alt", "5"), "Ctrl+Alt+5")
        self.assertEqual(hotkey_label("None", "F9"), "F9")


class ProfileHotkeyPlanTests(unittest.TestCase):
    """The plan names every binding that will not be registered."""

    def test_an_empty_profile_adds_nothing(self):
        self.assertEqual(profile_hotkey_plan("<f6>", {"Night": {"actions": []}}), ({}, []))

    def test_the_toggle_hotkey_is_always_taken(self):
        bindings, notices = profile_hotkey_plan(
            "<ctrl>+<f6>",
            {
                "Toggle": {"hotkey": "Ctrl+F6"},
                "Night": {"hotkey": "Ctrl+Alt+5"},
            },
        )
        self.assertEqual(bindings, {"<ctrl>+<alt>+5": "Night"})
        self.assertEqual(
            notices,
            [
                "Profile 'Toggle' wants Ctrl+F6, which is already taken by "
                "the quick-toggle hotkey."
            ],
        )

    def test_a_bare_function_key_binds(self):
        self.assertEqual(
            profile_hotkey_plan("<f6>", {"Night": {"hotkey": "F9"}}),
            ({"<f9>": "Night"}, []),
        )

    def test_a_bare_typed_key_is_left_out_by_name(self):
        self.assertEqual(
            profile_hotkey_plan("<f6>", {"Night": {"hotkey": "A"}}),
            (
                {},
                [
                    "Profile 'Night' has no usable hotkey: A needs a modifier, "
                    "or it would fire while you type."
                ],
            ),
        )

    def test_a_stored_f12_is_left_to_the_emergency_stop(self):
        self.assertEqual(
            profile_hotkey_plan("<f6>", {"Night": {"hotkey": "F12"}}),
            (
                {},
                [
                    "Profile 'Night' wants F12, which is already taken by "
                    "the F12 emergency stop."
                ],
            ),
        )

    def test_the_first_profile_in_name_order_keeps_a_shared_hotkey(self):
        bindings, notices = profile_hotkey_plan(
            "<f6>",
            {
                "Bravo": {"hotkey": "ctrl+alt+5"},
                "Alpha": {"hotkey": "Ctrl+Alt+5"},
            },
        )
        self.assertEqual(bindings, {"<ctrl>+<alt>+5": "Alpha"})
        self.assertEqual(
            notices,
            [
                "Profile 'Bravo' wants Ctrl+Alt+5, which is already taken by profile 'Alpha'."
            ],
        )

    def test_an_unreadable_hotkey_is_named_and_the_rest_still_bind(self):
        bindings, notices = profile_hotkey_plan(
            "<f6>",
            {
                "Broken": {"hotkey": "Ctrl+Nope"},
                "Good": {"hotkey": "Ctrl+F9"},
                "Odd": {"hotkey": 7},
            },
        )
        self.assertEqual(bindings, {"<ctrl>+<f9>": "Good"})
        self.assertEqual(
            notices,
            [
                "Profile 'Broken' has no usable hotkey: 'Nope' is not a key this app can bind.",
                "Profile 'Odd' has no usable hotkey: only text can be a hotkey.",
            ],
        )


class FakeHotkeyListener:
    """Stands in for pynput's GlobalHotKeys so a test can read what was bound."""

    def __init__(self, mapping):
        self.mapping = mapping
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True


class HotkeyAppTestCase(unittest.TestCase):
    """An app on a temporary profiles and config file, with a recorded hotkey listener."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Tk display unavailable: %s" % exc)
        self.addCleanup(self.root.destroy)
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        patcher = mock.patch.multiple(
            profiles_module,
            PROFILE_DIR=self.directory,
            PROFILE_FILE=self.directory / "profiles.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        config_patcher = mock.patch.multiple(
            config_module,
            CONFIG_DIR=self.directory,
            CONFIG_FILE=self.directory / "config.json",
            LEGACY_CONFIG_FILE=self.directory / "legacy.json",
        )
        config_patcher.start()
        self.addCleanup(config_patcher.stop)
        self.listeners = []
        fake_pynput = mock.MagicMock()
        fake_pynput.keyboard.GlobalHotKeys = self._record_listener
        pynput_patcher = mock.patch.dict(sys.modules, {"pynput": fake_pynput})
        pynput_patcher.start()
        self.addCleanup(pynput_patcher.stop)
        with mock.patch.object(app_module.AutoClickerApp, "_check_for_updates"):
            self.app = app_module.AutoClickerApp(self.root)
        self.addCleanup(self.app._stop_hotkey_listener)

    def _record_listener(self, mapping):
        listener = FakeHotkeyListener(mapping)
        self.listeners.append(listener)
        return listener

    def step(self, key):
        return settings_to_action(PressSettings(input_type="keyboard", key=key))

    def start_with(self, saved):
        """Register the listener against saved, without touching the file."""
        with mock.patch.object(app_module, "load_profiles", return_value=saved):
            self.app._stop_hotkey_listener()
            self.app._start_hotkey_listener()
        return self.app.hotkey_listener

    def stored_hotkey(self, name):
        return profiles_module.load_profiles()[name].get("hotkey")

    def live(self):
        return self.app.hotkey_listener

    def press(self, combo, listener=None):
        """Fire one registered callback, then let the UI thread drain the queue."""
        (listener or self.live()).mapping[combo]()

    def queued(self):
        messages = []
        while not self.app.queue.empty():
            messages.append(self.app.queue.get_nowait())
        return messages


class ProfileHotkeyRegistrationTests(HotkeyAppTestCase):
    """What the pynput listener is asked to bind, and what it refuses."""

    def test_stored_profile_hotkeys_become_listener_bindings(self):
        listener = self.start_with(
            {
                "Night": {"actions": [self.step("a")], "hotkey": "Ctrl+Alt+5"},
                "Dawn": {"actions": [self.step("b")], "hotkey": "Ctrl+F9"},
            }
        )

        self.assertEqual(
            sorted(listener.mapping),
            ["<ctrl>+<alt>+5", "<ctrl>+<f9>", "<f12>", "<f6>"],
        )
        self.assertEqual(
            self.app.profile_hotkeys,
            {"<ctrl>+<alt>+5": "Night", "<ctrl>+<f9>": "Dawn"},
        )
        self.assertTrue(listener.started)

    def test_every_callback_posts_and_only_f12_touches_the_engine(self):
        listener = self.start_with(
            {"Night": {"actions": [self.step("a")], "hotkey": "Ctrl+F9"}}
        )

        with mock.patch.object(self.app, "_toggle") as toggle, \
             mock.patch.object(self.app, "_emergency_stop") as ui_stop, \
             mock.patch.object(self.app, "_start_profile") as start, \
             mock.patch.object(self.app, "_stop") as stop:
            self.press("<f6>", listener)
            self.press("<ctrl>+<f9>", listener)
            self.assertEqual(
                self.queued(),
                [("toggle", None), ("profile_hotkey", "Night")],
            )

            self.press("<f12>", listener)

        toggle.assert_not_called()
        ui_stop.assert_not_called()
        start.assert_not_called()
        stop.assert_called_once()
        self.assertEqual(self.queued(), [("emergency_stop", None)])

    def test_a_hotkey_already_on_the_toggle_is_skipped_and_names_it(self):
        self.app.config["hotkey_mod"] = "Ctrl"
        self.app.config["hotkey_key"] = "F6"

        listener = self.start_with(
            {"Night": {"actions": [self.step("a")], "hotkey": "Ctrl+F6"}}
        )

        self.assertEqual(self.app.profile_hotkeys, {})
        self.assertEqual(sorted(listener.mapping), ["<ctrl>+<f6>", "<f12>"])
        self.assertEqual(
            self.app.profile_hotkey_notices,
            [
                "Profile 'Night' wants Ctrl+F6, which is already taken by "
                "the quick-toggle hotkey."
            ],
        )

    def test_f12_is_never_bound_to_a_profile(self):
        listener = self.start_with({"Night": {"actions": [self.step("a")], "hotkey": "F12"}})

        self.assertEqual(self.app.profile_hotkeys, {})
        self.assertEqual(
            self.app.profile_hotkey_notices,
            [
                "Profile 'Night' wants F12, which is already taken by "
                "the F12 emergency stop."
            ],
        )
        with mock.patch.object(self.app, "_stop") as stop:
            self.press("<f12>", listener)
        stop.assert_called_once()
        self.assertEqual(self.queued(), [("emergency_stop", None)])

    def test_a_duplicate_between_profiles_names_the_owner(self):
        listener = self.start_with(
            {
                "Alpha": {"actions": [self.step("a")], "hotkey": "Ctrl+Alt+5"},
                "Bravo": {"actions": [self.step("b")], "hotkey": "ctrl+alt+5"},
            }
        )

        self.assertEqual(self.app.profile_hotkeys, {"<ctrl>+<alt>+5": "Alpha"})
        self.assertEqual(
            self.app.profile_hotkey_notices,
            [
                "Profile 'Bravo' wants Ctrl+Alt+5, which is already taken by "
                "profile 'Alpha'."
            ],
        )
        self.assertTrue(listener.started)

    def test_a_hand_edited_hotkey_cannot_take_the_rest_down(self):
        listener = self.start_with(
            {
                "Broken": {"actions": [self.step("a")], "hotkey": "Ctrl+Nope"},
                "Good": {"actions": [self.step("b")], "hotkey": "Ctrl+F9"},
                "Odd": {"actions": [self.step("c")], "hotkey": 7},
            }
        )

        self.assertEqual(self.app.profile_hotkeys, {"<ctrl>+<f9>": "Good"})
        self.assertTrue(listener.started)
        self.assertEqual(len(self.app.profile_hotkey_notices), 2)
        joined = "\n".join(self.app.profile_hotkey_notices)
        self.assertIn("Profile 'Broken' has no usable hotkey", joined)
        self.assertIn("Profile 'Odd' has no usable hotkey", joined)

    def test_the_skipped_bindings_are_reported_to_the_user(self):
        self.start_with(
            {
                "Alpha": {"actions": [self.step("a")], "hotkey": "Ctrl+F9"},
                "Bravo": {"actions": [self.step("b")], "hotkey": "Ctrl+F9"},
            }
        )

        with mock.patch.object(app_module, "messagebox") as box:
            self.app._report_profile_hotkeys()

        self.assertEqual(
            box.showwarning.call_args.args[1],
            "Profile 'Bravo' wants Ctrl+F9, which is already taken by profile 'Alpha'.",
        )
        self.assertEqual(self.app.status_var.get(), "1 profile hotkey skipped")

    def test_nothing_is_reported_when_every_binding_registered(self):
        self.start_with({"Night": {"actions": [self.step("a")], "hotkey": "Ctrl+F9"}})

        with mock.patch.object(app_module, "messagebox") as box:
            self.app._report_profile_hotkeys()

        box.showwarning.assert_not_called()

    def test_a_failed_registration_is_tried_again_on_the_next_change(self):
        failing = mock.MagicMock()
        failing.keyboard.GlobalHotKeys.side_effect = RuntimeError("no key grab")

        with mock.patch.dict(sys.modules, {"pynput": failing}), \
             mock.patch.object(app_module, "messagebox"):
            self.app._start_hotkey_listener()
        self.assertIsNone(self.app.hotkey_listener)
        self.assertEqual(self.app.profile_hotkeys, {})

        with mock.patch.object(
            app_module,
            "load_profiles",
            return_value={"Night": {"actions": [self.step("a")], "hotkey": "Ctrl+F9"}},
        ):
            self.app._sync_profile_hotkeys()

        self.assertIn("<ctrl>+<f9>", self.app.hotkey_listener.mapping)

    def test_a_failed_registration_is_retried_without_a_profile_hotkey(self):
        failing = mock.MagicMock()
        failing.keyboard.GlobalHotKeys.side_effect = RuntimeError("no key grab")

        with mock.patch.dict(sys.modules, {"pynput": failing}), \
             mock.patch.object(app_module, "messagebox"):
            self.app._stop_hotkey_listener()
            self.app._start_hotkey_listener()
        self.assertIsNone(self.app.hotkey_listener)

        self.app._sync_profile_hotkeys()

        self.assertIsNotNone(self.app.hotkey_listener)
        self.assertEqual(sorted(self.app.hotkey_listener.mapping), ["<f12>", "<f6>"])


class ProfileHotkeyNoticeTests(HotkeyAppTestCase):
    """The skipped-binding box is parented, and never opened behind a dialog."""

    def skipped(self):
        return self.start_with(
            {"Broken": {"actions": [self.step("a")], "hotkey": "Ctrl+Nope"}}
        )

    def test_the_warning_is_parented_to_the_window(self):
        self.skipped()

        with mock.patch.object(app_module, "messagebox") as box:
            self.app._announce_profile_hotkeys()

        self.assertIs(box.showwarning.call_args.kwargs["parent"], self.app.root)
        self.assertEqual(box.showwarning.call_args.args[0], APP_NAME)

    def test_a_dialog_that_holds_the_grab_gets_no_box_behind_it(self):
        self.skipped()
        dialog = app_module.ProfileDialog(self.app)
        self.addCleanup(dialog.win.destroy)

        with mock.patch.object(app_module, "messagebox") as box:
            self.app._announce_profile_hotkeys()

        box.showwarning.assert_not_called()
        self.assertEqual(self.app.status_var.get(), "1 profile hotkey skipped")


class ProfileHotkeyRunTests(HotkeyAppTestCase):
    """A profile started by its hotkey runs, and F12 still stops it."""

    def test_a_profile_hotkey_starts_the_stored_sequence(self):
        saved = {"Night": {"actions": [self.step("a"), self.step("b")], "hotkey": "Ctrl+F9"}}
        listener = self.start_with(saved)

        with mock.patch.object(app_module, "load_profiles", return_value=saved), \
             mock.patch.object(app_module, "PressEngine") as engine_class:
            self.press("<ctrl>+<f9>", listener)
            self.app._poll_queue()

        engine_class.return_value.start.assert_called_once()
        self.assertEqual([step["key"] for step in self.app.settings.actions], ["a", "b"])
        self.assertEqual(self.app.pending_actions, [])
        self.assertEqual(self.app.run_state_var.get(), "RUNNING")
        self.assertEqual(self.app.key_var.get(), "A")

    def test_f12_stops_the_run_before_the_pump_runs(self):
        saved = {"Night": {"actions": [self.step("a"), self.step("b")], "hotkey": "Ctrl+F9"}}
        listener = self.start_with(saved)

        with mock.patch.object(app_module, "load_profiles", return_value=saved), \
             mock.patch.object(app_module, "PressEngine") as engine_class:
            self.press("<ctrl>+<f9>", listener)
            self.app._poll_queue()
            # A modal opened from a queue handler holds the pump here; the stop
            # must not wait for it.
            self.press("<f12>", listener)
            engine_class.return_value.stop.assert_called_once()
            self.assertEqual(
                self.app.status_var.get(), "Running · Step 1 of 2 · 0 actions"
            )

            self.app._poll_queue()

        self.assertEqual(self.app.status_var.get(), "Emergency stop")

    def test_f12_stops_a_profile_started_by_its_hotkey(self):
        saved = {"Night": {"actions": [self.step("a"), self.step("b")], "hotkey": "Ctrl+F9"}}
        listener = self.start_with(saved)

        with mock.patch.object(app_module, "load_profiles", return_value=saved), \
             mock.patch.object(app_module, "PressEngine") as engine_class:
            self.press("<ctrl>+<f9>", listener)
            self.app._poll_queue()
            self.press("<f12>", listener)
            self.app._poll_queue()

        engine_class.return_value.start.assert_called_once()
        self.assertTrue(engine_class.return_value.stop.called)
        self.assertEqual(self.app.status_var.get(), "Emergency stop")
        self.assertEqual(self.app.run_state_var.get(), "ATTENTION")
        self.assertIn("Start automation", self.app.start_button.cget("text"))

    def test_a_hotkey_during_a_run_does_not_arm_the_next_start(self):
        saved = {"Night": {"actions": [self.step("b"), self.step("c")], "hotkey": "Ctrl+F9"}}
        listener = self.start_with(saved)

        with mock.patch.object(app_module, "load_profiles", return_value=saved), \
             mock.patch.object(app_module, "PressEngine") as engine_class:
            self.press("<ctrl>+<f9>", listener)
            self.app._poll_queue()
            self.press("<ctrl>+<f9>", listener)
            self.app._poll_queue()

        engine_class.assert_called_once()
        self.assertEqual(self.app.pending_actions, [])
        self.assertEqual(
            [step["key"] for step in self.app.settings.actions], ["b", "c"]
        )
        self.assertEqual(
            self.app.status_var.get(),
            "Already running - stop it before starting 'Night'",
        )

    def test_a_hotkey_for_a_profile_without_steps_says_so(self):
        listener = self.start_with({"Night": {"actions": [], "hotkey": "Ctrl+F9"}})

        with mock.patch.object(app_module, "PressEngine") as engine_class:
            self.press("<ctrl>+<f9>", listener)
            self.app._poll_queue()

        engine_class.assert_not_called()
        self.assertEqual(self.app.status_var.get(), "'Night' has no steps to run")

    def test_a_profile_whose_actions_are_not_a_list_says_so(self):
        saved = {"Night": {"actions": "oops", "hotkey": "Ctrl+F9"}}
        listener = self.start_with(saved)

        with mock.patch.object(app_module, "load_profiles", return_value=saved), \
             mock.patch.object(app_module, "PressEngine") as engine_class:
            self.press("<ctrl>+<f9>", listener)
            self.app._poll_queue()

        engine_class.assert_not_called()
        self.assertEqual(self.app.status_var.get(), "'Night' has no steps to run")

    def test_the_pump_still_delivers_after_a_bad_profile(self):
        saved = {"Night": {"actions": 5, "hotkey": "Ctrl+F9"}}
        listener = self.start_with(saved)

        with mock.patch.object(app_module, "load_profiles", return_value=saved):
            self.press("<ctrl>+<f9>", listener)
            self.app._poll_queue()

        self.app.queue.put(("done", 3))
        self.app._poll_queue()

        self.assertEqual(self.app.status_var.get(), "Stopped · 3 actions")

    def test_one_raising_message_does_not_stop_the_queue_pump(self):
        with mock.patch.object(
            self.app, "_start_profile", side_effect=RuntimeError("boom")
        ), mock.patch.object(self.app.root, "after") as after:
            self.app.queue.put(("profile_hotkey", "Night"))
            with self.assertRaises(RuntimeError):
                self.app._poll_queue()

        after.assert_called_once_with(80, self.app._poll_queue)


class RunProgressStatusTests(HotkeyAppTestCase):
    """The status line names the step a sequence is on while it runs."""

    def start_sequence(self, keys=("a", "b", "c")):
        with mock.patch.object(app_module, "PressEngine"):
            self.app.pending_actions = [self.step(key) for key in keys]
            self.app._start()

    def test_a_sequence_names_its_first_step_before_the_first_action(self):
        self.start_sequence()

        self.assertEqual(self.app.status_var.get(), "Running · Step 1 of 3 · 0 actions")

    def test_the_status_message_moves_the_line_to_the_step_it_ran(self):
        self.start_sequence()

        self.app.queue.put(("status", 2, 3, 3))
        self.app._poll_queue()

        self.assertEqual(self.app.status_var.get(), "Running · Step 3 of 3 · 2 actions")

    def test_the_step_moves_before_the_count_when_a_drag_is_in_flight(self):
        self.start_sequence()

        # The pre-press emit names the step that is blocking, with the count
        # that has landed so far, so a drag reads as step 2 for its whole travel.
        self.app.queue.put(("status", 1, 2, 3))
        self.app._poll_queue()
        self.assertEqual(self.app.status_var.get(), "Running · Step 2 of 3 · 1 actions")

        self.app.queue.put(("status", 2, 2, 3))
        self.app._poll_queue()
        self.assertEqual(self.app.status_var.get(), "Running · Step 2 of 3 · 2 actions")

    def test_the_line_returns_to_step_one_when_the_next_cycle_starts(self):
        self.start_sequence()

        self.app.queue.put(("status", 3, 3, 3))
        self.app.queue.put(("status", 4, 1, 3))
        self.app._poll_queue()

        self.assertEqual(self.app.status_var.get(), "Running · Step 1 of 3 · 4 actions")

    def test_a_single_action_keeps_the_plain_count_only_line(self):
        with mock.patch.object(app_module, "PressEngine"):
            self.app.pending_actions = []
            self.app._start()
        self.assertEqual(self.app.status_var.get(), "Running · 0 actions")

        # The engine still reports 1 of 1; there is no position to place.
        self.app.queue.put(("status", 1, 1, 1))
        self.app._poll_queue()

        self.assertEqual(self.app.status_var.get(), "Running · 1 actions")

    def test_the_step_clause_clears_when_the_run_stops(self):
        self.start_sequence()

        self.app.queue.put(("status", 4, 2, 3))
        self.app.queue.put(("done", 4))
        self.app._poll_queue()

        self.assertEqual(self.app.status_var.get(), "Stopped · 4 actions")


class ProfileHotkeyDialogTests(HotkeyAppTestCase):
    """The dialog's hotkey field stages like every other edit and names clashes."""

    def setUp(self):
        super().setUp()
        profiles_module.save_profiles(
            {
                "Sequence": {"actions": [self.step("a"), self.step("b")]},
                "Taken": {"actions": [self.step("c")], "hotkey": "Ctrl+Alt+9"},
            }
        )
        self.dialog = app_module.ProfileDialog(self.app)
        self.addCleanup(self._close_dialog)

    def _close_dialog(self):
        try:
            self.dialog.win.destroy()
        except tk.TclError:
            pass

    def test_a_new_hotkey_is_staged_and_only_save_steps_writes_it(self):
        self.dialog.select_profile("Sequence")

        self.dialog.hotkey_mod_var.set("Ctrl")
        self.dialog.hotkey_key_var.set("5")

        self.assertTrue(self.dialog.unsaved_changes())
        self.assertIn("Unsaved changes", self.dialog.state_var.get())
        self.assertNotIn("hotkey", self.dialog.profiles["Sequence"])
        self.assertIsNone(self.stored_hotkey("Sequence"))

        self.dialog.save_steps()

        self.assertFalse(self.dialog.unsaved_changes())
        self.assertEqual(self.stored_hotkey("Sequence"), "Ctrl+5")
        self.assertEqual(
            [step["key"] for step in profiles_module.load_profiles()["Sequence"]["actions"]],
            ["a", "b"],
        )
        self.assertIn("starts with Ctrl+5", self.dialog.state_var.get())

    def test_the_stored_hotkey_fills_the_fields(self):
        self.dialog.select_profile("Taken")

        self.assertEqual(self.dialog.staged_hotkey(), ("Ctrl+Alt", "9"))
        self.assertIn("starts with Ctrl+Alt+9", self.dialog.state_var.get())

    def test_a_clash_with_another_profile_is_named_and_not_written(self):
        self.dialog.select_profile("Sequence")
        self.dialog.hotkey_mod_var.set("Ctrl+Alt")
        self.dialog.hotkey_key_var.set("9")

        with mock.patch.object(app_module, "messagebox") as box:
            self.dialog.save_steps()

        self.assertEqual(
            box.showerror.call_args.args[1],
            "Ctrl+Alt+9 is already used by profile 'Taken'.",
        )
        self.assertIsNone(self.stored_hotkey("Sequence"))
        self.assertTrue(self.dialog.unsaved_changes())

    def test_f12_is_refused_in_the_dialog_too(self):
        self.dialog.select_profile("Sequence")
        self.dialog.hotkey_mod_var.set("None")
        self.dialog.hotkey_key_var.set("F12")

        with mock.patch.object(app_module, "messagebox") as box:
            self.dialog.save_steps()

        self.assertEqual(
            box.showerror.call_args.args[1],
            "F12 is reserved as the emergency stop.",
        )
        self.assertIsNone(self.stored_hotkey("Sequence"))

    def test_a_bare_key_is_refused_in_the_dialog(self):
        self.dialog.select_profile("Sequence")
        self.dialog.hotkey_mod_var.set("None")
        self.dialog.hotkey_key_var.set("A")

        with mock.patch.object(app_module, "messagebox") as box:
            self.dialog.save_steps()

        self.assertEqual(
            box.showerror.call_args.args[1],
            "A needs a modifier of its own. Pick Ctrl, Alt, or Shift with it.",
        )
        self.assertIsNone(self.stored_hotkey("Sequence"))

    def test_the_toggle_hotkey_is_refused_in_the_dialog(self):
        self.dialog.select_profile("Sequence")
        self.dialog.hotkey_mod_var.set("None")
        self.dialog.hotkey_key_var.set("F6")

        with mock.patch.object(app_module, "messagebox") as box:
            self.dialog.save_steps()

        self.assertEqual(
            box.showerror.call_args.args[1],
            "F6 is the quick-toggle hotkey. Pick another combination.",
        )

    def test_clearing_the_key_removes_the_stored_hotkey(self):
        self.dialog.select_profile("Taken")

        self.dialog.hotkey_key_var.set("None")
        self.assertTrue(self.dialog.unsaved_changes())
        self.dialog.save_steps()

        self.assertNotIn("hotkey", profiles_module.load_profiles()["Taken"])
        self.assertEqual(
            [step["key"] for step in profiles_module.load_profiles()["Taken"]["actions"]],
            ["c"],
        )

    def test_an_unreadable_stored_hotkey_reads_as_no_hotkey_and_is_visible(self):
        profiles_module.save_profiles(
            {"Odd": {"actions": [self.step("d")], "hotkey": "Ctrl+Nope"}}
        )
        self.dialog.profiles = profiles_module.load_profiles()
        self.dialog.names.set(tuple(sorted(self.dialog.profiles)))

        self.dialog.select_profile("Odd")

        self.assertIsNone(self.dialog.staged_hotkey())
        self.assertFalse(self.dialog.unsaved_changes())
        self.assertIn("stored hotkey unusable", self.dialog.state_var.get())

    def test_saving_another_profile_keeps_a_stored_hotkey(self):
        self.dialog.select_profile("Taken")
        self.dialog.add_action()

        self.assertEqual(self.stored_hotkey("Taken"), "Ctrl+Alt+9")

    def test_save_profile_writes_the_staged_hotkey(self):
        self.dialog.select_profile("Taken")
        self.dialog.hotkey_key_var.set("8")
        self.assertTrue(self.dialog.unsaved_changes())

        with mock.patch.object(app_module, "messagebox") as box:
            self.dialog.save_current()

        box.askyesno.assert_not_called()
        self.assertEqual(self.stored_hotkey("Taken"), "Ctrl+Alt+8")
        self.assertEqual(self.dialog.staged_hotkey(), ("Ctrl+Alt", "8"))
        self.assertFalse(self.dialog.unsaved_changes())
        self.assertIn("<ctrl>+<alt>+8", self.app.hotkey_listener.mapping)

    def test_save_profile_refuses_a_clashing_hotkey(self):
        self.dialog.select_profile("Sequence")
        self.dialog.hotkey_mod_var.set("Ctrl+Alt")
        self.dialog.hotkey_key_var.set("9")

        with mock.patch.object(app_module, "messagebox") as box:
            self.dialog.save_current()

        self.assertEqual(
            box.showerror.call_args.args[1],
            "Ctrl+Alt+9 is already used by profile 'Taken'.",
        )
        self.assertIsNone(self.stored_hotkey("Sequence"))
        self.assertTrue(self.dialog.unsaved_changes())

    def test_save_profile_clears_a_hotkey_the_row_dropped(self):
        self.dialog.select_profile("Taken")

        self.dialog.hotkey_key_var.set("None")
        self.dialog.save_current()

        self.assertNotIn("hotkey", profiles_module.load_profiles()["Taken"])
        self.assertNotIn("<ctrl>+<alt>+9", self.app.hotkey_listener.mapping)


class ProfileHotkeyLifecycleTests(HotkeyAppTestCase):
    """Add, edit, rename, and delete re-register the set without leaking a listener."""

    def setUp(self):
        super().setUp()
        self.dialog = app_module.ProfileDialog(self.app)
        self.addCleanup(self._close_dialog)

    def _close_dialog(self):
        try:
            self.dialog.win.destroy()
        except tk.TclError:
            pass

    def reseed(self, saved):
        profiles_module.save_profiles(saved)
        self.dialog.profiles = profiles_module.load_profiles()
        self.dialog.names.set(tuple(sorted(self.dialog.profiles)))

    def add_hotkey(self, name, mod, key):
        self.dialog.select_profile(name)
        self.dialog.hotkey_mod_var.set(mod)
        self.dialog.hotkey_key_var.set(key)
        self.dialog.save_steps()

    def assert_single_live_listener(self, combos):
        live = self.live()
        self.assertIs(live, self.listeners[-1])
        self.assertEqual(sorted(live.mapping), sorted(combos))
        for listener in self.listeners[:-1]:
            self.assertTrue(listener.stopped)

    def test_adding_a_hotkey_registers_it_and_retires_the_old_listener(self):
        self.reseed({"Night": {"actions": [self.step("a")]}})

        self.add_hotkey("Night", "Ctrl", "F9")

        self.assertEqual(self.stored_hotkey("Night"), "Ctrl+F9")
        self.assert_single_live_listener(["<ctrl>+<f9>", "<f12>", "<f6>"])
        self.assertEqual(self.app.profile_hotkeys, {"<ctrl>+<f9>": "Night"})

    def test_editing_steps_alone_does_not_rebuild_the_listener(self):
        self.reseed({"Night": {"actions": [self.step("a")], "hotkey": "Ctrl+F9"}})
        self.app._sync_profile_hotkeys()
        count = len(self.listeners)

        self.dialog.select_profile("Night")
        self.dialog.steps = self.dialog.steps + [self.step("b")]
        self.dialog.save_steps()

        self.assertEqual(len(self.listeners), count)
        self.assertIs(self.live(), self.listeners[-1])

    def test_changing_a_hotkey_moves_the_binding(self):
        self.reseed({"Night": {"actions": [self.step("a")], "hotkey": "Ctrl+F9"}})
        self.app._sync_profile_hotkeys()

        self.add_hotkey("Night", "Ctrl+Alt", "5")

        self.assertEqual(self.stored_hotkey("Night"), "Ctrl+Alt+5")
        self.assert_single_live_listener(["<ctrl>+<alt>+5", "<f12>", "<f6>"])

    def test_renaming_a_profile_leaves_no_dead_binding(self):
        self.reseed({"Night": {"actions": [self.step("a")], "hotkey": "Ctrl+F9"}})
        self.app._sync_profile_hotkeys()

        with mock.patch.object(app_module, "messagebox", **{"askyesno.return_value": True}):
            self.dialog.select_profile("Night")
            self.dialog.delete_profile()
        self.reseed({"Dawn": {"actions": [self.step("a")]}})
        self.add_hotkey("Dawn", "Ctrl", "F9")

        self.assertEqual(
            profiles_module.load_profiles().keys(), {"Dawn"}
        )
        self.assert_single_live_listener(["<ctrl>+<f9>", "<f12>", "<f6>"])
        self.assertEqual(self.app.profile_hotkeys, {"<ctrl>+<f9>": "Dawn"})

    def test_deleting_a_profile_drops_its_binding(self):
        self.reseed({"Night": {"actions": [self.step("a")], "hotkey": "Ctrl+F9"}})
        self.app._sync_profile_hotkeys()

        with mock.patch.object(app_module, "messagebox", **{"askyesno.return_value": True}):
            self.dialog.select_profile("Night")
            self.dialog.delete_profile()

        self.assert_single_live_listener(["<f12>", "<f6>"])
        self.assertEqual(self.app.profile_hotkeys, {})
        self.assertEqual(profiles_module.load_profiles(), {})


class DragValidationTests(unittest.TestCase):
    def test_builds_the_stored_payload(self):
        self.assertEqual(
            checked_drag(" 400 ", "200", "250"),
            {"to_x": 400, "to_y": 200, "duration_ms": 250},
        )

    def test_rejects_anything_that_is_not_a_whole_number(self):
        for values in (("far", "200", "300"), ("400", "", "300"), ("400", "200", "soon")):
            with self.assertRaises(InvalidSettings):
                checked_drag(*values)

    def test_never_accepts_a_travel_of_zero_or_past_the_maximum(self):
        for milliseconds in ("0", "-50", "60001"):
            with self.assertRaises(InvalidSettings):
                checked_drag("400", "200", milliseconds)

    def test_the_drag_mode_label_maps_to_a_mouse_action(self):
        self.assertEqual(input_type_for("Drag"), "mouse")
        self.assertEqual(mode_for("mouse", drag=True), "Drag")
        self.assertEqual(mode_for("mouse"), "Mouse")


class DragStepLabelTests(unittest.TestCase):
    def drag_action(self, **overrides):
        settings = PressSettings(
            input_type="mouse",
            mouse_button="left",
            use_fixed_position=True,
            fixed_x=100,
            fixed_y=200,
            drag={"to_x": 400, "to_y": 200, "duration_ms": 400},
        )
        for key, value in overrides.items():
            setattr(settings, key, value)
        return settings_to_action(settings)

    def test_a_drag_step_names_both_points_the_button_and_the_travel(self):
        self.assertEqual(
            describe_step(2, self.drag_action()),
            "3. Drag Left button (100, 200) → (400, 200) · 400 ms travel",
        )

    def test_a_drag_step_keeps_its_own_delay_suffix(self):
        action = self.drag_action()
        action["delay_ms"] = 2000

        self.assertEqual(
            describe_step(0, action),
            "1. Drag Left button (100, 200) → (400, 200) · 400 ms travel · then waits 2000 ms",
        )

    def test_a_drag_does_not_report_a_hold_it_replaces(self):
        action = self.drag_action(hold_mode=True)

        self.assertNotIn("hold", describe_step(0, action))

    def test_a_step_without_the_key_is_still_a_click(self):
        action = self.drag_action()
        del action["drag"]

        self.assertEqual(describe_step(0, action), "1. Mouse Left single click, at (100, 200)")


class DragProfileTests(unittest.TestCase):
    def setUp(self):
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        patcher = mock.patch.multiple(
            profiles_module,
            PROFILE_DIR=self.directory,
            PROFILE_FILE=self.directory / "profiles.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def drag_action(self):
        return settings_to_action(
            PressSettings(
                input_type="mouse",
                mouse_button="left",
                use_fixed_position=True,
                fixed_x=100,
                fixed_y=200,
                drag={"to_x": 400, "to_y": 200, "duration_ms": 400},
            )
        )

    def test_a_drag_step_round_trips_through_a_profile(self):
        action = self.drag_action()
        profiles_module.save_profiles({"Slider": {"actions": [action]}})

        restored = profiles_module.load_profiles()["Slider"]["actions"][0]

        self.assertEqual(restored, action)
        self.assertEqual(restored["input_type"], "mouse")
        self.assertEqual(
            restored["drag"], {"to_x": 400, "to_y": 200, "duration_ms": 400}
        )
        self.assertEqual(profiles_module.drag_spec(restored), (400, 200, 0.4))

    def test_a_lone_drag_the_card_can_express_runs_from_the_card(self):
        action = self.drag_action()

        self.assertTrue(profiles_module.action_fits_card(action))
        self.assertEqual(profiles_module.sequence_actions([action]), [])

    def test_a_drag_sequence_is_queued_step_for_step(self):
        actions = [self.drag_action(), self.drag_action()]

        queued = profiles_module.sequence_actions(actions)

        self.assertEqual(queued, actions)
        self.assertEqual(
            profiles_module.drag_spec(queued[1]), (400, 200, 0.4)
        )

    def test_a_profile_written_before_drag_loads_and_runs_as_a_click(self):
        legacy = {
            "input_type": "mouse",
            "mouse_button": "right",
            "key": "a",
            "modifiers": [],
            "click_type": "double",
            "use_fixed_position": True,
            "fixed_x": 12,
            "fixed_y": 34,
            "hold_mode": False,
            "hold_duration_seconds": 0.05,
            "randomize_interval": False,
            "random_min_seconds": 0.05,
            "random_max_seconds": 0.15,
        }
        profiles_module.save_profiles({"Old": {"actions": [legacy]}})

        restored = profiles_module.load_profiles()["Old"]["actions"][0]

        self.assertEqual(restored, legacy)
        self.assertIsNone(profiles_module.drag_spec(restored))
        self.assertTrue(profiles_module.action_fits_card(restored))
        self.assertEqual(
            describe_step(0, restored), "1. Mouse Right double click, at (12, 34)"
        )

    def test_a_hand_written_drag_the_card_cannot_reproduce_stays_queued(self):
        step = {
            "input_type": "mouse",
            "mouse_button": "left",
            "use_fixed_position": False,
            "fixed_x": 0,
            "fixed_y": 0,
            "drag": {"to_x": 10, "to_y": 10, "duration_ms": 100},
        }

        self.assertFalse(profiles_module.action_fits_card(step))
        self.assertEqual(profiles_module.sequence_actions([step]), [step])

    def test_a_travel_the_card_field_cannot_hold_is_not_a_card_step(self):
        """A drag the card would refuse at Start must not be vouched for here."""
        step = {
            "input_type": "mouse",
            "mouse_button": "left",
            "use_fixed_position": True,
            "fixed_x": 100,
            "fixed_y": 200,
            "drag": {"to_x": 400, "to_y": 200, "duration_ms": 0},
        }

        self.assertFalse(profiles_module.action_fits_card(step))
        self.assertEqual(profiles_module.sequence_actions([step]), [step])

    def test_an_unreadable_drag_payload_is_the_click_it_was(self):
        for payload in (None, {}, "far", {"to_x": "a"}, {"to_y": 2, "duration_ms": 10}):
            step = {"input_type": "mouse", "drag": payload}
            self.assertIsNone(profiles_module.drag_spec(step), payload)
            self.assertTrue(profiles_module.action_fits_card(step), payload)

    def test_a_hand_edited_travel_is_clamped_to_what_a_drag_can_mean(self):
        step = {"input_type": "mouse", "drag": {"to_x": 1, "to_y": 2, "duration_ms": 999999}}
        self.assertEqual(profiles_module.drag_spec(step), (1, 2, 60.0))

        negative = {"input_type": "mouse", "drag": {"to_x": 1, "to_y": 2, "duration_ms": -5}}
        self.assertEqual(profiles_module.drag_spec(negative), (1, 2, 0.0))


class DragCardTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Tk display unavailable: %s" % exc)
        self.addCleanup(self.root.destroy)
        with mock.patch.object(app_module.AutoClickerApp, "_start_hotkey_listener"), \
             mock.patch.object(app_module.AutoClickerApp, "_check_for_updates"):
            self.app = app_module.AutoClickerApp(self.root)
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        self.app.input_type_var.set("Drag")
        self.app._refresh_action_fields()
        self.app.x_var.set("100")
        self.app.y_var.set("200")
        self.app.drag_x_var.set("400")
        self.app.drag_y_var.set("200")
        self.app.drag_duration_var.set("400")

    def test_the_card_collects_a_drag_step_from_its_own_fields(self):
        action = self.app._current_action()

        self.assertEqual(action["input_type"], "mouse")
        self.assertTrue(action["use_fixed_position"])
        self.assertEqual(action["fixed_x"], 100)
        self.assertEqual(action["fixed_y"], 200)
        self.assertEqual(
            action["drag"], {"to_x": 400, "to_y": 200, "duration_ms": 400}
        )
        # The card and the step list agree about what would be saved.
        self.assertEqual(
            describe_step(0, action),
            "1. Drag Left button (100, 200) → (400, 200) · 400 ms travel",
        )

    def test_choosing_drag_mode_makes_the_start_a_fixed_point(self):
        self.app.cursor_mode_var.set("current")

        self.app._refresh_action_fields()

        self.assertEqual(self.app.cursor_mode_var.get(), "pick")

    def test_a_drag_reaches_the_engine_on_start(self):
        with mock.patch.object(app_module, "PressEngine") as engine_class:
            self.app._start()

        passed = engine_class.call_args.args[0]
        self.assertEqual(passed.drag, {"to_x": 400, "to_y": 200, "duration_ms": 400})
        self.assertEqual((passed.fixed_x, passed.fixed_y), (100, 200))
        self.assertTrue(passed.use_fixed_position)

    def test_travel_of_zero_is_refused_with_its_own_message(self):
        self.app.drag_duration_var.set("0")

        with mock.patch.object(app_module, "messagebox") as box, \
             mock.patch.object(app_module, "PressEngine") as engine_class:
            self.app._start()

        self.assertEqual(
            box.showerror.call_args.args[1],
            "Drag travel must be between 1 and 60000 milliseconds.",
        )
        engine_class.assert_not_called()

    def test_macro_playback_ignores_an_invalid_drag_travel(self):
        self.app.drag_duration_var.set("0")
        self.app.last_macro = [{"kind": "key", "key": "a", "action": "press", "at": 0.0}]

        with mock.patch.object(app_module, "messagebox") as box, \
             mock.patch.object(app_module.macro, "MacroPlayer") as player:
            self.app._play_macro()

        box.showerror.assert_not_called()
        player.assert_called_once()

    def test_a_hotkey_start_does_not_fill_the_card_with_a_step_it_would_refuse(self):
        """The hotkey path is the second reader of a hand-edited profile."""
        stored = {
            "input_type": "mouse",
            "mouse_button": "left",
            "use_fixed_position": True,
            "fixed_x": 100,
            "fixed_y": 200,
            "drag": {"to_x": 400, "to_y": 200, "duration_ms": 0},
        }
        with mock.patch.multiple(
            profiles_module,
            PROFILE_DIR=self.directory,
            PROFILE_FILE=self.directory / "profiles.json",
        ):
            profiles_module.save_profiles({"Odd": {"actions": [stored]}})
            with mock.patch.object(app_module, "messagebox") as box, \
                 mock.patch.object(app_module, "PressEngine") as engine_class:
                self.app._start_profile("Odd")

        box.showerror.assert_not_called()
        engine_class.assert_called_once()
        # The stored step reaches the engine untouched, so the travel of 0 is
        # the engine's business, not a reason to refuse the profile.
        self.assertEqual(engine_class.call_args.args[0].actions, [stored])
        # Nothing was written into the card for it.
        self.assertEqual(
            self.app.drag_duration_var.get(), str(profiles_module.DRAG_DEFAULT_MS)
        )

    def test_the_config_remembers_a_drag_and_comes_back_to_it(self):
        with mock.patch.multiple(
            config_module,
            CONFIG_DIR=self.directory,
            CONFIG_FILE=self.directory / "config.json",
            LEGACY_CONFIG_FILE=self.directory / "legacy.json",
        ):
            saved = self.app._collect_config()
            self.assertEqual(
                saved["drag"], {"to_x": "400", "to_y": "200", "duration_ms": "400"}
            )
            config_module.save_config(saved)
            self.app.input_type_var.set("Mouse")
            self.app.config = config_module.load_config()
            self.app._apply_config()

        self.assertEqual(self.app.input_type_var.get(), "Drag")
        self.assertEqual(self.app.drag_x_var.get(), "400")
        self.assertEqual(self.app.drag_duration_var.get(), "400")

    def test_a_mouse_card_saves_no_drag_payload(self):
        self.app.input_type_var.set("Mouse")
        self.app._refresh_action_fields()

        saved = self.app._collect_config()

        self.assertEqual(saved["drag"], {})
        self.assertEqual(mode_for(saved["input_type"], bool(saved["drag"])), "Mouse")

    def test_a_drag_step_loads_back_into_the_card_that_saved_it(self):
        action = self.app._current_action()
        self.app.input_type_var.set("Mouse")
        self.app.drag_x_var.set("0")
        self.app.drag_y_var.set("0")
        self.app.drag_duration_var.set("50")

        self.app._apply_action(action)

        self.assertEqual(self.app.input_type_var.get(), "Drag")
        self.assertEqual(self.app.drag_x_var.get(), "400")
        self.assertEqual(self.app.drag_y_var.get(), "200")
        self.assertEqual(self.app.drag_duration_var.get(), "400")
        self.assertEqual(self.app._current_action()["drag"], action["drag"])


if __name__ == "__main__":
    unittest.main()


class ThemeImportContrastTests(unittest.TestCase):
    """A low-contrast .akpt asks first; declining leaves everything as it was."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest("Tk display unavailable: %s" % exc)
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.directory = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)
        self.themes_dir = self.directory / "themes"
        patcher = mock.patch.multiple(
            config_module,
            CONFIG_DIR=self.directory,
            CONFIG_FILE=self.directory / "config.json",
            LEGACY_CONFIG_FILE=self.directory / "legacy.json",
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        theme_patcher = mock.patch.object(themes_module, "THEME_DIR", self.themes_dir)
        theme_patcher.start()
        self.addCleanup(theme_patcher.stop)
        with mock.patch.object(app_module.AutoClickerApp, "_start_hotkey_listener"), \
             mock.patch.object(app_module.AutoClickerApp, "_check_for_updates"):
            self.app = app_module.AutoClickerApp(self.root)

    def theme_file(self, name, colors):
        theme = themes_module.make_theme("Classic Gray")
        theme["name"] = name
        theme["colors"].update(colors)
        path = self.directory / (name.replace(" ", "_") + ".akpt")
        themes_module.save_theme(theme, path)
        return path

    def unreadable(self):
        return self.theme_file("Dim", {"text": "#1b1e26", "panel": "#191c24"})

    def readable(self):
        return self.theme_file("Daylight", {"text": "#111827", "panel": "#ffffff"})

    def import_theme(self, path, answer=True):
        with mock.patch.object(app_module, "filedialog") as dialog, \
             mock.patch.object(app_module, "messagebox") as box:
            dialog.askopenfilename.return_value = str(path)
            box.askyesno.return_value = answer
            self.app._import_theme()
        return box

    def saved_themes(self):
        if not self.themes_dir.exists():
            return []
        return sorted(path.name for path in self.themes_dir.glob("*.akpt"))

    def test_a_low_contrast_import_names_the_pair_and_asks(self):
        box = self.import_theme(self.unreadable())

        box.askyesno.assert_called_once()
        self.assertEqual(box.askyesno.call_args.args[0], APP_NAME)
        self.assertEqual(box.askyesno.call_args.kwargs["default"], "no")
        message = box.askyesno.call_args.args[1]
        self.assertIn("panel and card text", message)
        self.assertIn("text #1b1e26 on panel #191c24", message)
        self.assertIn("1.02:1 (needs 4.5:1)", message)

    def test_declining_leaves_the_previous_theme_and_writes_nothing(self):
        before = dict(self.app.current_theme["colors"])

        self.import_theme(self.unreadable(), answer=False)

        self.assertEqual(self.app.current_theme["name"], "Aurora")
        self.assertEqual(self.app.current_theme["colors"], before)
        self.assertEqual(self.app.theme_var.get(), "Aurora")
        self.assertEqual(self.saved_themes(), [])
        self.assertEqual(self.app.config.get("theme"), "Aurora")
        self.assertTrue(
            self.app.status_var.get().startswith("Theme not imported:")
        )
        self.assertIn("text on panel is 1.02:1", self.app.status_var.get())

    def test_importing_anyway_applies_and_saves_the_theme(self):
        path = self.unreadable()

        self.import_theme(path, answer=True)

        self.assertEqual(self.app.current_theme["name"], "Dim")
        self.assertEqual(self.app.current_theme["colors"]["panel"], "#191c24")
        self.assertEqual(self.app.theme_var.get(), "Dim")
        self.assertEqual(self.saved_themes(), ["Dim.akpt"])
        self.assertEqual(self.app.config.get("theme"), "Dim")
        self.assertEqual(self.app.status_var.get(), "Theme imported: Dim.akpt")

    def test_importing_anyway_applies_the_theme_unchanged(self):
        path = self.unreadable()
        expected = themes_module.load_theme(path)

        self.import_theme(path, answer=True)

        self.assertEqual(dict(self.app.current_theme), expected)
        self.assertEqual(
            self.app.root.cget("bg"), expected["colors"]["window"]
        )

    def test_a_readable_import_never_asks(self):
        self.import_theme(self.readable())

        box = self.import_theme(self.readable())
        box.askyesno.assert_not_called()
        self.assertEqual(self.app.current_theme["name"], "Daylight")
        self.assertEqual(self.saved_themes(), ["Daylight.akpt"])

    def test_a_built_in_theme_needs_no_prompt(self):
        with mock.patch.object(app_module, "messagebox") as box:
            for name in themes_module.theme_names():
                self.app._apply_theme(name)

        box.askyesno.assert_not_called()
        self.assertEqual(self.app.current_theme["name"], themes_module.theme_names()[-1])

    def test_the_prompt_lists_every_failing_pair_worst_first(self):
        path = self.theme_file(
            "Two Fails", {"text": "#191c24", "panel": "#141720", "window": "#2c3240"}
        )

        box = self.import_theme(path, answer=False)

        message = box.askyesno.call_args.args[1]
        self.assertEqual(message.count("- "), 2)
        self.assertLess(message.index("panel and card text"), message.index("window text"))
