import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from example_app_model_edit_gui import ModelEditGUI


class ExportPathTest(unittest.TestCase):
    def setUp(self):
        self.app = ModelEditGUI.__new__(ModelEditGUI)
        self.app.input_file_var = Mock()
        self.app.output_file_var = Mock()

    def test_selecting_input_suggests_json_output(self):
        self.app.output_file_var.get.return_value = ""
        with patch("example_app_model_edit_gui.filedialog.askopenfilename", return_value="/tmp/houses.glm"):
            self.app._pick_input_file()
        self.app.output_file_var.set.assert_called_once_with("/tmp/houses_edited.json")

    def test_save_dialog_defaults_to_json(self):
        with patch("example_app_model_edit_gui.filedialog.asksaveasfilename", return_value="out.json") as dialog:
            self.app._pick_output_file()
        self.assertEqual(dialog.call_args.kwargs["defaultextension"], ".json")
        self.app.output_file_var.set.assert_called_once_with("out.json")

    def test_output_must_be_json(self):
        with tempfile.TemporaryDirectory() as directory:
            input_path = Path(directory) / "houses.glm"
            input_path.touch()
            self.app.input_file_var.get.return_value = str(input_path)
            self.app.output_file_var.get.return_value = str(input_path.with_suffix(".json"))
            self.assertEqual(self.app._validate_paths()[1].suffix, ".json")
            self.app.output_file_var.get.return_value = str(input_path.with_name("houses_edited.glm"))
            with self.assertRaisesRegex(ValueError, r"\.json extension"):
                self.app._validate_paths()


if __name__ == "__main__":
    unittest.main()
