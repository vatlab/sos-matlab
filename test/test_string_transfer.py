#!/usr/bin/env python3
#
# Copyright (c) Bo Peng and the University of Texas MD Anderson Cancer Center
# Distributed under the terms of the 3-clause BSD License.
"""Data transferred between SoS and Octave must not be run as code.

These tests run the generated statements with octave-cli, without a notebook.
"""
import asyncio
import shutil
import subprocess

import pytest
from sos.utils import env

from sos_matlab.kernel import Matlab_init_statements, sos_MATLAB

pytestmark = pytest.mark.skipif(
    not shutil.which('octave-cli'), reason='Octave is not available')

# the payloads try to create a file called "marker"
STRINGS = [
    '',
    'plain',
    'a\'b"c',
    'O\'Brien $(touch marker) `touch marker`',
    '#{`touch marker`}} %(x)',
    ')\n`touch marker`\n%(',
    '$(run(`touch marker`)) """ $x',
    'x\\\'; system("touch marker"); %',
    'x\'; touch marker; \'',
    'x" + str(open("marker", "w")) + r"',
    'x""" + str(open("marker", "w")) + r"""',
    'line1\nline2\r\n\tend',
    'back\\slash\\n\\',
    '\x03\x04\x15touch marker\n\x1b["',
    'é中😀',
    'long \'"\\$# ' * 60,
]


@pytest.fixture(autouse=True)
def no_marker(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    yield
    assert not (tmp_path / 'marker').exists(), 'data was run as code'


class Kernel:
    """The part of the SoS kernel used by the language module"""

    def __init__(self):
        self.statements = []

    async def run_cell(self, code, *args, **kwargs):
        self.statements.append(code)

    def warn(self, message):
        if str(message).startswith('Failed'):
            raise AssertionError(message)


class OctaveKernel(Kernel):

    def get_response(self, code, *args, **kwargs):
        script = '\n'.join([Matlab_init_statements, *(x + ';' for x in self.statements), code, ''])
        output = subprocess.run(['octave-cli', '--no-gui', '--quiet', '--norc'], input=script, text=True,
                                capture_output=True, timeout=120, check=True).stdout
        return [('stream', {'text': output})]


def transfer_from_sos(value):
    kernel = OctaveKernel()
    env.sos_dict.set('var', value)
    asyncio.run(sos_MATLAB(kernel).get_vars(['var']))
    return kernel


def transfer_to_sos(kernel, name):
    return sos_MATLAB(kernel).put_vars([name])[name]


@pytest.mark.parametrize('value', STRINGS)
def test_string_round_trip(value):
    assert transfer_to_sos(transfer_from_sos(value), 'var') == value


def test_string_list():
    values = ['a\'b', 'c"d']
    assert transfer_to_sos(transfer_from_sos(values), 'var') == values


def test_struct_and_cell():
    kernel = OctaveKernel()
    kernel.statements.append("s = struct(); s.('a\"b') = 'c\"d'; s.e = {'f\"\"\"g', 'h '}")
    assert transfer_to_sos(kernel, 's') == {'a"b': 'c"d', 'e': ['f"""g', 'h ']}
