import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from autoclicker import macro


class FakeKey:
    def __init__(self, text, char=None):
        self.text = text
        self.char = char

    def __str__(self):
        return self.text


class MacroFormatTests(unittest.TestCase):
    def test_round_trip(self):
        actions = [{"type": "key", "action": "press", "key": "a", "delay_ms": 12}]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "shared.akp"
            macro.save_macro(actions, path, name="Test")
            payload = macro.load_macro(path)
        self.assertEqual(payload["name"], "Test")
        self.assertEqual(payload["actions"], actions)

    def test_checksum_rejects_modified_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "shared.akp"
            macro.save_macro([], path)
            data = bytearray(path.read_bytes())
            data[10] ^= 1
            path.write_bytes(data)
            with self.assertRaises(macro.MacroFormatError):
                macro.load_macro(path)

    def test_foreign_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "foreign.akp"
            path.write_bytes(b"not an AutoKeyPresser macro")
            with self.assertRaises(macro.MacroFormatError):
                macro.load_macro(path)


class MacroAtomicSaveTests(unittest.TestCase):
    """A write that fails must leave the macro already on disk exactly as it was."""

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.directory, ignore_errors=True)

    def test_a_successful_atomic_save_round_trips(self):
        actions = [{"type": "key", "action": "press", "key": "a", "delay_ms": 5}]
        path = self.directory / "kept.akp"

        macro.save_macro_atomic(actions, path, name="Kept")

        self.assertEqual(macro.load_macro(path)["actions"], actions)
        self.assertEqual(sorted(p.name for p in self.directory.iterdir()), ["kept.akp"])

    def test_the_temporary_file_is_written_beside_the_target(self):
        path = self.directory / "kept.akp"
        renamed = []
        real_replace = macro.os.replace

        def record(source, target):
            renamed.append((Path(source).parent, Path(target).parent))
            real_replace(source, target)

        with mock.patch.object(macro.os, "replace", side_effect=record):
            macro.save_macro_atomic([], path)

        self.assertEqual(renamed, [(self.directory, self.directory)])

    def test_the_new_file_is_flushed_before_the_rename(self):
        path = self.directory / "kept.akp"
        order = []
        real_replace = macro.os.replace
        real_fsync = macro.os.fsync

        def record_replace(source, target):
            order.append("replace")
            real_replace(source, target)

        def record_fsync(descriptor):
            order.append("fsync")
            real_fsync(descriptor)

        with mock.patch.object(macro.os, "replace", side_effect=record_replace), \
             mock.patch.object(macro.os, "fsync", side_effect=record_fsync):
            macro.save_macro_atomic([], path)

        self.assertGreaterEqual(order.count("fsync"), 1)
        # The temporary file is flushed before the rename that replaces the old
        # copy; the directory is flushed after it, which is what pins the entry.
        self.assertLess(order.index("fsync"), order.index("replace"))
        self.assertEqual(macro.load_macro(path)["actions"], [])

    def test_a_failed_write_leaves_the_previous_file_intact(self):
        kept = [{"type": "key", "action": "press", "key": "b", "delay_ms": 9}]
        path = self.directory / "kept.akp"
        macro.save_macro(kept, path)

        def half_written(actions, target, name="Shared macro"):
            Path(target).write_bytes(b"AKPMACRO")
            raise OSError(28, "No space left on device")

        with mock.patch.object(macro, "save_macro", side_effect=half_written):
            with self.assertRaises(OSError):
                macro.save_macro_atomic([{"type": "key"}], path)

        self.assertEqual(macro.load_macro(path)["actions"], kept)
        self.assertEqual([p.name for p in self.directory.iterdir()], ["kept.akp"])


class MacroInputTests(unittest.TestCase):
    def test_key_names(self):
        self.assertEqual(macro.key_to_name(FakeKey("Key.f12")), "f12")
        self.assertEqual(macro.key_to_name(FakeKey("KeyCode", char="A")), "a")
        self.assertIsNone(macro.key_to_name(FakeKey("unknown")))

    def test_player_replays_key_actions(self):
        actions = [
            {"type": "key", "action": "press", "key": "a", "delay_ms": 0},
            {"type": "key", "action": "release", "key": "a", "delay_ms": 0},
        ]
        with mock.patch("autoclicker.macro.pyautogui.keyDown") as down, \
             mock.patch("autoclicker.macro.pyautogui.keyUp") as up:
            player = macro.MacroPlayer(actions, 1, False, lambda _message: None)
            player.start()
            thread = player._thread
            thread.join(timeout=2)
        down.assert_called_once_with("a")
        up.assert_called_once_with("a")


def key_event(action, key, delay_ms=0):
    return {"type": "key", "action": action, "key": key, "delay_ms": delay_ms}


def click_event(action, x, y, delay_ms=0, button="left"):
    return {
        "type": "mouse",
        "action": action,
        "button": button,
        "x": x,
        "y": y,
        "delay_ms": delay_ms,
    }


def scroll_event(delay_ms=0):
    return {"type": "scroll", "x": 0, "y": 0, "dx": 0, "dy": -1, "delay_ms": delay_ms}


class MacroConversionTests(unittest.TestCase):
    """A recorded macro becomes profile steps, and nothing is dropped in silence."""

    def test_press_and_release_become_one_hold_with_the_recorded_duration(self):
        events = [key_event("press", "a", 120), key_event("release", "a", 90)]

        steps, report = macro.convert_to_steps(events)

        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0]["input_type"], "keyboard")
        self.assertEqual(steps[0]["key"], "a")
        self.assertTrue(steps[0]["hold_mode"])
        self.assertAlmostEqual(steps[0]["hold_duration_seconds"], 0.09)
        self.assertEqual(report.holds, 1)
        self.assertEqual(report.steps, 1)

    def test_a_click_becomes_a_fixed_point_action(self):
        events = [
            click_event("press", 10, 20, 40, button="right"),
            click_event("release", 10, 20, 70, button="right"),
        ]

        steps, report = macro.convert_to_steps(events)

        self.assertEqual(len(steps), 1)
        step = steps[0]
        self.assertEqual(step["input_type"], "mouse")
        self.assertEqual(step["mouse_button"], "right")
        self.assertEqual(step["click_type"], "single")
        self.assertTrue(step["use_fixed_position"])
        self.assertEqual((step["fixed_x"], step["fixed_y"]), (10, 20))
        self.assertFalse(step["hold_mode"])
        self.assertEqual(report.clicks, 1)

    def test_scroll_events_are_counted_not_dropped(self):
        events = [scroll_event(10), scroll_event(20), scroll_event(30)]

        steps, report = macro.convert_to_steps(events)

        self.assertEqual(steps, [])
        self.assertEqual(report.scroll_events, 3)
        self.assertIn("3 scroll events could not be converted", report.summary())

    def test_a_press_with_no_release_is_a_zero_length_hold(self):
        steps, report = macro.convert_to_steps([key_event("press", "a", 100)])

        self.assertEqual(len(steps), 1)
        self.assertTrue(steps[0]["hold_mode"])
        self.assertEqual(steps[0]["hold_duration_seconds"], 0.0)
        self.assertEqual(report.unclosed_presses, 1)
        self.assertIn("1 press with no release was kept as a zero-length hold", report.summary())

    def test_each_unclosed_press_is_counted_once_in_the_report(self):
        events = [key_event("press", "a", 0), key_event("press", "b", 40)]

        steps, report = macro.convert_to_steps(events)

        self.assertEqual([step["key"] for step in steps], ["a", "b"])
        self.assertEqual(report.unclosed_presses, 2)
        self.assertIn("2 presses with no release were kept", report.summary())

    def test_a_release_with_no_press_is_ignored_and_counted(self):
        steps, report = macro.convert_to_steps([key_event("release", "a", 10)])

        self.assertEqual(steps, [])
        self.assertEqual(report.unmatched_releases, 1)
        self.assertIn("1 release with no press was ignored", report.summary())

    def test_a_release_of_another_button_leaves_the_press_unclosed(self):
        events = [
            click_event("press", 10, 20, 0, button="left"),
            click_event("release", 10, 20, 90, button="right"),
        ]

        steps, report = macro.convert_to_steps(events)

        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0]["mouse_button"], "left")
        self.assertEqual(report.unmatched_releases, 1)
        self.assertEqual(report.unclosed_clicks, 1)
        self.assertIn("1 click with no release was kept as a single click", report.summary())

    def test_a_press_held_past_the_threshold_becomes_a_hold_click(self):
        events = [click_event("press", 5, 6, 0), click_event("release", 5, 6, 700)]

        steps, _report = macro.convert_to_steps(events)

        self.assertTrue(steps[0]["hold_mode"])
        self.assertAlmostEqual(steps[0]["hold_duration_seconds"], 0.7)
        self.assertEqual((steps[0]["fixed_x"], steps[0]["fixed_y"]), (5, 6))

    def test_a_click_gap_is_measured_from_the_press_not_the_release(self):
        events = [
            click_event("press", 10, 20, 0),
            click_event("release", 10, 20, 330),
            key_event("press", "a", 200),
            key_event("release", "a", 50),
        ]

        steps, _report = macro.convert_to_steps(events)

        self.assertEqual([step["input_type"] for step in steps], ["mouse", "keyboard"])
        self.assertEqual(steps[0]["delay_ms"], 530)

    def test_a_chord_pressed_in_the_same_millisecond_keeps_press_order(self):
        events = [
            key_event("press", "ctrl", 0),
            key_event("press", "a", 0),
            key_event("release", "a", 10),
            key_event("release", "ctrl", 20),
        ]

        steps, _report = macro.convert_to_steps(events)

        self.assertEqual([step["key"] for step in steps], ["ctrl", "a"])

    def test_a_release_elsewhere_stays_a_click_at_the_press_point(self):
        events = [click_event("press", 10, 20, 0), click_event("release", 300, 400, 120)]

        steps, _report = macro.convert_to_steps(events)

        self.assertEqual(len(steps), 1)
        self.assertEqual((steps[0]["fixed_x"], steps[0]["fixed_y"]), (10, 20))
        self.assertFalse(steps[0]["hold_mode"])
        self.assertNotIn("drag", steps[0])

    def test_the_pause_after_a_step_is_the_gap_before_the_next_one(self):
        events = [
            key_event("press", "a", 0),
            key_event("release", "a", 50),
            key_event("press", "b", 30),
            key_event("release", "b", 60),
        ]

        steps, _report = macro.convert_to_steps(events)

        self.assertEqual([step["key"] for step in steps], ["a", "b"])
        self.assertEqual(steps[0]["delay_ms"], 30)
        self.assertNotIn("delay_ms", steps[1])

    def test_timings_come_from_the_recording_not_the_live_clock(self):
        events = [key_event("press", "a", 0), key_event("release", "a", 250)]

        with mock.patch.object(macro.time, "monotonic", side_effect=AssertionError("clock read")):
            steps, _report = macro.convert_to_steps(events)

        self.assertAlmostEqual(steps[0]["hold_duration_seconds"], 0.25)

    def test_a_scroll_inside_a_hold_still_measures_the_hold(self):
        events = [
            key_event("press", "a", 0),
            scroll_event(100),
            key_event("release", "a", 40),
        ]

        steps, report = macro.convert_to_steps(events)

        self.assertEqual(len(steps), 1)
        self.assertAlmostEqual(steps[0]["hold_duration_seconds"], 0.14)
        self.assertEqual(report.scroll_events, 1)

    def test_keys_held_together_stay_two_holds_in_press_order(self):
        events = [
            key_event("press", "ctrl", 0),
            key_event("press", "a", 10),
            key_event("release", "a", 110),
            key_event("release", "ctrl", 40),
        ]

        steps, report = macro.convert_to_steps(events)

        self.assertEqual([step["key"] for step in steps], ["ctrl", "a"])
        self.assertEqual(report.holds, 2)
        self.assertEqual(report.unmatched_releases, 0)

    def test_unreadable_events_are_counted(self):
        events = [{"type": "wheel"}, "not an event", {"type": "key", "action": "press"}]

        steps, report = macro.convert_to_steps(events)

        self.assertEqual(steps, [])
        self.assertEqual(report.unsupported_events, 3)
        self.assertIn("3 events were not recognised", report.summary())

    def test_a_negative_recorded_delta_never_shortens_a_hold(self):
        events = [key_event("press", "a", -50), key_event("release", "a", 120)]

        steps, _report = macro.convert_to_steps(events)

        self.assertAlmostEqual(steps[0]["hold_duration_seconds"], 0.12)


if __name__ == "__main__":
    unittest.main()
