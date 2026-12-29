import runpy
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


class MultiGridlabdExampleTest(unittest.TestCase):
    def test_checkpoints_use_named_string_paths(self):
        instances = [Mock() for _ in range(3)]
        for instance in instances:
            instance.get_time.return_value = (0, "2023-07-01T00:00:00-07:00")

        script = Path(__file__).resolve().parent.parent / "example_multi_gld.py"
        with patch("gridlabd.GridLabD", side_effect=instances), patch("builtins.print"):
            runpy.run_path(str(script), run_name="__main__")

        for index, instance in enumerate(instances, start=1):
            folder = "house_with_solar" if index == 1 else f"house_with_solar{index}"
            expected = (Path(folder) / f"model{index}_checkpoint1.json").resolve()
            instance.save_checkpoint.assert_called_once_with(str(expected))


if __name__ == "__main__":
    unittest.main()
