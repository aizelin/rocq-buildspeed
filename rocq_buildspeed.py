#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""rocq-buildspeed: where does the time of a Rocq build go, and what would speed it up?

Reads the per-sentence timing files that ``rocq c -time-file M.time M.v`` writes and the module dependencies
(``rocq dep`` / ``coqdep`` output, for example a ``deps.mk``), then reports, without building anything:

* the total work, the critical path and the slowest sentences;
* how much of the time sits in proofs ended by ``Qed`` (skipped by ``-vos``) and what the critical path becomes without it;
* how long ``make -jN`` takes in a list-scheduling simulation, optionally with an SMT throughput model,
  so you can see the value of N past which more jobs do not help.

Standard library only. Every estimate is derived from timings of an earlier build: it is a model, not a measurement.
"""
import argparse
import bisect
import collections
import heapq
import json
import os
import re
import sys

__version__ = "0.1.0"

TIME_LINE = re.compile(r'^Chars (\d+) - (\d+) \[(.*)\] (\d+(?:\.\d+)?) secs')
INTRO = re.compile(
    r'(?m)^[ \t]*(?:#\[[^\]]*\][ \t]*)?(?:(?:Local|Global|Polymorphic|Program|Monomorphic)[ \t]+)*'
    r'(?:Lemma|Theorem|Corollary|Fact|Remark|Proposition|Example|Instance|Definition|Fixpoint|CoFixpoint|Function|Goal|Let|Ltac|'
    r'Next[ \t]+Obligation|Obligation|Record|Inductive|Notation|Section|End|Require|Import|Hint|Module|Variable|Context|'
    r'Arguments|Set|Unset|Ltac2)\b')
TERM = re.compile(r'\b(Qed|Defined|Admitted|Abort|Save)[ \t\r\n]*\.')
TERM_HEAD = re.compile(r'(Qed|Defined|Admitted|Abort|Save)\b')


# ----------------------------------------------------------------------------- reading the inputs
def strip_comments(s):
    """Blank out comments (nested) and keep string literals, so that offsets stay valid."""
    out = list(s)
    i, n, depth = 0, len(s), 0
    while i < n:
        c = s[i]
        if depth == 0 and c == '"':
            i += 1
            while i < n:
                if s[i] == '"':
                    if i + 1 < n and s[i + 1] == '"':
                        i += 2
                        continue
                    break
                i += 1
            i += 1
            continue
        if c == '(' and i + 1 < n and s[i + 1] == '*':
            depth += 1
            out[i] = out[i + 1] = ' '
            i += 2
            continue
        if depth > 0:
            if c == '*' and i + 1 < n and s[i + 1] == ')':
                depth -= 1
                out[i] = out[i + 1] = ' '
                i += 2
                continue
            if c != '\n':
                out[i] = ' '
        i += 1
    return ''.join(out)


def read_time_file(path):
    """[(first_char, last_char, text, seconds)] of one ``-time-file`` output."""
    rows = []
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            m = TIME_LINE.match(line)
            if m:
                rows.append((int(m.group(1)), int(m.group(2)), m.group(3), float(m.group(4))))
    return rows


def parse_deps(path, modules):
    """Dependencies between the known modules from ``rocq dep`` output: ``A.vo A.glob : A.v B.vo C.vo``.

    Only ``.vo`` prerequisites are kept (``.vos``/``.vok`` rules are the same graph); a module is its path without ``.vo``,
    relative to the directory of the build, with a leading ``./`` removed.
    """
    with open(path, encoding='utf-8', errors='replace') as f:
        text = f.read().replace('\\\n', ' ')
    deps = collections.defaultdict(set)
    for line in text.splitlines():
        if ':' not in line or line.lstrip().startswith('#'):
            continue
        left, right = line.split(':', 1)
        targets = [t for t in left.split() if t.endswith('.vo')]
        if not targets:
            continue
        mod = norm(targets[0][:-3])
        for tok in right.split('|')[0].split():
            if tok.endswith('.vo'):
                d = norm(tok[:-3])
                if d != mod and d in modules:
                    deps[mod].add(d)
    return {m: sorted(deps.get(m, ())) for m in modules}


def norm(p):
    p = p.replace('\\', '/')
    while p.startswith('./'):
        p = p[2:]
    return p


def find_modules(root):
    """Modules with a ``.time`` file next to their ``.v``: {name: (time_path, v_path)}."""
    mods = {}
    for d, _, files in os.walk(root):
        for f in files:
            if f.endswith('.time'):
                base = os.path.join(d, f[:-5])
                if os.path.exists(base + '.v'):
                    mods[norm(os.path.relpath(base, root))] = (base + '.time', base + '.v')
    return mods


# ----------------------------------------------------------------------------- classifying sentences
def classify(rows, source_bytes):
    """Tag each timed sentence with the terminator of its enclosing proof: Qed, Defined, Admitted, Abort, Save, or 'other'.

    ``Chars`` offsets are bytes in some Rocq versions and characters in others: the decoding that matches the
    recorded sentence texts best is used. Returns (list of (first, last, text, seconds, kind), source_text, offsets_ok).
    """
    candidates = [source_bytes.decode('latin-1'), source_bytes.decode('utf-8', 'replace')]

    def score(src):
        k = 0
        for a, b, t, _ in rows[:40]:
            u = t.replace('~', ' ').rstrip('…').rstrip('.')[:12].strip()
            if u and src[a:b].lstrip().startswith(u):
                k += 1
        return k
    src = max(candidates, key=score)
    ok = score(src) > 0 or not rows
    cs = strip_comments(src)
    intro = [x.start() for x in INTRO.finditer(cs)]
    term = [(x.start(), x.group(1)) for x in TERM.finditer(cs)]
    out = []
    for a, b, t, secs in rows:
        head = cs[a:b].lstrip()
        kind = 'other'
        m = TERM_HEAD.match(head)
        if m:
            kind = m.group(1)
        else:
            line_start = cs.rfind('\n', 0, a) + 1
            starts_statement = INTRO.match(cs[max(0, line_start):b]) is not None
            in_proof = (not starts_statement) or head.startswith(('Proof', '-', '+', '*', '{', '}'))
            if in_proof and not INTRO.match(head):
                i = bisect.bisect_left(term, (b, ''))
                j = bisect.bisect_right(intro, a)
                if i < len(term) and (j >= len(intro) or intro[j] > term[i][0]):
                    kind = term[i][1]
        out.append((a, b, t, secs, kind))
    return out, cs, ok


# ----------------------------------------------------------------------------- graph algorithms
def toposort(ids, deps):
    indeg = {i: 0 for i in ids}
    succ = {i: [] for i in ids}
    for i in ids:
        for d in deps.get(i, ()):
            if d in indeg:
                indeg[i] += 1
                succ[d].append(i)
    stack = sorted((i for i in ids if indeg[i] == 0), reverse=True)
    order = []
    while stack:
        i = stack.pop()
        order.append(i)
        for s in succ[i]:
            indeg[s] -= 1
            if indeg[s] == 0:
                stack.append(s)
    if len(order) != len(ids):
        raise ValueError('dependency cycle: %d of %d modules can be ordered' % (len(order), len(ids)))
    return order, succ


def critical_path(order, deps, w):
    """(length, path) of the longest weighted path."""
    best, pred = {}, {}
    for i in order:
        b, p = 0.0, None
        for d in deps.get(i, ()):
            if d in best and best[d] > b:
                b, p = best[d], d
        best[i] = b + w[i]
        pred[i] = p
    end = max(order, key=lambda i: best[i])
    path, x = [], end
    while x is not None:
        path.append(x)
        x = pred[x]
    return best[end], path[::-1]


def bottom_levels(order, succ, w):
    bl = {}
    for i in reversed(order):
        bl[i] = w[i] + max((bl[s] for s in succ[i]), default=0.0)
    return bl


def rate_model(cores, smt_gain):
    """Per-job speed when k jobs run: 1 up to ``cores`` jobs, then the SMT throughput gain is shared.

    k <= cores -> 1 ; cores < k <= 2*cores -> (cores + (k - cores)*(g - 1)) / k ; k > 2*cores -> cores*g / k.
    Without ``cores`` every job always runs at full speed (an idealised machine with as many cores as jobs).
    """
    if not cores:
        return lambda k: 1.0

    def r(k):
        if k <= cores:
            return 1.0
        if k <= 2 * cores:
            return (cores + (k - cores) * (smt_gain - 1.0)) / k
        return cores * smt_gain / k
    return r


def simulate(w, deps, slots, rate):
    """List scheduling with ``slots`` parallel jobs, longest remaining path first. Returns the makespan in seconds."""
    ids = list(w)
    order, succ = toposort(ids, deps)
    prio = {i: -v for i, v in bottom_levels(order, succ, w).items()}
    pending = {i: len([d for d in deps.get(i, ()) if d in w]) for i in ids}
    ready, zero = [], []

    def push(i):
        if w[i] <= 0:
            zero.append(i)
        else:
            heapq.heappush(ready, (prio[i], i))
    for i in ids:
        if pending[i] == 0:
            push(i)
    t, done, active = 0.0, 0, {}

    def release(i):
        for s in succ[i]:
            pending[s] -= 1
            if pending[s] == 0:
                push(s)
    while done < len(ids):
        while zero:
            i = zero.pop()
            done += 1
            release(i)
        while len(active) < slots and ready:
            _, i = heapq.heappop(ready)
            active[i] = w[i]
        if not active:
            continue
        r = rate(len(active))
        dt = min(active.values()) / r
        t += dt
        for i in [i for i, left in active.items() if left - r * dt <= 1e-9]:
            del active[i]
            done += 1
            release(i)
        for i in active:
            active[i] -= r * dt
    return t


# ----------------------------------------------------------------------------- the report
def analyse(root, deps_path, top, jobs, cores, smt_gain):
    mods = find_modules(root)
    if not mods:
        raise SystemExit('rocq-buildspeed: no M.time next to an M.v under %s (build with: rocq c -time-file M.time M.v)' % root)
    dur, vos, kinds, sentences, bad_offsets = {}, {}, collections.Counter(), [], []
    for m, (tp, vp) in sorted(mods.items()):
        rows = read_time_file(tp)
        with open(vp, 'rb') as f:
            cls, cs, ok = classify(rows, f.read())
        if rows and not ok:
            bad_offsets.append(m)
        dur[m] = sum(r[3] for r in cls)
        vos[m] = sum(r[3] for r in cls if r[4] != 'Qed')
        for a, b, t, secs, kind in cls:
            kinds[kind] += secs
            sentences.append((secs, m, a, b, kind, t, cs))
    names = sorted(dur)
    if deps_path:
        deps = parse_deps(deps_path, set(names))
    else:
        deps = {m: [] for m in names}
    order, _ = toposort(names, deps)
    work = sum(dur.values())
    cp, path = critical_path(order, deps, dur)
    cpv, pathv = critical_path(order, deps, vos)
    res = dict(version=__version__, modules=len(names), work=work, work_vos=sum(vos.values()),
               kinds=dict(kinds), critical_path=cp, critical_path_vos=cpv, critical_path_modules=path,
               critical_path_vos_modules=pathv, have_deps=bool(deps_path), offsets_not_recognised=bad_offsets, jobs=[])
    rate = rate_model(cores, smt_gain)
    for j in jobs:
        res['jobs'].append(dict(jobs=j, normal=simulate(dur, deps, j, rate), vos=simulate(vos, deps, j, rate),
                                bound_normal=max(cp, work / j), bound_vos=max(cpv, res['work_vos'] / j)))
    res['slowest'] = []
    for secs, m, a, b, kind, t, cs in sorted(sentences, key=lambda x: -x[0])[:top]:
        p = max([x.start() for x in INTRO.finditer(cs[:a])] or [0])
        res['slowest'].append(dict(seconds=secs, module=m, chars=[a, b], terminator=kind, sentence=t.replace('~', ' ')[:60],
                                   statement=' '.join(cs[p:p + 90].split())))
    res['path_share'] = {m: dur[m] for m in sorted(path, key=lambda x: -dur[x])[:8]}
    res['path_share_vos'] = {m: vos[m] for m in sorted(pathv, key=lambda x: -vos[x])[:8]}
    return res


def fmt_time(s):
    return '%d s (%.1f min)' % (round(s), s / 60.0) if s >= 120 else '%.1f s' % s


def render(res):
    L = []
    W, WV = res['work'], res['work_vos']
    L.append('modules: %d   total work: %s%s' % (res['modules'], fmt_time(W), '' if res['have_deps'] else '   (no --deps: graph assumed empty)'))
    if res['offsets_not_recognised']:
        L.append('warning: sentence offsets not recognised in: ' + ' '.join(res['offsets_not_recognised']))
    L.append('time by proof terminator: ' + ' ; '.join('%s %.0f s (%.1f %%)' % (k, v, 100 * v / W if W else 0)
                                                       for k, v in sorted(res['kinds'].items(), key=lambda x: -x[1])))
    L.append('')
    L.append('critical path: %s over %d modules (%.0f %% of the work)' % (fmt_time(res['critical_path']),
             len(res['critical_path_modules']), 100 * res['critical_path'] / W if W else 0))
    L.append('  largest on the path: ' + ' '.join('%s:%.0f' % kv for kv in res['path_share'].items()))
    L.append('with -vos (proofs ended by Qed skipped; upper bound):')
    L.append('  work %s (-%.1f %%), critical path %s' % (fmt_time(WV), 100 * (1 - WV / W) if W else 0, fmt_time(res['critical_path_vos'])))
    L.append('  still slow under -vos on its path: ' + ' '.join('%s:%.0f' % kv for kv in res['path_share_vos'].items()))
    L.append('')
    L.append('make -jN (list scheduling, longest remaining path first):')
    small = res['critical_path'] < 120
    unit, div = ('s', 1.0) if small else ('min', 60.0)
    L.append('  %5s %14s %14s %14s' % ('N', 'normal (%s)' % unit, 'with -vos', 'lower bound'))
    for r in res['jobs']:
        L.append('  %5d %14.1f %14.1f %14.1f' % (r['jobs'], r['normal'] / div, r['vos'] / div, r['bound_normal'] / div))
    js = res['jobs']
    for a, b in zip(js, js[1:]):
        if a['normal'] > 0 and (a['normal'] - b['normal']) / a['normal'] < 0.02:
            L.append('  -j%d -> -j%d gains less than 2 %%: the build is bounded by its critical path past -j%d.' % (a['jobs'], b['jobs'], a['jobs']))
            break
    L.append('')
    L.append('slowest sentences (seconds, module, characters, terminator of the enclosing proof, sentence << statement):')
    for s in res['slowest']:
        L.append('  %7.1f s  %-24s %d-%d  %-8s %s  <<  %s' % (s['seconds'], s['module'], s['chars'][0], s['chars'][1], s['terminator'],
                                                             s['sentence'], s['statement']))
    return '\n'.join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='rocq-buildspeed', description=__doc__.split('\n\n')[0])
    ap.add_argument('--version', action='version', version='rocq-buildspeed ' + __version__)
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('report', help='critical path, -vos estimate and make -jN simulation from .time files')
    r.add_argument('dir', help='directory holding M.v and M.time (searched recursively)')
    r.add_argument('--deps', help='output of rocq dep / coqdep (default: DIR/deps.mk or DIR/.depend if present)')
    r.add_argument('--top', type=int, default=12, help='number of slowest sentences to list (default 12)')
    r.add_argument('-j', '--jobs', default='1,2,4,6,8,10', help='comma-separated job counts to simulate (default 1,2,4,6,8,10)')
    r.add_argument('--cores', type=int, default=0, help='physical cores, to model SMT sharing (default: off, every job at full speed)')
    r.add_argument('--smt-gain', type=float, default=1.15, help='throughput of 2 threads per core relative to 1 (default 1.15, measured 1.14-1.21; used with --cores)')
    r.add_argument('--json', action='store_true', help='print JSON instead of text')
    a = ap.parse_args(argv)
    deps = a.deps
    if not deps:
        for cand in ('deps.mk', '.depend', '.Makefile.rocq.d'):
            if os.path.exists(os.path.join(a.dir, cand)):
                deps = os.path.join(a.dir, cand)
                break
    try:
        jobs = sorted({int(x) for x in a.jobs.split(',') if x.strip()})
    except ValueError:
        ap.error('--jobs expects integers separated by commas')
    if not jobs or jobs[0] < 1:
        ap.error('--jobs: every count must be at least 1')
    try:
        res = analyse(a.dir, deps, a.top, jobs, a.cores, a.smt_gain)
    except ValueError as e:
        print('rocq-buildspeed: %s' % e, file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.json else render(res))
    return 0


if __name__ == '__main__':
    sys.exit(main())
