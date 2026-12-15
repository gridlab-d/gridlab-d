import sys
import unittest
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from queue import Queue
from unittest.mock import Mock, patch

from matplotlib.figure import Figure

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from example_app_gld_monitor import (
    GLD, HOUSE_1_SERIES, HOUSE_2_SERIES, MultiSeriesSimulationGUI, SimulationGUI,
)


class ParseGridlabdTimeTest(unittest.TestCase):
    def setUp(self):
        self.gld = GLD.__new__(GLD)

    def test_iso_timestamp_retains_offset(self):
        result = self.gld.parse_gld_time("1999-12-31T16:01:00-08:00")
        self.assertEqual(result, datetime(1999, 12, 31, 16, 1, tzinfo=timezone(-timedelta(hours=8))))
        self.assertEqual(result.utcoffset(), -timedelta(hours=8))

    def test_legacy_timestamp_with_timezone_abbreviation(self):
        result = self.gld.parse_gld_time("1999-12-31 16:01:00 PST")
        self.assertEqual(result, datetime(1999, 12, 31, 16, 1))

    def test_invalid_timestamp_raises(self):
        with self.assertRaises(ValueError):
            self.gld.parse_gld_time("not a timestamp")


class TemperatureTest(unittest.TestCase):
    def setUp(self):
        self.app = SimulationGUI.__new__(SimulationGUI)

    def test_numeric_and_legacy_temperatures(self):
        for value in (70.0005, " +70.0005 degF ", "70.0005"):
            with self.subTest(value=value):
                self.assertEqual(self.app.get_temperature_value(value), 70.0005)

    def test_invalid_temperature_raises(self):
        with self.assertRaises(ValueError):
            self.app.get_temperature_value("invalid degF")

    def test_simulation_uses_numeric_temperatures(self):
        self.app.simulation_running = True
        self.app.data_queue = Queue()
        app = self.app

        class FakeGLD:
            def __init__(self, *args):
                self.gld = self
                self.steps = 0
                self.setpoints = []

            def set_time_step(self, step_size):
                pass

            def step(self):
                self.steps += 1
                if self.steps == 500:
                    app.simulation_running = False
                return 0, datetime(2000, 1, 1)

            def get_object_properties(self, name):
                return {"air_temperature": 70.5 if name == "house1" else 71.5}

            def set_property(self, *args):
                self.setpoints.append(args)

        fake_gld = FakeGLD()
        with patch("example_app_gld_monitor.GLD", return_value=fake_gld), patch("example_app_gld_monitor.time.sleep"):
            self.app.run_simulation()

        plot = MultiSeriesSimulationGUI.__new__(MultiSeriesSimulationGUI)
        plot.data_queue = Queue()
        plot.series_data = {}
        plot.series_lines = {}
        plot.colors = []
        plot.fig = Figure()
        plot.ax = plot.fig.subplots()
        plot.line, = plot.ax.plot([], [])
        plot.time_data = deque()
        plot.value_data = deque()
        plot.date_format_var = Mock()
        plot.date_format_var.get.return_value = "full"
        plot.add_data_series(HOUSE_1_SERIES, "blue")
        plot.add_data_series(HOUSE_2_SERIES, "red")
        plot.data_queue.put(self.app.data_queue.get_nowait())
        plot.data_queue.put(self.app.data_queue.get_nowait())
        plot.update_plot(None)

        self.assertEqual(list(plot.series_lines[HOUSE_1_SERIES].get_ydata()), [70.5])
        self.assertEqual(list(plot.series_lines[HOUSE_2_SERIES].get_ydata()), [71.5])
        self.assertEqual(fake_gld.setpoints, [("house1", "cooling_setpoint", "71.5")])


if __name__ == "__main__":
    unittest.main()
