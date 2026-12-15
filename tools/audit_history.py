#!/usr/bin/env python3
"""Read-only heuristic scan of reachable Git history; never print matched values."""
import collections
import json
import re
import subprocess

PATTERNS = {
    'private_key_header': rb'-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----',
    'github_token_shape': rb'\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b',
    'openai_token_shape': rb'\bsk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{30,}\b',
    'aws_access_key_shape': rb'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b',
    'personal_path_candidate': rb'/(?:home|Users)/[A-Za-z0-9_.-]+/|/mnt/[A-Za-z0-9_.-]+/',
}
SENSITIVE_PATH = re.compile(
    r'(?:^|/)(?:Books|Courses|backups|\.env(?:\.[^/]+)?|config\.json|id_(?:rsa|ed25519))(?:/|$)|'
    r'\.(?:sqlite3?|db|pem|p12|pfx|libra\.zip|pdf|epub|fb2|tsv|log)$', re.I)
MAX_BLOB = 16 * 1024 * 1024


def git(*args):
    return subprocess.check_output(['git', *args])


def main():
    if git('rev-parse', '--is-shallow-repository').strip() != b'false':
        raise SystemExit('Full history required (fetch-depth: 0)')
    objects = {}
    sensitive = set()
    for line in git('rev-list', '--objects', '--all').splitlines():
        oid, _, path = line.partition(b' ')
        objects[oid] = path
        if path and SENSITIVE_PATH.search(path.decode('utf-8', 'replace')):
            sensitive.add(oid)
    counts = collections.Counter()
    hits = {name: 0 for name in PATTERNS}
    authors = collections.Counter()
    regex = {name: re.compile(pattern) for name, pattern in PATTERNS.items()}
    with subprocess.Popen(['git', 'cat-file', '--batch'], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
        for oid in objects:
            p.stdin.write(oid+b'\n')
            p.stdin.flush()
            header = p.stdout.readline().split()
            if len(header) != 3 or header[0] != oid:
                raise RuntimeError('Cannot read Git object')
            kind = header[1].decode('ascii')
            size = int(header[2])
            counts[kind] += 1
            if size > MAX_BLOB:
                remaining = size
                while remaining:
                    chunk = p.stdout.read(min(remaining, 1024*1024))
                    if not chunk:
                        raise RuntimeError('Truncated object')
                    remaining -= len(chunk)
                counts['oversize_unscanned'] += 1
                data = None
            else:
                data = p.stdout.read(size)
                if len(data) != size:
                    raise RuntimeError('Truncated object')
            if p.stdout.read(1) != b'\n':
                raise RuntimeError('Invalid object separator')
            if data is None:
                continue
            if kind == 'blob' and b'\0' in data:
                counts['binary_blob'] += 1
                continue
            if kind in ('blob', 'commit', 'tag'):
                for name, pattern in regex.items():
                    hits[name] += bool(pattern.search(data))
            if kind == 'commit':
                for line in data.split(b'\n'):
                    if not line:
                        break
                    if line.startswith(b'author '):
                        match = re.search(rb'<([^<>]*)>', line)
                        if not match:
                            authors['missing'] += 1
                        elif match.group(1).lower().endswith(b'@users.noreply.github.com'):
                            authors['github_noreply'] += 1
                        else:
                            authors['other'] += 1
                        break
        p.stdin.close()
        if p.wait() != 0:
            raise RuntimeError('Git object scan failed')
    report = {
        'refs': len(git('for-each-ref', '--format=%(refname)').splitlines()),
        'unique_reachable_objects': len(objects),
        'object_counts': dict(counts),
        'sensitive_path_candidates': len(sensitive),
        'pattern_candidate_objects': hits,
        'author_email_categories': dict(authors),
        'limitations': 'Heuristic counts only; aliases, unrecognized secrets, binary/oversize content, unreachable objects and inaccessible refs require separate review. No matched values printed.',
    }
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
