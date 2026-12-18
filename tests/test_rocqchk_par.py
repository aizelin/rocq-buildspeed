# SPDX-License-Identifier: Apache-2.0
"""Tests of scripts/rocqchk-par.sh with a stub checker (no Rocq needed; needs bash)."""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, '..', 'scripts', 'rocqchk-par.sh')
STUB = """#!/usr/bin/env bash
# stub rocqchk: records the last module it was asked to check, may sleep, fails on modules named bad.*
last="${@: -1}"
echo "start $last" >> "$STUB_LOG"
sleep "${STUB_SLEEP:-0}"
for a in "$@"; do case "$a" in /*) ;; *bad*) echo "Error: boom in $a"; exit 3;; esac; done
printf '* Axioms:\\n  ax_b\\n  ax_a\\n\\n'
"""


@unittest.skipUnless(shutil.which('bash'), 'bash needed')
class RocqchkPar(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.t = self.tmp.name
        self.stub = os.path.join(self.t, 'stub.sh')
        with open(self.stub, 'w', newline='\n') as f:
            f.write(STUB)
        os.chmod(self.stub, os.stat(self.stub).st_mode | stat.S_IEXEC)
        self.log = os.path.join(self.t, 'stub.log')
        self.libs = {}
        for name, size, files in (('small', 100, ['a', 'sub/b']), ('mid', 2000, ['c']), ('big', 3000, ['d', 'e'])):
            d = os.path.join(self.t, name)
            os.makedirs(os.path.join(d, 'sub'), exist_ok=True)
            for f in files:
                with open(os.path.join(d, f + '.vo'), 'wb') as g:
                    g.write(b'x' * (size // len(files)))
            self.libs[name] = d

    def tearDown(self):
        self.tmp.cleanup()

    def run_script(self, *args, sleep='0', out='out'):
        env = dict(os.environ, STUB_LOG=self.log, STUB_SLEEP=sleep)
        o = os.path.join(self.t, out)
        p = subprocess.run(['bash', SCRIPT, '--out', o, '--rchk', self.stub, '--spacing', '0'] + list(args),
                           env=env, capture_output=True, text=True, timeout=120)
        return p, o

    def lib_args(self, *names):
        a = []
        for n in names:
            a += ['--lib', '%s=%s:%s' % (n, self.libs[n], n.upper())]
        return a

    def summary(self, o):
        with open(os.path.join(o, 'summary.txt')) as f:
            return [re.sub(r', \d+ s|, peak \d+ MB', '', line.rstrip('\n')) for line in f]

    def test_sequential_and_parallel_agree(self):
        p1, o1 = self.run_script('-j', '1', *self.lib_args('small', 'mid', 'big'), out='o1')
        p3, o3 = self.run_script('-j', '3', *self.lib_args('small', 'mid', 'big'), out='o3')
        self.assertEqual(p1.returncode, 0, p1.stderr)
        self.assertEqual(p3.returncode, 0, p3.stderr)
        self.assertEqual(self.summary(o1), self.summary(o3))
        self.assertEqual(self.summary(o1)[0], 'small : OK - 2 modules, 2 axioms'.replace(', 2 axioms', ', 2 axioms'))
        for n in ('small', 'mid', 'big'):
            with open(os.path.join(o1, n + '.axioms')) as a, open(os.path.join(o3, n + '.axioms')) as b:
                self.assertEqual(a.read(), b.read())
            with open(os.path.join(o3, n + '.axioms')) as b:
                self.assertEqual(b.read().split(), ['ax_a', 'ax_b'])

    def test_biggest_library_starts_first(self):
        p, _ = self.run_script('-j', '2', '--order', 'size', *self.lib_args('small', 'mid', 'big'), sleep='1')
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(self.log) as f:
            starts = [line.split()[1] for line in f]
        # the last module of each library's sorted list: BIG.e, MID.c, SMALL.sub.b
        self.assertEqual(starts, ['BIG.e', 'MID.c', 'SMALL.sub.b'])

    def test_given_order(self):
        p, _ = self.run_script('-j', '2', '--order', 'given', *self.lib_args('small', 'mid', 'big'), sleep='1')
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(self.log) as f:
            starts = [line.split()[1] for line in f]
        self.assertEqual(starts, ['SMALL.sub.b', 'MID.c', 'BIG.e'])

    def test_failure_gives_nonzero_in_both_modes(self):
        bad = os.path.join(self.t, 'badlib')
        os.makedirs(bad)
        with open(os.path.join(bad, 'bad.vo'), 'wb') as f:
            f.write(b'x')
        for j in ('1', '2'):
            p, o = self.run_script('-j', j, '--lib', 'badlib=%s:BADLIB' % bad, *self.lib_args('mid'), out='f' + j)
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            with open(os.path.join(o, 'summary.txt')) as f:
                s = f.read()
            self.assertIn('badlib : FAILED rc=3', s)
            self.assertIn('first error: Error: boom', s)
            self.assertIn('mid : OK', s)

    def test_library_without_vo_fails(self):
        empty = os.path.join(self.t, 'empty')
        os.makedirs(empty)
        p, o = self.run_script('-j', '2', '--lib', 'empty=%s:E' % empty, *self.lib_args('mid'), out='e')
        self.assertEqual(p.returncode, 1)
        with open(os.path.join(o, 'summary.txt')) as f:
            self.assertIn('empty : FAILED - no .vo', f.read())

    def test_usage_errors(self):
        for args in (['-j', 'abc'], ['-j', '0'], ['--order', 'x'], [], ['--lib', 'noequals']):
            p, _ = self.run_script(*(args + (self.lib_args('mid') if args and args[0] != '--lib' else [])), out='u')
            self.assertEqual(p.returncode, 2, (args, p.stdout, p.stderr))

    def test_auto(self):
        p, _ = self.run_script('-j', 'auto', *self.lib_args('small', 'mid', 'big'))
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_load_paths_are_passed(self):
        stub2 = os.path.join(self.t, 'stub2.sh')
        with open(stub2, 'w', newline='\n') as f:
            f.write('#!/usr/bin/env bash\necho "$@" > "$STUB_LOG"\nprintf "* Axioms:\\n  a\\n\\n"\n')
        os.chmod(stub2, os.stat(stub2).st_mode | stat.S_IEXEC)
        env = dict(os.environ, STUB_LOG=self.log)
        o = os.path.join(self.t, 'lp')
        p = subprocess.run(['bash', SCRIPT, '--out', o, '--rchk', stub2, '-Q', '/dep', 'Dep', '-R', '/dep2', 'Dep2'] + self.lib_args('mid'),
                           env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        with open(self.log) as f:
            got = f.read()
        self.assertTrue(got.startswith('-o -silent -Q /dep Dep -R /dep2 Dep2 -R '), got)
        self.assertTrue(got.strip().endswith('MID.c'), got)


if __name__ == '__main__':
    unittest.main()
