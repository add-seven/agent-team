"""End-to-end local Git fixtures for the two protected branch paths."""

from __future__ import annotations

import json
import shutil
import subprocess

from helpers import FRAMEWORK_ROOT, RepoTestCase, git, run_cli
from lib.toml_io import format_front_matter, load_toml_file, parse_front_matter
from local_dual_branch_trial import Rejected, Trial
import test_execution_gates


class LocalDualBranchTrialTest(RepoTestCase):
    oid = test_execution_gates.ExecutionGatesTest.oid
    artifact = test_execution_gates.ExecutionGatesTest.artifact

    def setUp(self) -> None:
        super().setUp()
        self.external = self.repo.parent
        self.policy = self.external / 'trusted-team.toml'
        config = (self.repo / '.agent-team/team.toml').read_text()
        self.policy.write_text(config.replace('repository = ""', 'repository = "fixture/project"')
                               .replace('merge_targets = []', 'merge_targets = ["main", "develop"]'))
        self.base = self.oid()
        self.contract = load_toml_file(FRAMEWORK_ROOT / 'workflows/contracts.toml')['artifacts']
        self.authority = self.external / 'authority.git'
        git(self.external, 'clone', '--bare', str(self.repo), str(self.authority))
        git(self.authority, 'branch', 'develop', self.base)
        git(self.repo, 'branch', 'develop', self.base)
        self.records = self.external / 'records'
        self.records.mkdir()
        self.trial = Trial(self.authority, self.policy, self.records)

    def feature(self, target='develop', change='docs/guide/usage.md', qa=True,
                base=None, slug='demo', executable=False):
        base = base or self.trial.oid(f'refs/heads/{target}')
        git(self.repo, 'switch', '--detach', base)
        git(self.repo, 'switch', '-c', f'work-{slug}')
        code, output, error = run_cli(['--repo', str(self.repo), 'new', 'req', slug,
                                       '--tier', 'S', '--title', slug])
        self.assertEqual(code, 0, output + error)
        self.work = next((self.repo / 'docs/work').glob(f'REQ-*-{slug}'))
        self.work_id = self.work.name[:8]
        status_path = self.work / 'status.md'
        status, body = parse_front_matter(status_path.read_text())
        status['merge_scope'] = [change, f'docs/work/{self.work.name}/ledger.md']
        status_path.write_text(format_front_matter(status, body))
        path = self.repo / change
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'Change {slug}\n')
        if executable:
            path.chmod(0o755)
        self.commit_all('Fixture reviewed source')
        reviewed = self.oid()
        binding = {'repository': 'fixture/project', 'target': target,
                   'base': base, 'commit': reviewed}
        self.artifact('review', candidate=binding)
        if qa:
            log = self.work / 'evidence/qa/test.log'
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text('fixture passed\n')
            self.artifact('test-report', candidate=binding, evidence=[
                {'cmd': 'test', 'exit_code': 0, 'log': 'evidence/qa/test.log'}])
        self.commit_all('Fixture validation reports')
        head = self.oid()
        return head, self.merge_result(base, head), reviewed, [self.work_id]

    def merge_result(self, base: str, head: str) -> str:
        git(self.repo, 'switch', '--detach', base)
        git(self.repo, 'merge', '--no-ff', '--no-edit', head)
        result = self.oid()
        git(self.authority, 'fetch', '--no-tags', '--no-write-fetch-head', str(self.repo), result)
        return result

    def record(self, candidate: dict, kind: str, **checks):
        record = {'candidate': candidate, 'issuer': f'fixture-{kind}', **checks}
        (self.records / f"{candidate['result']}.{kind}.json").write_text(json.dumps(record))

    def promotion_candidate(self, develop: str, work_items: list[str]):
        git(self.repo, 'fetch', '--no-tags', str(self.authority), 'refs/heads/main')
        result = self.merge_result(self.trial.oid('refs/heads/main'), develop)
        candidate = self.trial.candidate(self.repo, 'main', develop, result)
        candidate['work_items'] = work_items
        return result, candidate

    def test_trial_develop_then_main_waits_for_independent_batch_records(self):
        feature = self.feature()
        receipt = self.trial.integrate(self.repo, *feature)
        develop = receipt['candidate']['result']
        self.assertEqual(receipt['decision']['mode'], 'trial-docs-policy')
        self.assertEqual(self.trial.oid('refs/heads/main'), self.base)
        result, candidate = self.promotion_candidate(develop, feature[-1])
        with self.assertRaisesRegex(Rejected, 'missing or invalid trusted integration'):
            self.trial.promote(self.repo, develop, result)
        self.record(candidate, 'integration', regression='passed', build='passed')
        with self.assertRaisesRegex(Rejected, 'missing or invalid trusted approval'):
            self.trial.promote(self.repo, develop, result)
        self.record({**candidate, 'base': develop}, 'approval', decision='passed')
        with self.assertRaisesRegex(Rejected, 'another candidate'):
            self.trial.promote(self.repo, develop, result)
        self.assertEqual(self.trial.oid('refs/heads/main'), self.base)
        self.record(candidate, 'approval', decision='passed')
        self.assertEqual(self.trial.promote(self.repo, develop, result)['candidate']['result'], result)
        self.assertEqual(self.trial.oid('refs/heads/main'), result)

    def test_trial_develop_fails_closed_on_missing_qa_and_non_whitelisted_changes(self):
        missing = self.feature(qa=False)
        with self.assertRaisesRegex(Rejected, 'test-report.md'):
            self.trial.integrate(self.repo, *missing)
        self.assertEqual(self.trial.oid('refs/heads/develop'), self.base)
        manual = self.feature(change='src/app.py', slug='manual')
        with self.assertRaisesRegex(Rejected, 'trusted approval'):
            self.trial.integrate(self.repo, *manual)
        self.assertEqual(self.trial.oid('refs/heads/develop'), self.base)
        self.record(self.trial.candidate(self.repo, 'develop', *manual[:2]), 'approval', decision='passed')
        self.trial.integrate(self.repo, *manual)
        self.assertEqual(self.trial.oid('refs/heads/develop'), manual[1])

    def test_trial_docs_policy_rejects_executable_and_near_match_paths(self):
        for slug, path, executable in (('executable', 'docs/guide/executable.md', True),
                                       ('near-match', ' docs/guide/near-match.md', False)):
            feature = self.feature(change=path, slug=slug, executable=executable)
            with self.assertRaisesRegex(Rejected, 'trusted approval'):
                self.trial.integrate(self.repo, *feature)
            self.assertEqual(self.trial.oid('refs/heads/develop'), self.base)

    def test_trial_atomic_compare_and_swap_rejects_race_and_writes_no_receipt(self):
        head, result, *_ = self.feature()
        candidate = self.trial.candidate(self.repo, 'develop', head, result)
        git(self.authority, 'update-ref', 'refs/heads/develop', head, self.base)
        with self.assertRaises(Rejected):
            self.trial.write('refs/heads/develop', candidate, 'integration', [], {})
        self.assertEqual(self.trial.oid('refs/heads/develop'), head)
        self.assertIsNone(self.trial.read_receipt('integration', result))

    def test_trial_direct_branch_write_is_denied_to_sandboxed_developer(self):
        sandbox = shutil.which('sandbox-exec')
        if sandbox is None:
            self.skipTest('macOS sandbox-exec unavailable')
        head, *_ = self.feature()
        profile = f'(version 1) (allow default) (deny file-write* (subpath {json.dumps(str(self.authority.resolve()))}))'
        result = subprocess.run([sandbox, '-p', profile, shutil.which('git'), '-C', str(self.authority),
                                 'update-ref', 'refs/heads/develop', head, self.base],
                                text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stderr, 'Operation not permitted|Permission denied')
        self.assertEqual(self.trial.oid('refs/heads/develop'), self.base)

    def test_trial_rejects_candidate_tree_and_unrecorded_batch_commit(self):
        head, result, reviewed, items = self.feature()
        (self.repo / 'docs/guide/usage.md').write_text('tampered\n')
        with self.assertRaisesRegex(Rejected, 'dirty'):
            self.trial.integrate(self.repo, head, result, reviewed, items)
        self.assertEqual(self.trial.oid('refs/heads/develop'), self.base)
        git(self.repo, 'restore', 'docs/guide/usage.md')
        git(self.authority, 'update-ref', 'refs/heads/develop', result, self.base)
        promoted, _ = self.promotion_candidate(result, items)
        with self.assertRaisesRegex(Rejected, 'without an integration receipt'):
            self.trial.promote(self.repo, result, promoted)
        self.assertEqual(self.trial.oid('refs/heads/main'), self.base)

    def test_trial_hotfix_returns_to_develop_before_promotion(self):
        normal = self.feature()
        self.trial.integrate(self.repo, *normal)
        fix = self.feature(target='main', change='src/hotfix.py', slug='fix')
        self.record(self.trial.candidate(self.repo, 'main', *fix[:2]), 'approval', decision='passed')
        self.trial.integrate(self.repo, *fix, hotfix=True)
        result = self.merge_result(normal[1], fix[1])
        candidate = self.trial.candidate(self.repo, 'develop', fix[1], result)
        self.record(candidate, 'integration', regression='passed', build='passed')
        self.trial.backflow(self.repo, fix[1], result)
        self.assertEqual(self.trial.oid('refs/heads/develop'), result)
        promoted, candidate = self.promotion_candidate(result, normal[-1])
        self.record(candidate, 'integration', regression='passed', build='passed')
        self.record(candidate, 'approval', decision='passed')
        self.trial.promote(self.repo, result, promoted)
        self.assertEqual(git(self.authority, 'show', 'main:src/hotfix.py').stdout, 'Change fix\n')

    def test_trial_backup_unavailable_retry_divergence_and_restore(self):
        backup = self.external / 'backup.git'
        with self.assertRaisesRegex(Rejected, 'backup is unavailable'):
            self.trial.backup(backup)
        feature = self.feature()
        self.trial.integrate(self.repo, *feature)
        git(self.authority, 'tag', 'fixture-baseline', self.base)
        git(self.authority, 'branch', 'agent-team/state', self.base)
        git(self.external, 'init', '--bare', str(backup))
        expected = self.trial.backup(backup)
        self.assertEqual(expected['refs/heads/develop'], feature[1])
        restored = self.external / 'restore.git'
        git(self.external, 'init', '--bare', str(restored))
        specs = [f'{ref}:{ref}' for ref in expected]
        git(restored, 'fetch', '--no-tags', str(backup), *specs)
        self.assertEqual(Trial.refs(restored), expected)
        git(backup, 'update-ref', 'refs/heads/main', feature[1], self.base)
        with self.assertRaises(Rejected):
            self.trial.backup(backup)
        self.assertEqual(Trial.git(backup, 'rev-parse', 'main'), feature[1])
        self.assertEqual(self.trial.oid('refs/heads/main'), self.base)
