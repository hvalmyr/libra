import importlib.util
import pathlib
import unittest
from unittest.mock import Mock, call

ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('setup_gui_test',ROOT/'setup_gui.py')
setup=importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class SetupProgressTests(unittest.TestCase):
    def test_busy_is_indeterminate(self):
        progress=Mock()
        setup.installation_progress(progress,'busy')
        self.assertEqual(progress.mock_calls,[
            call.stop(),call.configure(mode='indeterminate',maximum=100,value=0),call.start(12)])

    def test_success_and_failure_stop_animation(self):
        for phase,value in [('done',100),('error',0)]:
            with self.subTest(phase=phase):
                progress=Mock()
                setup.installation_progress(progress,phase)
                self.assertEqual(progress.mock_calls,[
                    call.stop(),call.configure(mode='determinate',maximum=100,value=value)])
