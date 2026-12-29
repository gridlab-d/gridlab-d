import runpy
import sys
import unittest
from pathlib import Path
from unittest.mock import DEFAULT, patch


SCRIPT = Path(__file__).resolve().parent.parent / "example_app_hvac_group_controller.py"


class ControllerCommandLineTest(unittest.TestCase):
    def run_script(self, arguments):
        with (
            patch.object(sys, "argv", [str(SCRIPT), *arguments]),
            patch("os.chdir"),
            patch("builtins.print"),
            patch("gridlabd.GridLabD") as gridlabd,
            patch.multiple(
                "matplotlib.pyplot", figure=DEFAULT, plot=DEFAULT, xlabel=DEFAULT,
                ylabel=DEFAULT, title=DEFAULT, xticks=DEFAULT, tight_layout=DEFAULT,
                show=DEFAULT,
            ),
        ):
            gld = gridlabd.return_value
            gld.load.return_value = 0
            gld.get_objects_by_class.return_value = [f"house{i}" for i in range(10)]
            gld.get_starttime.return_value = "2000-01-01T00:00:00"
            gld.get_stoptime.return_value = "2000-01-02T00:00:00"
            gld.get_time.return_value = (0, "2000-01-01T00:00:00")
            gld.step.return_value = (0, "2000-01-02T00:00:00")
            gld.get_object_properties.return_value = {"hvac_load": 0.0}
            gld.get_property.return_value = (0, "70")
            gld.set_property.return_value = 0
            runpy.run_path(str(SCRIPT), run_name="__main__")
            return gld.set_property.call_count

    def test_default_and_custom_targets_reach_controller(self):
        self.assertEqual(self.run_script([]), 14)
        self.assertEqual(self.run_script(["--target-hvacs-on", "3"]), 6)

    def test_invalid_targets_are_rejected(self):
        for value in ("-1", "11", "not-an-integer"):
            with self.subTest(value=value):
                with self.assertRaises(SystemExit) as error:
                    self.run_script(["--target-hvacs-on", value])
                self.assertEqual(error.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
