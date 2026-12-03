import math
import threading
import time
import types
import unittest
from unittest import mock

import autoclicker.engine as engine_module
from autoclicker.engine import PressEngine, PressSettings


def make_engine(**overrides):
    settings = PressSettings()
    for key, value in overrides.items():
        setattr(settings, key, value)
    return settings


class PressEngineTests(unittest.TestCase):
    def test_start_disables_pyautogui_default_pause(self):
        settings = make_engine(repeat_until_stopped=False, repeat_count=1, interval_seconds=0)
        with mock.patch("autoclicker.engine.pyautogui.click") as click:
            engine = PressEngine(settings, on_status=lambda _m: None)
            engine.start()
            thread = engine._thread
            thread.join(timeout=2)
        self.assertEqual(click.call_count, 1)
        self.assertEqual(engine.count, 1)
        self.assertEqual(engine.settings.interval_seconds, 0)
        self.assertEqual(engine_module.pyautogui.PAUSE, 0)

    def test_repeat_count_stops_after_n(self):
        settings = make_engine(repeat_until_stopped=False, repeat_count=3, interval_seconds=0)
        statuses = []
        with mock.patch("autoclicker.engine.pyautogui.click") as click:
            engine = PressEngine(settings, on_status=statuses.append)
            engine.start()
            thread = engine._thread
            thread.join(timeout=2)
        self.assertFalse(engine.running)
        self.assertEqual(engine.count, 3)
        self.assertEqual(click.call_count, 3)
        self.assertTrue(any(message[0] == "done" for message in statuses))

    def test_stop_halts_infinite_loop(self):
        settings = make_engine(repeat_until_stopped=True, interval_seconds=0.01)
        statuses = []
        with mock.patch("autoclicker.engine.pyautogui.click") as click:
            engine = PressEngine(settings, on_status=statuses.append)
            engine.start()
            engine.stop()
            engine._thread.join(timeout=2)
        self.assertFalse(engine.running)
        self.assertGreater(engine.count, 0)
        self.assertTrue(any(message[0] == "done" for message in statuses))

    def test_keyboard_single_press(self):
        settings = make_engine(
            input_type="keyboard", key="a", modifiers=[],
            repeat_until_stopped=False, repeat_count=1, interval_seconds=0,
        )
        with mock.patch("autoclicker.engine.pyautogui.press") as press:
            engine = PressEngine(settings, on_status=lambda _m: None)
            engine.start()
            thread = engine._thread
            thread.join(timeout=2)
        press.assert_called_once_with("a")

    def test_keyboard_with_modifier_uses_hotkey(self):
        settings = make_engine(
            input_type="keyboard", key="c", modifiers=["ctrl"],
            repeat_until_stopped=False, repeat_count=1, interval_seconds=0,
        )
        with mock.patch("autoclicker.engine.pyautogui.hotkey") as hotkey:
            engine = PressEngine(settings, on_status=lambda _m: None)
            engine.start()
            thread = engine._thread
            thread.join(timeout=2)
        hotkey.assert_called_once_with("ctrl", "c")

    def test_mouse_double_click(self):
        settings = make_engine(
            click_type="double", repeat_until_stopped=False,
            repeat_count=1, interval_seconds=0,
        )
        with mock.patch("autoclicker.engine.pyautogui.position", return_value=(5, 5)), \
             mock.patch("autoclicker.engine.pyautogui.click") as click:
            engine = PressEngine(settings, on_status=lambda _m: None)
            engine.start()
            thread = engine._thread
            thread.join(timeout=2)
        click.assert_called_once_with(5, 5, clicks=2, interval=0.02, button="left")

    def test_fixed_position_used(self):
        settings = make_engine(
            use_fixed_position=True, fixed_x=100, fixed_y=200,
            repeat_until_stopped=False, repeat_count=1, interval_seconds=0,
        )
        with mock.patch("autoclicker.engine.pyautogui.click") as click:
            engine = PressEngine(settings, on_status=lambda _m: None)
            engine.start()
            thread = engine._thread
            thread.join(timeout=2)
        click.assert_called_once_with(100, 200, button="left")

    def test_action_sequence_repeats_as_cycles(self):
        settings = make_engine(
            repeat_until_stopped=False,
            repeat_count=2,
            interval_seconds=0,
            actions=[
                {"input_type": "keyboard", "key": "a", "modifiers": [], "click_type": "single"},
                {"input_type": "keyboard", "key": "b", "modifiers": [], "click_type": "single"},
            ],
        )
        with mock.patch("autoclicker.engine.pyautogui.press") as press:
            engine = PressEngine(settings, on_status=lambda _m: None)
            engine.start()
            thread = engine._thread
            thread.join(timeout=2)
        self.assertEqual(engine.count, 4)
        self.assertEqual([call.args[0] for call in press.call_args_list], ["a", "b", "a", "b"])

    def test_text_action_writes_whole_string_in_one_call(self):
        settings = make_engine(
            input_type="text", text="Hello, world! (v2.0.1)",
            repeat_until_stopped=False, repeat_count=1, interval_seconds=0,
        )
        with mock.patch("autoclicker.engine.pyautogui.write") as write, \
             mock.patch("autoclicker.engine.pyautogui.press") as press, \
             mock.patch("autoclicker.engine.pyautogui.click") as click:
            engine = PressEngine(settings, on_status=lambda _m: None)
            engine.start()
            thread = engine._thread
            thread.join(timeout=2)
        write.assert_called_once_with("Hello, world! (v2.0.1)")
        press.assert_not_called()
        click.assert_not_called()
        self.assertEqual(engine.count, 1)

    def test_text_action_repeats_once_per_action(self):
        settings = make_engine(
            input_type="text", text="ping 10.0.0.1",
            repeat_until_stopped=False, repeat_count=3, interval_seconds=0,
        )
        with mock.patch("autoclicker.engine.pyautogui.write") as write:
            engine = PressEngine(settings, on_status=lambda _m: None)
            engine.start()
            thread = engine._thread
            thread.join(timeout=2)
        self.assertEqual([call.args[0] for call in write.call_args_list], ["ping 10.0.0.1"] * 3)
        self.assertEqual(engine.count, 3)

    def test_text_action_runs_beside_keys_in_a_sequence(self):
        settings = make_engine(
            repeat_until_stopped=False,
            repeat_count=1,
            interval_seconds=0,
            actions=[
                {"input_type": "text", "text": "git status"},
                {"input_type": "keyboard", "key": "enter", "modifiers": [], "click_type": "single"},
            ],
        )
        with mock.patch("autoclicker.engine.pyautogui.write") as write, \
             mock.patch("autoclicker.engine.pyautogui.press") as press:
            engine = PressEngine(settings, on_status=lambda _m: None)
            engine.start()
            thread = engine._thread
            thread.join(timeout=2)
        write.assert_called_once_with("git status")
        press.assert_called_once_with("enter")
        self.assertEqual(engine.count, 2)

    def test_text_action_ignores_hold_mode(self):
        settings = make_engine(
            input_type="text", text="held?", hold_mode=True, hold_duration_seconds=5,
            repeat_until_stopped=False, repeat_count=1, interval_seconds=0,
        )
        with mock.patch("autoclicker.engine.pyautogui.write") as write, \
             mock.patch("autoclicker.engine.pyautogui.keyDown") as down:
            engine = PressEngine(settings, on_status=lambda _m: None)
            engine.start()
            thread = engine._thread
            thread.join(timeout=2)
        write.assert_called_once_with("held?")
        down.assert_not_called()

    def test_hold_keyboard_uses_key_down_and_up(self):
        settings = make_engine(
            input_type="keyboard", key="a", hold_mode=True,
            hold_duration_seconds=0.001, repeat_until_stopped=False,
            repeat_count=1, interval_seconds=0,
        )
        with mock.patch("autoclicker.engine.pyautogui.keyDown") as down, \
             mock.patch("autoclicker.engine.pyautogui.keyUp") as up:
            engine = PressEngine(settings, on_status=lambda _m: None)
            engine.start()
            thread = engine._thread
            thread.join(timeout=2)
        down.assert_called_once_with("a")
        up.assert_called_once_with("a")


class StepProgressTests(unittest.TestCase):
    """Every action says which step of the pass it is, and done keeps its shape."""

    def run_engine(self, **overrides):
        settings = make_engine(**overrides)
        statuses = []
        with mock.patch("autoclicker.engine.pyautogui") as pg:
            pg.position.return_value = (0, 0)
            engine = PressEngine(settings, on_status=statuses.append)
            engine.start()
            engine._thread.join(timeout=3)
        return engine, statuses

    def positions(self, statuses):
        """The (count, index, total) each action landed with, one per action.

        A step posts twice, once as it starts with the count that has landed
        and once as its own action lands, so the message that moves the count
        is the one that names what that position became.
        """
        landed = []
        previous = None
        for message in statuses:
            if message[0] != "status":
                continue
            entry = (message[1], message[2], message[3])
            if previous is None or entry[0] == previous:
                previous = entry[0]
                continue
            landed.append(entry)
            previous = entry[0]
        return landed

    def raw(self, statuses):
        """Every status message's payload, in order, both emits per action."""
        return [
            (message[1], message[2], message[3])
            for message in statuses
            if message[0] == "status"
        ]

    def test_a_multi_action_run_reports_the_step_and_the_total(self):
        _, statuses = self.run_engine(
            repeat_until_stopped=False,
            repeat_count=1,
            interval_seconds=0,
            actions=[
                {"input_type": "keyboard", "key": "a", "modifiers": [], "click_type": "single"},
                {"input_type": "keyboard", "key": "b", "modifiers": [], "click_type": "single"},
                {"input_type": "keyboard", "key": "c", "modifiers": [], "click_type": "single"},
            ],
        )

        self.assertEqual(
            self.positions(statuses), [(1, 1, 3), (2, 2, 3), (3, 3, 3)]
        )
        # Each step posts as it starts and again as it lands: the index moves
        # before the press, the count catches up after it.
        self.assertEqual(
            self.raw(statuses),
            [
                (0, 1, 3),
                (1, 1, 3),
                (1, 2, 3),
                (2, 2, 3),
                (2, 3, 3),
                (3, 3, 3),
            ],
        )

    def test_a_single_action_run_reports_step_one_of_one(self):
        _, statuses = self.run_engine(
            repeat_until_stopped=False, repeat_count=1, interval_seconds=0
        )

        self.assertEqual(self.positions(statuses), [(1, 1, 1)])

    def test_a_single_queued_step_is_also_step_one_of_one(self):
        # A card run of one action is the fallback step, not a queued list, and
        # a one-step profile whose delay keeps it queued must read the same way.
        _, statuses = self.run_engine(
            repeat_until_stopped=False,
            repeat_count=1,
            interval_seconds=0,
            actions=[{"input_type": "keyboard", "key": "a", "delay_ms": 0}],
        )

        self.assertEqual(self.positions(statuses), [(1, 1, 1)])

    def test_the_index_returns_to_one_on_the_next_cycle(self):
        _, statuses = self.run_engine(
            repeat_until_stopped=False,
            repeat_count=2,
            interval_seconds=0,
            actions=[
                {"input_type": "keyboard", "key": "a", "modifiers": [], "click_type": "single"},
                {"input_type": "keyboard", "key": "b", "modifiers": [], "click_type": "single"},
            ],
        )

        self.assertEqual(
            self.positions(statuses), [(1, 1, 2), (2, 2, 2), (3, 1, 2), (4, 2, 2)]
        )

    def test_a_step_delay_does_not_advance_the_index_on_its_own(self):
        _, statuses = self.run_engine(
            repeat_until_stopped=False,
            repeat_count=1,
            interval_seconds=0,
            actions=[
                {"input_type": "keyboard", "key": "a", "delay_ms": 60},
                {"input_type": "keyboard", "key": "b"},
            ],
        )

        # The pause after a step sends nothing, so the two actions are the only
        # two positions and the index cannot run ahead of them.
        self.assertEqual(self.positions(statuses), [(1, 1, 2), (2, 2, 2)])
        self.assertEqual(len(self.positions(statuses)), 2)

    def test_a_drag_step_counts_as_one_step(self):
        _, statuses = self.run_engine(
            repeat_until_stopped=False,
            repeat_count=1,
            interval_seconds=0,
            actions=[
                {
                    "input_type": "mouse",
                    "use_fixed_position": True,
                    "fixed_x": 10,
                    "fixed_y": 20,
                    "drag": {"to_x": 40, "to_y": 20, "duration_ms": 20},
                },
                {"input_type": "keyboard", "key": "b", "modifiers": [], "click_type": "single"},
            ],
        )

        self.assertEqual(self.positions(statuses), [(1, 1, 2), (2, 2, 2)])

    def test_a_step_hanging_inside_the_press_already_reads_its_own_index(self):
        settings = make_engine(
            repeat_until_stopped=False,
            repeat_count=1,
            interval_seconds=0,
            actions=[
                {"input_type": "keyboard", "key": "a", "modifiers": [], "click_type": "single"},
                {"input_type": "keyboard", "key": "b", "modifiers": [], "click_type": "single"},
            ],
        )
        hanging = threading.Event()
        release = threading.Event()

        def press(key):
            if key == "b":
                hanging.set()
                release.wait(3)

        statuses = []
        with mock.patch("autoclicker.engine.pyautogui") as pg:
            pg.position.return_value = (0, 0)
            pg.press.side_effect = press
            engine = PressEngine(settings, on_status=statuses.append)
            engine.start()
            try:
                self.assertTrue(hanging.wait(3))
                # The stall is the case the line exists for: step 2 has said so
                # before it blocks, not after it lands.
                self.assertEqual(statuses[-1], ("status", 1, 2, 2))
            finally:
                release.set()
                engine._thread.join(timeout=3)

        self.assertFalse(engine.running)

    def test_the_final_done_message_keeps_its_existing_shape(self):
        engine, statuses = self.run_engine(
            repeat_until_stopped=False,
            repeat_count=1,
            interval_seconds=0,
            actions=[
                {"input_type": "keyboard", "key": "a", "modifiers": [], "click_type": "single"},
                {"input_type": "keyboard", "key": "b", "modifiers": [], "click_type": "single"},
            ],
        )

        self.assertEqual(statuses[-1], ("done", engine.count))
        # The count-only done is what the count-mode tests, the limit message,
        # and the re-queue path read, so only the status messages grew.
        self.assertEqual(len(statuses[-1]), 2)
        self.assertTrue(
            all(len(message) == 4 for message in statuses if message[0] == "status")
        )


class StartDelayTests(unittest.TestCase):
    def test_no_input_is_sent_before_the_delay_elapses(self):
        settings = make_engine(
            repeat_until_stopped=False, repeat_count=1, interval_seconds=0,
            start_delay_seconds=0.4,
        )
        clicks = []

        def record(*_args, **_kwargs):
            clicks.append(time.monotonic())

        with mock.patch("autoclicker.engine.pyautogui.click", side_effect=record):
            engine = PressEngine(settings, on_status=lambda _m: None)
            started = time.monotonic()
            engine.start()
            engine._thread.join(timeout=3)

        self.assertEqual(len(clicks), 1)
        self.assertGreaterEqual(clicks[0] - started, 0.35)
        self.assertEqual(engine.count, 1)

    def test_countdown_reports_whole_seconds_and_holds_the_first_action(self):
        settings = make_engine(
            repeat_until_stopped=False, repeat_count=1, interval_seconds=0,
            start_delay_seconds=3,
        )
        statuses = []
        ticked = threading.Event()

        def on_status(message):
            statuses.append(message)
            if message[0] == "countdown":
                ticked.set()

        with mock.patch("autoclicker.engine.pyautogui.click") as click:
            engine = PressEngine(settings, on_status=on_status)
            engine.start()
            self.assertTrue(ticked.wait(2))
            click.assert_not_called()
            engine.stop()
            engine._thread.join(timeout=2)

        self.assertEqual(statuses[0], ("countdown", 3))

    def test_stopping_during_the_countdown_ends_the_run_cleanly(self):
        settings = make_engine(
            repeat_until_stopped=True, interval_seconds=0, start_delay_seconds=5
        )
        statuses = []
        ticked = threading.Event()

        def on_status(message):
            statuses.append(message)
            if message[0] == "countdown":
                ticked.set()

        with mock.patch("autoclicker.engine.pyautogui.click") as click, \
             mock.patch("autoclicker.engine.pyautogui.press") as press:
            engine = PressEngine(settings, on_status=on_status)
            engine.start()
            self.assertTrue(ticked.wait(2))
            engine.stop()
            engine._thread.join(timeout=2)

        self.assertFalse(engine.running)
        self.assertEqual(engine.count, 0)
        click.assert_not_called()
        press.assert_not_called()
        self.assertEqual(statuses[-1], ("done", 0))

    def test_zero_delay_skips_the_countdown_entirely(self):
        settings = make_engine(
            repeat_until_stopped=False, repeat_count=1, interval_seconds=0
        )
        statuses = []
        with mock.patch("autoclicker.engine.pyautogui.click") as click:
            engine = PressEngine(settings, on_status=statuses.append)
            engine.start()
            engine._thread.join(timeout=2)

        self.assertEqual(click.call_count, 1)
        self.assertFalse(any(message[0] == "countdown" for message in statuses))


class PerStepDelayTests(unittest.TestCase):
    """A step that carries delay_ms waits its own value instead of the interval."""

    def engine(self, **overrides):
        return PressEngine(make_engine(**overrides), on_status=lambda _m: None)

    def test_a_step_without_a_delay_keeps_the_global_interval(self):
        engine = self.engine(interval_seconds=0.25)

        self.assertEqual(engine._next_interval(0.25), 0.25)
        self.assertEqual(engine._next_interval(0.25, {"input_type": "keyboard"}), 0.25)

    def test_a_step_with_a_delay_waits_its_own_value(self):
        engine = self.engine(interval_seconds=0.25)

        self.assertAlmostEqual(engine._next_interval(0.25, {"delay_ms": 2000}), 2.0)
        self.assertAlmostEqual(engine._next_interval(0.25, {"delay_ms": 0}), 0.001)

    def test_an_infinite_delay_falls_back_instead_of_raising(self):
        engine = self.engine(interval_seconds=0.25)

        self.assertEqual(engine._next_interval(0.25, {"delay_ms": float("inf")}), 0.25)
        self.assertEqual(engine._next_interval(0.25, {"delay_ms": "1e400"}), 0.25)
        self.assertEqual(engine._next_interval(0.25, {"delay_ms": float("nan")}), 0.25)

    def test_a_step_delay_wins_over_a_randomized_interval(self):
        engine = self.engine(
            interval_seconds=0.25,
            randomize_interval=True,
            random_min_seconds=0.5,
            random_max_seconds=0.9,
        )

        self.assertAlmostEqual(engine._next_interval(0.25, {"delay_ms": 40}), 0.04)
        self.assertTrue(0.5 <= engine._next_interval(0.25, {}) <= 0.9)

    def test_the_run_waits_the_per_step_delay_between_presses(self):
        settings = make_engine(
            input_type="keyboard",
            key="a",
            interval_seconds=0,
            repeat_until_stopped=False,
            repeat_count=1,
        )
        settings.actions = [
            {"input_type": "keyboard", "key": "a", "delay_ms": 200},
            {"input_type": "keyboard", "key": "b"},
        ]
        pressed = []

        def record(key):
            pressed.append((key, time.monotonic()))

        with mock.patch("autoclicker.engine.pyautogui.press", side_effect=record):
            engine = PressEngine(settings, on_status=lambda _m: None)
            engine.start()
            engine._thread.join(timeout=3)

        self.assertEqual([key for key, _ in pressed], ["a", "b"])
        gap = pressed[1][1] - pressed[0][1]
        self.assertGreaterEqual(gap, 0.18)
        self.assertLess(gap, 0.5)

    def test_the_run_uses_the_global_interval_for_a_step_without_a_delay(self):
        settings = make_engine(
            input_type="keyboard",
            key="a",
            interval_seconds=0.1,
            repeat_until_stopped=False,
            repeat_count=2,
        )
        settings.actions = [{"input_type": "keyboard", "key": "a"}]
        pressed = []

        def record(key):
            pressed.append((key, time.monotonic()))

        with mock.patch("autoclicker.engine.pyautogui.press", side_effect=record):
            engine = PressEngine(settings, on_status=lambda _m: None)
            engine.start()
            engine._thread.join(timeout=3)

        self.assertEqual(len(pressed), 2)
        gap = pressed[1][1] - pressed[0][1]
        self.assertGreaterEqual(gap, 0.08)
        self.assertLess(gap, 0.35)

    def test_a_run_does_not_wait_after_its_final_press(self):
        settings = make_engine(
            input_type="keyboard",
            key="a",
            interval_seconds=0,
            repeat_until_stopped=False,
            repeat_count=1,
        )
        settings.actions = [{"input_type": "keyboard", "key": "a", "delay_ms": 500}]
        started = time.monotonic()

        with mock.patch("autoclicker.engine.pyautogui.press"):
            engine = PressEngine(settings, on_status=lambda _m: None)
            engine.start()
            engine._thread.join(timeout=3)

        self.assertEqual(engine.count, 1)
        self.assertLess(time.monotonic() - started, 0.3)

    def test_a_delay_still_paces_a_step_that_is_not_last(self):
        settings = make_engine(
            input_type="keyboard",
            key="a",
            interval_seconds=0,
            repeat_until_stopped=False,
            repeat_count=2,
        )
        settings.actions = [
            {"input_type": "keyboard", "key": "a", "delay_ms": 120},
            {"input_type": "keyboard", "key": "b"},
        ]
        pressed = []

        def record(key):
            pressed.append((key, time.monotonic()))

        with mock.patch("autoclicker.engine.pyautogui.press", side_effect=record):
            engine = PressEngine(settings, on_status=lambda _m: None)
            engine.start()
            engine._thread.join(timeout=3)

        self.assertEqual([key for key, _ in pressed], ["a", "b", "a", "b"])
        first_gap = pressed[1][1] - pressed[0][1]
        second_gap = pressed[3][1] - pressed[2][1]
        self.assertGreaterEqual(first_gap, 0.10)
        self.assertLess(first_gap, 0.35)
        self.assertGreaterEqual(second_gap, 0.10)
        self.assertLess(second_gap, 0.35)


class StopAfterTests(unittest.TestCase):
    """An until-stopped run ends itself at its deadline and says so."""

    def run_engine(self, timeout=5, **overrides):
        settings = make_engine(**overrides)
        statuses = []
        with mock.patch("autoclicker.engine.pyautogui.click"):
            engine = PressEngine(settings, on_status=statuses.append)
            started = time.monotonic()
            engine.start()
            engine._thread.join(timeout=timeout)
            elapsed = time.monotonic() - started
        return engine, statuses, elapsed

    def limit_messages(self, statuses):
        return [message[1] for message in statuses if message[0] == "limit"]

    def test_the_run_ends_at_the_deadline_and_still_reports_done(self):
        engine, statuses, elapsed = self.run_engine(
            repeat_until_stopped=True, interval_seconds=0.02, stop_after_seconds=0.6
        )

        self.assertFalse(engine.running)
        # A band, not just "it stopped": the deadline is 0.6 s, so a run that
        # ignored the limit, or read it as minutes, lands far outside this.
        self.assertGreaterEqual(elapsed, 0.55)
        self.assertLess(elapsed, 1.6)
        self.assertGreater(engine.count, 1)
        self.assertEqual(statuses[-1], ("done", engine.count))

    def test_the_limit_is_reported_before_the_final_done(self):
        _, statuses, _ = self.run_engine(
            repeat_until_stopped=True, interval_seconds=0.02, stop_after_seconds=1
        )

        self.assertEqual(self.limit_messages(statuses), [1])
        self.assertLessEqual(statuses.index(("limit", 1)), len(statuses) - 1)
        self.assertEqual(statuses[-1][0], "done")

    def test_a_manual_stop_before_the_deadline_wins(self):
        settings = make_engine(
            repeat_until_stopped=True, interval_seconds=0.02, stop_after_seconds=30
        )
        statuses = []
        with mock.patch("autoclicker.engine.pyautogui.click"):
            engine = PressEngine(settings, on_status=statuses.append)
            started = time.monotonic()
            engine.start()
            time.sleep(0.15)
            engine.stop()
            engine._thread.join(timeout=3)
            elapsed = time.monotonic() - started

        self.assertFalse(engine.running)
        self.assertLess(elapsed, 1.5)
        self.assertEqual(statuses[-1], ("done", engine.count))
        self.assertEqual(self.limit_messages(statuses), [])

    def test_an_exact_count_run_ignores_the_limit(self):
        engine, statuses, elapsed = self.run_engine(
            repeat_until_stopped=False,
            repeat_count=3,
            interval_seconds=0.1,
            stop_after_seconds=0.05,
        )

        self.assertEqual(engine.count, 3)
        self.assertGreaterEqual(elapsed, 0.15)
        self.assertEqual(statuses[-1], ("done", 3))
        self.assertEqual(self.limit_messages(statuses), [])

    def test_an_exact_count_run_still_finishes_immediately(self):
        engine, statuses, elapsed = self.run_engine(
            repeat_until_stopped=False,
            repeat_count=2,
            interval_seconds=0,
            stop_after_seconds=3600,
        )

        self.assertEqual(engine.count, 2)
        # A count run ignores the 3600 s deadline, so a run that failed to end
        # at its count is still going at the join timeout. The bound stays far
        # under that and far over any thread-start overhead on a loaded runner.
        self.assertLess(elapsed, 2.0)
        self.assertEqual(statuses[-1], ("done", 2))

    def test_the_start_delay_is_not_counted_against_the_limit(self):
        engine, statuses, elapsed = self.run_engine(
            repeat_until_stopped=True,
            interval_seconds=0.02,
            start_delay_seconds=0.5,
            stop_after_seconds=1,
        )

        # 0.5 s of waiting plus 1 s of pressing, so the limit cannot start at
        # Start: a clock that did would stop the run before it pressed at all.
        self.assertGreaterEqual(elapsed, 1.4)
        self.assertLess(elapsed, 2.5)
        self.assertGreater(engine.count, 0)
        self.assertEqual(self.limit_messages(statuses), [1])

    def test_the_limit_does_not_wait_out_a_long_pause(self):
        _, statuses, elapsed = self.run_engine(
            repeat_until_stopped=True, interval_seconds=5, stop_after_seconds=0.4
        )

        self.assertLess(elapsed, 2.0)
        self.assertEqual(statuses[-1][0], "done")
        self.assertEqual(self.limit_messages(statuses), [0])

    def test_a_long_step_delay_does_not_overshoot_the_deadline(self):
        settings = make_engine(
            input_type="keyboard",
            interval_seconds=0,
            repeat_until_stopped=True,
            stop_after_seconds=0.4,
        )
        settings.actions = [
            {"input_type": "keyboard", "key": "a", "delay_ms": 5000},
            {"input_type": "keyboard", "key": "b"},
        ]
        statuses = []
        with mock.patch("autoclicker.engine.pyautogui.press"):
            engine = PressEngine(settings, on_status=statuses.append)
            started = time.monotonic()
            engine.start()
            engine._thread.join(timeout=3)
            elapsed = time.monotonic() - started

        # The clamped pause ends the run at the deadline, so the second action
        # of that cycle never runs: at most the action in flight goes past it.
        # The bound sits well under the 5000 ms step delay, so an unclamped
        # pause still fails here, and well over any scheduling delay a loaded
        # runner adds: this asserts the clamp, not that the machine was quick.
        self.assertEqual(engine.count, 1)
        self.assertGreaterEqual(elapsed, 0.35)
        self.assertLess(elapsed, 2.5)
        self.assertEqual(statuses[-1], ("done", 1))

    def test_a_randomized_interval_does_not_overshoot_the_deadline(self):
        _, _, elapsed = self.run_engine(
            repeat_until_stopped=True,
            interval_seconds=0.02,
            randomize_interval=True,
            random_min_seconds=2.0,
            random_max_seconds=3.0,
            stop_after_seconds=0.3,
        )

        self.assertLess(elapsed, 1.2)

    def test_a_zero_or_unreadable_limit_means_no_deadline(self):
        for seconds in (0, 0.0, None, -5, float("inf"), float("nan"), "soon"):
            engine = PressEngine(
                make_engine(repeat_until_stopped=True, stop_after_seconds=seconds),
                on_status=lambda _m: None,
            )
            self.assertIsNone(engine._deadline(), seconds)

    def test_a_count_run_has_no_deadline(self):
        engine = PressEngine(
            make_engine(
                repeat_until_stopped=False, repeat_count=2, stop_after_seconds=60
            ),
            on_status=lambda _m: None,
        )

        self.assertIsNone(engine._deadline())


class StopAfterReviewFixTests(unittest.TestCase):
    """The two guards the PR #7 audit asked for."""

    def test_the_limit_message_uses_the_value_the_deadline_was_taken_from(self):
        settings = make_engine(
            repeat_until_stopped=True, interval_seconds=0.02, stop_after_seconds=1
        )
        statuses = []
        with mock.patch("autoclicker.engine.pyautogui.click"):
            engine = PressEngine(settings, on_status=statuses.append)
            started = time.monotonic()
            engine.start()
            time.sleep(0.2)
            # The UI collects settings in place, so a field edited mid-run must
            # not rewrite what the status line says ended it.
            settings.stop_after_seconds = 0
            engine._thread.join(timeout=3)
            elapsed = time.monotonic() - started

        self.assertGreaterEqual(elapsed, 0.95)
        self.assertLess(elapsed, 2.0)
        self.assertEqual([message[1] for message in statuses if message[0] == "limit"], [1])
        self.assertEqual(statuses[-1], ("done", engine.count))


class FakeTickClock:
    """A monotonic clock that only the engine's own waits move.

    There is no real time here: ``raw`` starts at a fixed point, moves only when the
    engine waits, and a read reports it floored to the clock's tick and behind ``lag``.
    That is the shape of the clock the deadline has to survive - Windows' CPython 3.12
    monotonic clock is GetTickCount64, one tick per 15.625 ms, and a read names the tick
    that has finished. What each read loses is chosen by the case rather than left to
    where a real thread lands inside a tick, so every run takes the same path and the
    harness can reach a deficit larger than one tick, which the recorded Windows failure
    needed.
    """

    def __init__(self, resolution, phase=0.0, lag=0.0, start=1000.0):
        self.resolution = resolution
        self.origin = start + phase
        self.raw = self.origin
        self.lag = lag
        self.reads = []
        self.waits = []

    def __getattr__(self, name):
        return getattr(time, name)

    def peek(self):
        return math.floor(
            (self.raw - self.lag) / self.resolution
        ) * self.resolution

    def monotonic(self):
        value = self.peek()
        self.reads.append(value)
        return value

    def get_clock_info(self, name):
        info = time.get_clock_info(name)
        return types.SimpleNamespace(
            implementation="fake",
            monotonic=info.monotonic,
            adjustable=info.adjustable,
            resolution=self.resolution,
        )

    def stop_event(self, early=0.0):
        return FakeStopEvent(self, early)

    @property
    def advanced(self):
        return self.raw - self.origin


class FakeStopEvent:
    """threading.Event's wait, spent on the fake clock instead of in a real sleep.

    ``early`` is how much sooner than asked a wait comes back. A coarse wait can return
    before its timeout, and without that skew the fake can never put the clock more than
    one tick behind the deadline.
    """

    def __init__(self, clock, early=0.0):
        self.clock = clock
        self.early = early
        self._set = False

    def wait(self, timeout=None):
        if self._set:
            return True
        if timeout:
            # A wait comes back its skew early, but never before it starts: a pause
            # shorter than the skew still spends its own time, so a run always moves
            # and a broken engine fails fast instead of livelocking the harness.
            spent = timeout - self.early if timeout > self.early else timeout
            self.clock.raw += spent
            self.clock.waits.append((timeout, spent, self.clock.peek()))
        return False

    def is_set(self):
        return self._set

    def set(self):
        self._set = True

    def clear(self):
        self._set = False


class DeadlineSlackTests(unittest.TestCase):
    """A deadline check has to allow for the granularity of the clock it reads."""

    # The timer increment windows-latest reports for GetTickCount64.
    WINDOWS_TICK_SECONDS = 0.015625

    # A deadline of a whole number of ticks, so a wait that comes back a tick early puts
    # the clock exactly one tick behind it instead of a tick and a fraction.
    TICK_ALIGNED_LIMIT_SECONDS = 25 * WINDOWS_TICK_SECONDS

    def run_with_fake_clock(self, limit_seconds, phase=0.0, lag=0.0, early=0.0):
        settings = make_engine(
            input_type="keyboard",
            interval_seconds=0,
            repeat_until_stopped=True,
            stop_after_seconds=limit_seconds,
        )
        settings.actions = [
            {"input_type": "keyboard", "key": "a", "delay_ms": 5000},
            {"input_type": "keyboard", "key": "b"},
        ]
        pressed = []
        statuses = []
        clock = FakeTickClock(self.WINDOWS_TICK_SECONDS, phase=phase, lag=lag)
        with mock.patch(
            "autoclicker.engine.pyautogui.press",
            side_effect=lambda key: pressed.append(key),
        ), mock.patch.object(engine_module, "time", clock):
            engine = PressEngine(settings, on_status=statuses.append)
            engine._stop_event = clock.stop_event(early)
            engine.start()
            engine._thread.join(timeout=3)

        self.assertFalse(engine.running)
        return engine, statuses, pressed, clock

    def shortfall_before_the_check(self, clock, limit_seconds):
        """How far short of the deadline the clock still read after the clamped pause.

        The first read is where the deadline was taken from and the first wait is the
        clamped pause, so this is the margin the check after it had to work with.
        """
        deadline = clock.reads[0] + limit_seconds
        return deadline - clock.waits[0][2]

    def assert_the_run_stopped_at_the_deadline(self, engine, statuses, pressed, clock, limit):
        # The clamp: the fake clock only moves when the engine waits, so its total advance
        # is what the run sat through. Without the clamp the 5 s step delay is waited out.
        self.assertLessEqual(clock.advanced, limit + 1e-9)
        self.assertEqual(pressed, ["a"])
        self.assertEqual(engine.count, 1)
        self.assertEqual(statuses[-1], ("done", 1))

    def test_a_coarse_clock_does_not_fire_another_action_past_the_deadline(self):
        tick = self.WINDOWS_TICK_SECONDS
        cases = [
            # label, limit, wait skew, shortfall after the pause
            ("a fraction of a tick", 0.4, 0.0, 0.6 * tick),
            ("exactly one tick", self.TICK_ALIGNED_LIMIT_SECONDS, tick, tick),
            ("more than one tick", 0.4, tick, 1.6 * tick),
            (
                "just under two ticks",
                self.TICK_ALIGNED_LIMIT_SECONDS - 0.01 * tick,
                tick,
                1.99 * tick,
            ),
        ]
        for label, limit, early, shortfall in cases:
            with self.subTest(case=label):
                engine, statuses, pressed, clock = self.run_with_fake_clock(
                    limit, early=early
                )
                self.assertAlmostEqual(
                    self.shortfall_before_the_check(clock, limit), shortfall, places=9
                )
                self.assert_the_run_stopped_at_the_deadline(
                    engine, statuses, pressed, clock, limit
                )

    def test_the_deadline_holds_wherever_the_run_starts_inside_a_tick(self):
        tick = self.WINDOWS_TICK_SECONDS
        for phase in (0.0, 0.025, 0.027625, 0.030625):
            for lag in (0.0, 0.005):
                with self.subTest(phase=phase, lag=lag):
                    engine, statuses, pressed, clock = self.run_with_fake_clock(
                        0.4, phase=phase, lag=lag, early=tick
                    )
                    self.assert_the_run_stopped_at_the_deadline(
                        engine, statuses, pressed, clock, 0.4
                    )


class DragTests(unittest.TestCase):
    """A drag is one gesture: press, travel, release - and the release always runs."""

    def drag_settings(self, **overrides):
        settings = make_engine(
            input_type="mouse",
            mouse_button="left",
            use_fixed_position=True,
            fixed_x=100,
            fixed_y=200,
            drag={"to_x": 400, "to_y": 200, "duration_ms": 40},
            interval_seconds=0,
            repeat_until_stopped=False,
            repeat_count=1,
        )
        for key, value in overrides.items():
            setattr(settings, key, value)
        return settings

    @staticmethod
    def gesture(pyautogui_mock):
        """Only the press, the moves, and the release, in the order they arrived."""
        return [
            call
            for call in pyautogui_mock.mock_calls
            if call[0] in ("mouseDown", "moveTo", "mouseUp")
        ]

    def test_a_drag_presses_moves_and_releases_in_that_order(self):
        settings = self.drag_settings(mouse_button="right")

        with mock.patch("autoclicker.engine.pyautogui") as pg:
            PressEngine(settings, on_status=lambda _m: None)._press_action(settings)

        calls = self.gesture(pg)
        self.assertEqual(calls[0], mock.call.mouseDown(100, 200, button="right"))
        self.assertEqual(calls[-1], mock.call.mouseUp(button="right"))
        self.assertTrue(all(call[0] == "moveTo" for call in calls[1:-1]))
        self.assertGreaterEqual(len(calls), 3)
        # The last move lands exactly on the configured end point.
        self.assertEqual(calls[-2], mock.call.moveTo(400, 200))

    def test_a_drag_step_from_a_profile_dict_runs_the_same_gesture(self):
        action = {
            "input_type": "mouse",
            "mouse_button": "middle",
            "use_fixed_position": True,
            "fixed_x": 10,
            "fixed_y": 20,
            "drag": {"to_x": 30, "to_y": 40, "duration_ms": 40},
        }
        engine = PressEngine(self.drag_settings(), on_status=lambda _m: None)

        with mock.patch("autoclicker.engine.pyautogui") as pg:
            engine._press_action(action)

        calls = self.gesture(pg)
        self.assertEqual(calls[0], mock.call.mouseDown(10, 20, button="middle"))
        self.assertEqual(calls[-1], mock.call.mouseUp(button="middle"))
        self.assertEqual(calls[-2], mock.call.moveTo(30, 40))

    def test_the_travel_is_paced_by_its_duration(self):
        short = PressEngine(self.drag_settings(), on_status=lambda _m: None)
        long = PressEngine(
            self.drag_settings(drag={"to_x": 400, "to_y": 200, "duration_ms": 100}),
            on_status=lambda _m: None,
        )

        with mock.patch("autoclicker.engine.pyautogui") as pg:
            short._press_action(short.settings)

        with mock.patch("autoclicker.engine.pyautogui") as pg_long:
            long._press_action(long.settings)

        short_moves = self.gesture(pg)[1:-1]
        long_moves = self.gesture(pg_long)[1:-1]
        self.assertEqual(len(short_moves), 2)
        self.assertEqual(len(long_moves), 5)
        # Every move is on the line between the two points, in order, and none of
        # them is the end point until the last one.
        xs = [call.args[0] for call in long_moves]
        self.assertEqual(xs, sorted(xs))
        self.assertNotEqual(xs[0], 400)
        self.assertTrue(all(call.args[1] == 200 for call in long_moves))

    def test_a_stop_mid_drag_ends_the_travel_and_releases_once(self):
        """A stop is interruptible; the release that pins the button is the next test."""
        engine = PressEngine(self.drag_settings(), on_status=lambda _m: None)

        with mock.patch("autoclicker.engine.pyautogui") as pg:
            # The stop lands after the first move, as F12 or Stop would mid-drag.
            pg.moveTo.side_effect = lambda *_args, **_kwargs: engine.stop()
            engine._press_action(engine.settings)

        self.assertEqual(pg.mouseDown.call_count, 1)
        self.assertEqual(pg.mouseUp.call_count, 1)
        # The travel was cut short instead of running to its end point.
        self.assertEqual(pg.moveTo.call_count, 1)

    def test_an_exception_during_the_travel_still_releases(self):
        engine = PressEngine(self.drag_settings(), on_status=lambda _m: None)

        with mock.patch("autoclicker.engine.pyautogui") as pg:
            pg.moveTo.side_effect = RuntimeError("the display went away")
            with self.assertRaises(RuntimeError):
                engine._press_action(engine.settings)

        self.assertEqual(pg.mouseDown.call_count, 1)
        self.assertEqual(pg.mouseUp.call_count, 1)

    def test_the_end_of_a_run_releases_the_button_once(self):
        settings = self.drag_settings()
        settings.actions = [
            {"input_type": "mouse", "use_fixed_position": True,
             "fixed_x": 100, "fixed_y": 200,
             "drag": {"to_x": 400, "to_y": 200, "duration_ms": 20}}
        ]
        statuses = []

        with mock.patch("autoclicker.engine.pyautogui") as pg:
            engine = PressEngine(settings, on_status=statuses.append)
            engine.start()
            engine._thread.join(timeout=3)

        self.assertFalse(engine.running)
        self.assertEqual(engine.count, 1)
        self.assertEqual(pg.mouseDown.call_count, 1)
        self.assertEqual(pg.mouseUp.call_count, 1)
        self.assertEqual(statuses[-1], ("done", 1))

    def test_a_deadline_inside_a_drag_lets_the_drag_finish_and_then_stops(self):
        """A drag in flight is the action in flight: it completes, then the run ends.

        Cutting the travel at the deadline would land the target in a state
        nobody scripted, so the deadline arrives after the drag, not inside it -
        the same allowance a hold already gets, and at most one drag late.
        """
        settings = self.drag_settings(
            drag={"to_x": 400, "to_y": 200, "duration_ms": 200},
            repeat_until_stopped=True,
            stop_after_seconds=0.06,
        )
        statuses = []

        with mock.patch("autoclicker.engine.pyautogui") as pg:
            engine = PressEngine(settings, on_status=statuses.append)
            engine.start()
            engine._thread.join(timeout=3)

        self.assertFalse(engine.running)
        self.assertEqual(engine.count, 1)
        self.assertEqual(pg.mouseUp.call_count, 1)
        # Every slice of the travel ran and the pointer reached the end point.
        self.assertEqual(pg.moveTo.call_count, 10)
        self.assertEqual(pg.moveTo.call_args, mock.call(400, 200))
        # The deadline still ended the run, one drag later than the limit.
        self.assertIn("limit", [message[0] for message in statuses])
        self.assertEqual(statuses[-1], ("done", 1))

    def test_a_plain_mouse_step_never_presses_or_releases(self):
        settings = self.drag_settings(drag={})

        with mock.patch("autoclicker.engine.pyautogui") as pg:
            PressEngine(settings, on_status=lambda _m: None)._press_action(settings)

        self.assertEqual(pg.mouseDown.call_count, 0)
        self.assertEqual(pg.mouseUp.call_count, 0)
        self.assertEqual(pg.click.call_count, 1)

    def test_a_drag_with_a_broken_payload_runs_as_the_click_it_was(self):
        for payload in ({}, None, {"to_x": "far"}, {"to_x": 1, "to_y": 2, "duration_ms": "soon"}):
            settings = self.drag_settings(drag=payload)
            with mock.patch("autoclicker.engine.pyautogui") as pg:
                PressEngine(settings, on_status=lambda _m: None)._press_action(settings)

            self.assertEqual(pg.mouseDown.call_count, 0, payload)
            self.assertEqual(pg.click.call_count, 1, payload)


if __name__ == "__main__":
    unittest.main()
