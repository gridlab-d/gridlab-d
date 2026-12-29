import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import example_reading_data as example


class DataFormatTest(unittest.TestCase):
    def test_round_trip_and_plot_both_formats(self):
        with tempfile.TemporaryDirectory() as directory:
            for data_format, suffix in (("parquet", "parquet"), ("hdf5", "h5")):
                with self.subTest(data_format=data_format):
                    filename = Path(directory) / f"data.{suffix}"
                    with example.DataRecorder(filename, data_format, ["house1", "house2"]) as recorder:
                        for index in range(260):
                            recorder.write("2023-07-01T00:00:00-07:00",
                                           {"house1": 70.5, "house2": 71.5},
                                           index % 2, index >= 130)
                    times, temperatures, counts, big_steps = example.read_plot_data(filename)
                    self.assertEqual(len(times), 260)
                    self.assertEqual(times[0].utcoffset().total_seconds(), -7 * 3600)
                    self.assertEqual(list(temperatures["house1"]), [70.5] * 260)
                    self.assertEqual(list(temperatures["house2"]), [71.5] * 260)
                    self.assertEqual(list(counts), [index % 2 for index in range(260)])
                    self.assertEqual(list(big_steps), [index >= 130 for index in range(260)])
                    with patch.object(example.plt, "show"):
                        example.plot_air_temperature(filename)
                        example.plot_hvac_units_on(filename)
                    example.plt.close("all")

    def test_house_changes_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            for data_format, suffix in (("parquet", "parquet"), ("hdf5", "h5")):
                with self.subTest(data_format=data_format):
                    with example.DataRecorder(Path(directory) / f"data.{suffix}", data_format, ["house1"]) as recorder:
                        with self.assertRaisesRegex(ValueError, "House names changed"):
                            recorder.write("2023-07-01T00:00:00-07:00", {"house2": 71.5}, 1, False)

    def test_cli_selects_default_and_hdf5(self):
        for arguments, expected in (([], "parquet"), (["--format", "hdf5"], "h5")):
            with self.subTest(arguments=arguments), tempfile.TemporaryDirectory() as directory:
                real_recorder = example.DataRecorder
                with (
                    patch.object(sys, "argv", ["example_reading_data.py", *arguments]),
                    patch.object(example.os, "chdir"),
                    patch.object(example, "plot_air_temperature") as plot,
                    patch.object(example, "DataRecorder",
                                 side_effect=lambda name, fmt, houses: real_recorder(Path(directory) / name, fmt, houses)),
                    patch.object(example.gridlabd, "GridLabD") as gridlabd,
                ):
                    gld = gridlabd.return_value
                    gld.load.return_value = 0
                    gld.get_starttime.return_value = "2023-07-01T00:00:00-07:00"
                    gld.get_stoptime.return_value = "2023-07-03T00:00:00-07:00"
                    gld.get_objects_by_class.return_value = ["house1"]
                    gld.get_time.return_value = (0, "2023-07-01T00:00:00-07:00")
                    gld.step.return_value = (0, "2023-07-03T00:00:00-07:00")
                    gld.get_messages.return_value = []
                    gld.get_properties_by_class.side_effect = [
                        {"house1": 70.5}, {"house1": 2.0}, {"house1": "INIT"},
                    ]
                    example.main()
                filename = f"example_reading_data_output.{expected}"
                plot.assert_called_once_with(filename)
                self.assertEqual(list(example.read_plot_data(Path(directory) / filename)[1]["house1"]), [70.5])


if __name__ == "__main__":
    unittest.main()
