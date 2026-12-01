"""The app version lives in config.py only and is never behind a released tag."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from config import Config

ROOT = Path(__file__).resolve().parent.parent


def parse(v):
    return tuple(int(x) for x in v.lstrip('v').split('.'))


def test_version_is_semver():
    assert re.fullmatch(r'\d+\.\d+\.\d+', Config.VERSION)


def test_header_shows_the_config_version(client):
    html = client.get('/').get_data(as_text=True)
    assert f'v{Config.VERSION}<' in html


def test_build_workflow_takes_the_version_from_config():
    wf = (ROOT / '.github/workflows/build-desktop.yml').read_text(encoding='utf-8')
    assert not re.search(r"\|\| *'\d+\.\d+\.\d+'", wf), 'no fixed fallback version in the workflow'
    assert 'config.py' in wf


def test_version_is_not_behind_the_newest_release_tag():
    if not shutil.which('git') or not (ROOT / '.git').exists():
        pytest.skip('no git checkout')
    tags = subprocess.run(['git', 'tag', '--list', 'v*'], cwd=ROOT, capture_output=True, text=True).stdout.split()
    released = [parse(t) for t in tags if re.fullmatch(r'v\d+\.\d+\.\d+', t)]
    if not released:
        pytest.skip('no release tags')
    assert parse(Config.VERSION) >= max(released), f'config.py {Config.VERSION} is behind tag v{".".join(map(str, max(released)))}'


def test_windows_build_also_ships_a_zip_named_with_the_config_version():
    wf = (ROOT / '.github/workflows/build-desktop.yml').read_text(encoding='utf-8')
    step = wf.split('Pack the Windows program as a ZIP', 1)[1].split('- name:', 1)[0]
    assert 'config.py' in step and 'RemoteWorkTracker.exe' in step and 'Compress-Archive' in step
    assert 'RemoteWorkTracker-$version-Windows.zip' in step
    assert 'RemoteWorkTracker-Windows-zip' in wf                 # uploaded as its own artifact
