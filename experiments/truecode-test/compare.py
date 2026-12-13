"""Compare a nine-step experiment with the earlier ten-commit implementation."""
import argparse
import json
from pathlib import Path
import subprocess

INITIAL = '82363206b17354a247585a42aea3c33c95174319'
REFERENCE = '46bbd037b6be430959564fcfe7c05099bdf1790a'


def git(*command):
    return subprocess.check_output(['git', '--no-replace-objects', '-C', args.repo, *command], text=True).strip()


def commits(head, expected):
    revisions = git('rev-list', '--reverse', '--first-parent', INITIAL + '..' + head).splitlines()
    if len(revisions) != expected or git('rev-parse', revisions[0] + '^') != INITIAL:
        raise ValueError(f'Expected {expected} steps starting at {INITIAL}')
    return revisions


def stats(sha):
    changes = git('diff', '--no-renames', '--numstat', sha + '^', sha).splitlines()
    paths = [line.split('\t', 2)[2] for line in changes]
    return dict(sha=sha, files=len(paths), added=sum(int(c.split('\t')[0]) for c in changes),
                removed=sum(int(c.split('\t')[1]) for c in changes),
                code=any(p.startswith(('WebApi/', 'DataAccessLayer/', 'Common/')) and p.endswith('.cs') for p in paths),
                tests=any(p.startswith('WebApi.Tests/') and p.endswith('.cs') for p in paths))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo', type=Path)
    parser.add_argument('candidate')
    args = parser.parse_args()
    reference = commits(REFERENCE, 10)
    result = []
    for n, sha in enumerate(commits(args.candidate, 9), start=1):
        step = f'FC-{n:02d}'
        current = stats(sha)
        for rev in (sha, reference[n - 1]):
            if not git('show', '-s', '--format=%s', rev).startswith(step + ' '):
                raise ValueError(f'Unexpected order at {rev}')
        if not current['code'] or not current['tests']:
            raise ValueError(f'Missing application or test diff in {step}')
        if 'MediatR' not in git('show', sha + ':WebApi/WebApi.csproj'):
            raise ValueError(f'Missing MediatR dependency in {step}')
        result.append(dict(step=step, candidate=current, reference=stats(reference[n - 1])))
    print(json.dumps(dict(initial=INITIAL, steps=result, referenceFix=stats(reference[-1])), indent=2))
