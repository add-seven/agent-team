"""Isolated trial of local branch gates. The backup adapter uses only local paths."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from lib.glob_match import match_any
from lib.toml_io import load_toml_file


class Rejected(ValueError):
    pass


class Trial:
    def __init__(self, authority: Path, policy: Path, records: Path):
        self.authority = authority.resolve()
        self.policy = policy.resolve()
        self.records = records.resolve()
        self.cli = Path(__file__).with_name('agentteam.py')

    @staticmethod
    def git(repo: Path, *args: str, data: str | None = None) -> str:
        result = subprocess.run(['git', '-C', str(repo), *args], input=data,
                                text=True, capture_output=True)
        if result.returncode:
            raise Rejected(result.stderr.strip() or result.stdout.strip() or 'Git command failed')
        return result.stdout.removesuffix('\n')

    def oid(self, ref: str) -> str:
        return self.git(self.authority, 'rev-parse', '--verify', ref)

    def candidate(self, checkout: Path, target: str, head: str, result: str) -> dict:
        if any(not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', value) for value in (head, result)):
            raise Rejected('candidate commits must be full object IDs')
        if any(path.is_relative_to(checkout.resolve()) for path in (self.policy, self.records, self.cli)):
            raise Rejected('control inputs must be outside candidate checkout')
        base = self.oid(f'refs/heads/{target}')
        if (self.git(checkout, 'rev-parse', 'HEAD') != result or
                self.git(checkout, 'status', '--porcelain', '--untracked-files=all', '--ignored')):
            raise Rejected('candidate checkout is dirty or at a different commit')
        if self.git(self.authority, 'show', '-s', '--format=%P', result).split() != [base, head]:
            raise Rejected('candidate parents do not match target and source')
        tree = self.oid(f'{result}^{{tree}}')
        if self.git(self.authority, 'merge-tree', '--write-tree', base, head) != tree:
            raise Rejected('candidate tree does not match the clean merge result')
        return {'target': target, 'base': base, 'head': head, 'result': result,
                'tree': tree, 'policy_sha256': hashlib.sha256(self.policy.read_bytes()).hexdigest()}

    def require_record(self, candidate: dict, name: str, checks: tuple[str, ...]) -> dict:
        path = self.records / f"{candidate['result']}.{name}.json"
        try:
            with path.open() as stream:
                record = json.load(stream)
        except (OSError, ValueError) as error:
            raise Rejected(f'missing or invalid trusted {name} record') from error
        if not isinstance(record, dict) or record.get('candidate') != candidate:
            raise Rejected(f'{name} record belongs to another candidate')
        if not isinstance(record.get('issuer'), str) or not record['issuer'].strip():
            raise Rejected(f'{name} record has no trusted issuer')
        for check in checks:
            if record.get(check) != 'passed':
                raise Rejected(f'{name} did not pass: {check}')
        return record

    def integrate(self, checkout: Path, head: str, result: str, reviewed: str,
                  work_items: list[str], hotfix: bool = False) -> dict:
        target = 'main' if hotfix else 'develop'
        candidate = self.candidate(checkout, target, head, result)
        local_ref = f'refs/heads/{target}'
        # The checkout is disposable. Copy the authority's observed base into a verification ref.
        target_ref = f'refs/remotes/trial-authority/{target}'
        self.git(checkout, 'update-ref', target_ref, candidate['base'])
        command = [sys.executable, '-B', str(self.cli), '--repo', str(checkout), '--json',
                   'verify-merge', '--policy', str(self.policy), '--target', target,
                   '--target-ref', target_ref, '--base', candidate['base'], '--head', head,
                   '--reviewed', reviewed, '--result', result]
        for work_item in work_items:
            command.extend(('--work-item', work_item))
        verified = subprocess.run(command, text=True, capture_output=True)
        if verified.returncode:
            raise Rejected(verified.stdout.strip() or verified.stderr.strip())
        paths = self.git(self.authority, 'diff', '--no-renames', '--name-only', '-z',
                         candidate['base'], result).rstrip('\0').split('\0')
        sensitive = load_toml_file(self.policy).get('paths', {}).get('sensitive', [])
        guide_change = any(path.startswith('docs/guide/') for path in paths)
        automatic = (not hotfix and guide_change and not any(match_any(path, sensitive) for path in paths)
                     and all(self.trial_docs_path(path, work_items) for path in paths)
                     and self.regular_files(result, paths))
        approvals = {'mode': 'trial-docs-policy'}
        if not automatic:
            approvals = self.require_record(candidate, 'approval', ('decision',))
        return self.write(local_ref, candidate, 'hotfix' if hotfix else 'integration',
                          work_items, approvals)

    def regular_files(self, commit: str, paths: list[str]) -> bool:
        entries = self.git(self.authority, '--literal-pathspecs', 'ls-tree', '-z', '--full-tree',
                           commit, '--', *paths).rstrip('\0').split('\0')
        regular = set()
        for entry in entries:
            metadata, separator, path = entry.partition('\t')
            if separator and metadata.startswith('100644 blob '):
                regular.add(path)
        return regular == set(paths)

    @staticmethod
    def trial_docs_path(path: str, work_items: list[str]) -> bool:
        if path.startswith('docs/guide/') and path.endswith('.md'):
            return True
        parts = path.split('/')
        if (len(parts) < 4 or parts[:2] != ['docs', 'work'] or
                not any(parts[2].startswith(item + '-') for item in work_items)):
            return False
        if len(parts) == 4:
            return parts[-1] in {'status.md', 'meta.toml', 'ledger.md', 'prd.md', 'review.md',
                                 'test-report.md', 'impl-notes.md'}
        return len(parts) == 6 and parts[3:5] == ['evidence', 'qa'] and parts[-1].endswith('.log')

    def promote(self, checkout: Path, snapshot: str, result: str) -> dict:
        candidate = self.candidate(checkout, 'main', snapshot, result)
        self.git(self.authority, 'merge-base', '--is-ancestor', snapshot, 'refs/heads/develop')
        if self.oid(f'{snapshot}^{{tree}}') != candidate['tree']:
            raise Rejected('main would differ from the tested develop snapshot')
        revisions = self.git(self.authority, 'rev-list', '--first-parent',
                             f"{candidate['base']}..{snapshot}").splitlines()
        work_items = set()
        for revision in revisions:
            receipt = self.read_receipt('integration', revision)
            if receipt is not None:
                work_items.update(receipt['work_items'])
                continue
            if self.read_receipt('backflow', revision) is None:
                raise Rejected('develop contains changes without an integration receipt')
        if not work_items:
            raise Rejected('batch has no integrated work items')
        candidate['work_items'] = sorted(work_items)
        self.require_record(candidate, 'integration', ('regression', 'build'))
        approval = self.require_record(candidate, 'approval', ('decision',))
        return self.write('refs/heads/main', candidate, 'promotion', sorted(work_items), approval)

    def backflow(self, checkout: Path, hotfix: str, result: str) -> dict:
        candidate = self.candidate(checkout, 'develop', hotfix, result)
        if self.oid('refs/heads/main') != hotfix:
            raise Rejected('backflow must use the current main hotfix')
        receipt = self.read_receipt('hotfix', hotfix)
        if receipt is None:
            raise Rejected('main has no hotfix receipt for this commit')
        evidence = self.require_record(candidate, 'integration', ('regression', 'build'))
        return self.write('refs/heads/develop', candidate, 'backflow', receipt['work_items'], evidence,
                          verify_ref=('refs/heads/main', hotfix))

    def read_receipt(self, kind: str, result: str) -> dict | None:
        ref = f'refs/agent-team/trial/{kind}/{result}'
        if ref not in self.git(self.authority, 'for-each-ref', '--format=%(refname)', ref).splitlines():
            return None
        return json.loads(self.git(self.authority, 'cat-file', 'blob', ref))

    def write(self, target_ref: str, candidate: dict, kind: str, work_items: list[str], decision: dict,
              verify_ref: tuple[str, str] | None = None) -> dict:
        if hashlib.sha256(self.policy.read_bytes()).hexdigest() != candidate['policy_sha256']:
            raise Rejected('trusted policy changed during verification')
        receipt = {'kind': kind, 'candidate': candidate, 'work_items': work_items, 'decision': decision}
        blob = self.git(self.authority, 'hash-object', '-w', '--stdin', data=json.dumps(receipt, sort_keys=True))
        ref = f"refs/agent-team/trial/{kind}/{candidate['result']}"
        verification = f'verify {verify_ref[0]} {verify_ref[1]}\n' if verify_ref else ''
        self.git(self.authority, 'update-ref', '--stdin', data=(
            f"start\n{verification}update {target_ref} {candidate['result']} {candidate['base']}\n"
            f'create {ref} {blob}\nprepare\ncommit\n'))
        return receipt

    @staticmethod
    def refs(repo: Path, *prefixes: str) -> dict[str, str]:
        raw = Trial.git(repo, 'for-each-ref', '--format=%(refname) %(objectname)', *prefixes)
        return dict(line.split(' ', 1) for line in raw.splitlines())

    def backup(self, destination: Path) -> dict[str, str]:
        """Simulate single-direction backup by fetching exact refs into a local bare repo."""
        if not destination.is_dir() or self.git(destination, 'rev-parse', '--is-bare-repository') != 'true':
            raise Rejected('local backup is unavailable')
        prefixes = ('refs/heads/main', 'refs/heads/develop', 'refs/heads/agent-team/state',
                    'refs/tags', 'refs/agent-team/trial')
        snapshot = self.refs(self.authority, *prefixes)
        previous = self.refs(destination, *prefixes)
        if previous.keys() - snapshot.keys():
            raise Rejected('backup contains unknown refs')
        missing = '0' * len(snapshot['refs/heads/main'])
        # Existing destination refs may only advance along the authoritative history.
        self.git(destination, 'fetch', '--no-tags', '--no-write-fetch-head', str(self.authority), *snapshot.values())
        operations = []
        for ref, new in snapshot.items():
            old = previous.get(ref, missing)
            if old != missing and old != new:
                if not ref.startswith('refs/heads/'):
                    raise Rejected(f'backup immutable ref differs: {ref}')
                self.git(destination, 'merge-base', '--is-ancestor', old, new)
            operations.append(f'update {ref} {new} {old}\n')
        self.git(destination, 'update-ref', '--stdin', data='start\n' + ''.join(operations) + 'prepare\ncommit\n')
        if self.refs(destination, *prefixes) != snapshot:
            raise Rejected('backup verification failed')
        return snapshot
