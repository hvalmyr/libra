import importlib.util
import pathlib
import tempfile
import unittest
from unittest.mock import patch, mock_open
import subprocess

ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('desktop_launcher',ROOT/'launcher.py')
launcher=importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)
URL='http://127.0.0.1:18764/'

class DesktopLauncher(unittest.TestCase):
    def command(self,default,available):
        with patch.object(launcher.subprocess,'check_output',return_value=default), patch.object(launcher.shutil,'which',side_effect=available.get):
            return launcher.window_command(URL)

    def test_prefer_chromium_default_profile(self):
        self.assertEqual(self.command('google-chrome.desktop\n',{'chromium':'/usr/bin/chromium','google-chrome':'/usr/bin/google-chrome'}),['/usr/bin/google-chrome','--no-first-run','--no-default-browser-check','--app='+URL])

    def test_unknown_default_uses_known_browser(self):
        self.assertEqual(self.command('firefox.desktop',{'chromium':'/usr/bin/chromium'}),['/usr/bin/chromium','--no-first-run','--no-default-browser-check','--app='+URL])

    def test_app_mode_preserves_profile_and_security(self):
        for names in launcher.BROWSERS.values():
            name=names[0]
            command=self.command('unknown.desktop',{name:'/usr/bin/'+name})
            self.assertEqual(command,['/usr/bin/'+name,'--no-first-run','--no-default-browser-check','--app='+URL])

    def test_no_browser_explicit_error(self):
        with self.assertRaisesRegex(SystemExit,'library --browser'):
            self.command('unknown.desktop',{})

    def test_xdg_failure_uses_known_browser(self):
        with patch.object(launcher.subprocess,'check_output',side_effect=subprocess.TimeoutExpired('xdg-settings',2)),patch.object(launcher.shutil,'which',side_effect={'chromium-browser':'/usr/bin/chromium-browser'}.get):
            self.assertEqual(launcher.window_command(URL),['/usr/bin/chromium-browser','--no-first-run','--no-default-browser-check','--app='+URL])

    def test_detached_launch_uses_argv_and_log(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(launcher.subprocess,'Popen') as popen:
            command=['/usr/bin/chromium','--no-first-run','--no-default-browser-check','--app='+URL]
            launcher.open_interface(command,pathlib.Path(tmp))
            self.assertEqual(popen.call_args.args,(command,))
            self.assertTrue(popen.call_args.kwargs['start_new_session'])
            self.assertNotIn('shell',popen.call_args.kwargs)
            self.assertTrue((pathlib.Path(tmp)/'desktop.log').is_file())

    def test_browser_mode_bypasses_chromium_selection(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp)
            (root/'library').mkdir()
            (root/'library/config.json').write_text(json.dumps({'port':18764,'instance':'test'}))
            (root/'library/library.sqlite3').touch()
            with patch.object(launcher,'xdg',return_value=root),patch.object(launcher.sys,'argv',['library','--browser']),patch.object(launcher,'window_command') as window,patch.object(launcher,'open_interface') as launch,patch.object(launcher.urllib.request,'build_opener') as opener:
                opener.return_value.open.return_value.__enter__.return_value.read.return_value='{"app":"library-3","instance":"test"}'
                launcher.main()
                window.assert_not_called()
                launch.assert_called_once_with(['xdg-open',URL],root/'library')

    def test_headless_modes_and_desktop_url(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root=pathlib.Path(tmp)
            (root/'library').mkdir()
            (root/'library/config.json').write_text(json.dumps({'port':18764,'instance':'test'}))
            (root/'library/library.sqlite3').touch()
            with patch.object(launcher,'xdg',return_value=root),patch.object(launcher,'window_command',return_value=['chromium','--app='+URL+'libra-desktop']) as window,patch.object(launcher,'open_interface') as launch,patch.object(launcher.urllib.request,'build_opener') as opener,patch.object(launcher.subprocess,'Popen') as popen:
                opener.return_value.open.return_value.__enter__.return_value.read.return_value='{"app":"library-3","instance":"test"}'
                for arg in ('--status','--serve-only'):
                    with patch.object(launcher.sys,'argv',['library',arg]):launcher.main()
                window.assert_not_called()
                launch.assert_not_called()
                popen.assert_not_called()
                with patch.object(launcher.sys,'argv',['library']):launcher.main()
                window.assert_called_once_with(URL+'libra-desktop')
                launch.assert_called_once()
                popen.assert_not_called()
