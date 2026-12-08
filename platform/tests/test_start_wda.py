import subprocess
import sys
from pathlib import Path

from click import unstyle


def cli_help(*args):
    result = subprocess.run(
        [sys.executable, *args, '--help'], capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return unstyle(result.stdout)


def test_wda_launcher_imports_with_installed_dependencies():
    launcher = Path(__file__).resolve().parents[1] / 'start-wda.py'
    assert '--prepare-only' in cli_help(str(launcher))


def test_pymobiledevice3_cli_supports_wda_launcher_options():
    help_text = cli_help('-m', 'pymobiledevice3', 'developer', 'dvt', 'xcuitest')
    assert 'bundle_id' in help_text.casefold()
    assert '--udid' in help_text
    assert '--userspace' in help_text
