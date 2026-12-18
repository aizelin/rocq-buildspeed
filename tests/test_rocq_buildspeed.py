# SPDX-License-Identifier: Apache-2.0
"""Tests of rocq_buildspeed on a synthetic four-module project (no Rocq needed)."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import rocq_buildspeed as rb  # noqa: E402


def write_module(root, name, sentences):
    """Write NAME.v from [(text, seconds)] (one sentence per line) and the matching NAME.time with correct offsets."""
    src, rows, pos = '', [], 0
    for text, secs in sentences:
        a = pos
        src += text + '\n'
        b = a + len(text)
        rows.append('Chars %d - %d [%s] %.3f secs (%.3fu,0.000s)\n' % (a, b, text.replace(' ', '~'), secs, secs))
        pos = b + 1
    path = os.path.join(root, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.v', 'w', encoding='utf-8', newline='\n') as f:
        f.write(src)
    with open(path + '.time', 'w', encoding='utf-8', newline='\n') as f:
        f.writelines(rows)


def proof(stmt, tac, term, t_stmt, t_tac, t_term):
    return [(stmt, t_stmt), ('Proof.', 0.0), (tac, t_tac), (term, t_term)]


class Project(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        write_module(self.root, 'A', [('(* Qed. in a comment *)', 0.0)] + proof('Lemma a : True.', 'exact I.', 'Qed.', 1, 4, 15))
        write_module(self.root, 'sub/B', [('Definition x := 1.', 2.0)])
        write_module(self.root, 'C', proof('Lemma c : True.', 'exact I.', 'Qed.', 1, 2, 7))
        write_module(self.root, 'D', proof('Lemma d : True.', 'exact I.', 'Qed.', 1, 1, 8))
        with open(os.path.join(self.root, 'deps.mk'), 'w') as f:
            f.write('# generated\n'
                    'A.vo A.glob A.v.beautified A.required_vo: A.v\n'
                    './sub/B.vo ./sub/B.glob: sub/B.v A.vo \\\n  other/Missing.vo\n'
                    'C.vo C.glob: C.v ./A.vo\n'
                    'D.vo D.glob: D.v sub/B.vo C.vo | order_only.vo\n')

    def tearDown(self):
        self.tmp.cleanup()

    def run_report(self, **kw):
        args = dict(root=self.root, deps_path=os.path.join(self.root, 'deps.mk'), top=5, jobs=[1, 2, 4], cores=0, smt_gain=1.25)
        args.update(kw)
        return rb.analyse(args['root'], args['deps_path'], args['top'], args['jobs'], args['cores'], args['smt_gain'])

    def test_work_and_critical_path(self):
        r = self.run_report()
        self.assertEqual(r['modules'], 4)
        self.assertAlmostEqual(r['work'], 42.0)
        self.assertAlmostEqual(r['critical_path'], 40.0)           # A + C + D
        self.assertEqual(r['critical_path_modules'], ['A', 'C', 'D'])

    def test_vos_skips_proofs_ended_by_qed(self):
        r = self.run_report()
        # A: 1 + 0 + 4 + 15 -> keeps 1 ; C keeps 1 ; D keeps 1 ; B keeps 2. Statements are kept, the proof bodies and Qed are not.
        self.assertAlmostEqual(r['work_vos'], 5.0)
        self.assertAlmostEqual(r['critical_path_vos'], 4.0)       # A + B + D: B has no proof to skip
        self.assertAlmostEqual(r['kinds']['Qed'], 4 + 15 + 2 + 7 + 1 + 8)
        self.assertEqual(r['offsets_not_recognised'], [])

    def test_defined_is_kept(self):
        write_module(self.root, 'C', proof('Lemma c : True.', 'exact I.', 'Defined.', 1, 2, 7))
        r = self.run_report()
        self.assertAlmostEqual(r['kinds']['Defined'], 9.0)
        self.assertAlmostEqual(r['work_vos'], 5.0 + 9.0)

    def test_comment_does_not_end_a_proof(self):
        r = self.run_report()
        # the comment mentions Qed. but is blanked out: only the statements a, c, d (1 s each) and the definition (2 s) stay 'other'
        self.assertAlmostEqual(r['kinds'].get('other', 0.0), 1 + 1 + 1 + 2)

    def test_schedule(self):
        r = self.run_report()
        by = {j['jobs']: j for j in r['jobs']}
        self.assertAlmostEqual(by[1]['normal'], 42.0)
        self.assertAlmostEqual(by[2]['normal'], 40.0)
        self.assertAlmostEqual(by[4]['normal'], 40.0)
        self.assertAlmostEqual(by[2]['bound_normal'], 40.0)

    def test_without_deps_everything_is_parallel(self):
        r = self.run_report(deps_path=None)
        self.assertFalse(r['have_deps'])
        self.assertAlmostEqual(r['critical_path'], 20.0)
        self.assertAlmostEqual(r['jobs'][-1]['normal'], 20.0)

    def test_smt_model(self):
        rate = rb.rate_model(5, 1.25)
        self.assertEqual(rate(5), 1.0)
        self.assertAlmostEqual(rate(10) * 10, 6.25)             # 10 threads deliver 5 * 1.25 cores of work
        self.assertAlmostEqual(rate(20) * 20, 6.25)
        w = {'j%d' % i: 10.0 for i in range(10)}
        self.assertAlmostEqual(rb.simulate(w, {}, 10, rate), 16.0)
        self.assertAlmostEqual(rb.simulate(w, {}, 5, rate), 20.0)

    def test_cycle_is_reported(self):
        with self.assertRaises(ValueError):
            rb.toposort(['x', 'y'], {'x': ['y'], 'y': ['x']})
        with open(os.path.join(self.root, 'deps.mk'), 'a') as f:
            f.write('A.vo: D.vo\n')
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = rb.main(['report', self.root])
        self.assertEqual(code, 2)
        self.assertIn('cycle', err.getvalue())

    def test_cli_text_and_json(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(rb.main(['report', self.root, '-j', '1,2']), 0)
        text = out.getvalue()
        self.assertIn('critical path', text)
        self.assertIn('slowest sentences', text)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rb.main(['report', self.root, '--json'])
        self.assertAlmostEqual(json.loads(out.getvalue())['work'], 42.0)

    def test_empty_directory_is_an_error(self):
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(SystemExit):
                rb.analyse(empty, None, 3, [1], 0, 1.25)

    def test_utf8_source_offsets(self):
        # offsets counted in characters (not bytes) must still be recognised
        write_module(self.root, 'E', [('Definition é := 1.', 1.0)] + proof('Lemma e : True.', 'exact I.', 'Qed.', 1, 1, 3))
        r = self.run_report()
        self.assertEqual(r['offsets_not_recognised'], [])


if __name__ == '__main__':
    unittest.main()
