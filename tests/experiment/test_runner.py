import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

module = Path(__file__).resolve().parents[2] / 'scripts/experiment/runner.py'
spec = importlib.util.spec_from_file_location('runner', module)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        subprocess.run(['git', 'init', str(self.repo)], check=True, capture_output=True)
        runner.git(self.repo, 'config', 'user.name', 'Test')
        runner.git(self.repo, 'config', 'user.email', 'test@example.invalid')
        (self.repo / 'requirements.md').write_text('# Project\n\n## Rules\nWrite tests\n\n## Feature\nReturn 42\n')
        runner.git(self.repo, 'add', '.')
        runner.git(self.repo, 'commit', '-m', 'initial')
        self.config = {'repository': str(self.repo), 'initialRevision': runner.git(self.repo, 'rev-parse', 'HEAD').decode().strip(),
                       'sources': ['requirements.md'], 'sharedSections': ['## Rules'], 'allowedPaths': ['src'],
                       'model': {'provider': 'openai', 'name': 'configured-model'}, 'timeoutSeconds': 10,
                       'maxContextCharacters': 10000, 'maxAttemptsPerStep': 2,
                       'steps': [{'id': 'ONE', 'title': 'Feature', 'prompt': 'Implement feature', 'sections': ['## Feature'],
                                  'checks': [['verifier', '{application}', '{evidence}']]}]}
        self.manifest = self.root / 'manifest.json'
        runner.write(self.manifest, self.config)
        self.output = self.root / 'output'

    def test_snapshot_excludes_later_commits_and_context_preserves_sources(self):
        (self.repo / 'answer.txt').write_text('future solution')
        runner.git(self.repo, 'add', '.')
        runner.git(self.repo, 'commit', '-m', 'solution')
        runner.run(self.manifest, self.output, bootstrap=True)
        self.assertFalse((self.output / 'application/answer.txt').exists())
        self.assertEqual(b'1', runner.git(self.output / 'application', 'rev-list', '--count', 'HEAD').strip())
        context = runner.context(self.config, self.config['steps'][0], runner.read(self.output / 'knowledge.json'))
        self.assertEqual([3, 6], [r['line'] for r in context['requirements']])
        self.assertEqual(['source', 'source'], [r['status'] for r in context['requirements']])

    def fake_execute(self, argv, cwd, log, timeout, prompt=None):
        Path(log).write_text('')
        if argv[0] == 'codex':
            (cwd / 'src').mkdir(exist_ok=True)
            (cwd / 'src/answer.txt').write_text('42')
            Path(log).write_text(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 12, 'output_tokens': 3}}))
        return 0

    def test_completed_step_does_not_repeat_and_preserves_measurements(self):
        with patch.object(runner, 'execute', side_effect=self.fake_execute) as execute:
            runner.run(self.manifest, self.output)
            runner.run(self.manifest, self.output)
        self.assertEqual(2, execute.call_count)
        state = runner.read(self.output / 'state.json')
        self.assertEqual(['ONE'], state['completed'])
        self.assertEqual(12, state['attempts'][0]['usage']['input_tokens'])
        self.assertEqual('complete', state['status'])
        knowledge = runner.read(self.output / 'knowledge.json')
        self.assertEqual('verified-experiment', knowledge['observations'][0]['status'])

    def test_failed_check_retries_with_diagnostics_and_commits_once(self):
        count = 0
        def execute(argv, cwd, log, timeout, prompt=None):
            nonlocal count
            self.fake_execute(argv, cwd, log, timeout, prompt)
            if argv[0] == 'verifier':
                count += 1
                Path(log).write_text('EXPECTED 42 GOT 0')
                return int(count == 1)
            if count == 1:
                self.assertIn('EXPECTED 42 GOT 0', prompt)
            return 0
        with patch.object(runner, 'execute', side_effect=execute):
            runner.run(self.manifest, self.output)
        state = runner.read(self.output / 'state.json')
        self.assertEqual(['failed', 'passed'], [a['status'] for a in state['attempts']])
        self.assertEqual(b'2', runner.git(self.output / 'application', 'rev-list', '--count', 'HEAD').strip())

    def test_empty_generator_result_retries_with_diagnostic(self):
        attempts = 0

        def execute(argv, cwd, log, timeout, prompt=None):
            nonlocal attempts
            if argv[0] == 'codex':
                attempts += 1
                if attempts == 1:
                    Path(log).write_text('')
                    return 0
                self.assertIn('Generator produced no changes', prompt)
            return self.fake_execute(argv, cwd, log, timeout, prompt)

        with patch.object(runner, 'execute', side_effect=execute):
            runner.run(self.manifest, self.output)
        state = runner.read(self.output / 'state.json')
        self.assertEqual(['failed', 'passed'], [a['status'] for a in state['attempts']])
        self.assertEqual(['ONE'], state['completed'])

    def test_requirement_edits_stop_before_verification(self):
        def execute(argv, cwd, log, timeout, prompt=None):
            self.fake_execute(argv, cwd, log, timeout, prompt)
            (cwd / 'requirements.md').write_text('tampered')
            return 0
        with patch.object(runner, 'execute', side_effect=execute) as calls:
            with self.assertRaisesRegex(ValueError, 'outside allowed'):
                runner.run(self.manifest, self.output)
        self.assertEqual(1, calls.call_count)
        self.assertEqual([], runner.read(self.output / 'state.json')['completed'])

    def test_request_file_is_pinned_and_resolves_by_filename(self):
        step = self.config['steps'][0]
        del step['prompt']
        step['promptFile'] = 'request.md'
        request = self.root / 'request.md'
        request.write_text('Implement the requested behavior')
        runner.write(self.manifest, self.config)
        runner.run(self.manifest, self.output, bootstrap=True)
        request.write_text('Changed request')
        with self.assertRaisesRegex(ValueError, 'Manifest changed'):
            runner.run(self.manifest, self.output, only='request.md')

    def test_session_response_must_match_request(self):
        self.config['model'] = {'provider': 'session', 'name': 'test-host'}
        runner.write(self.manifest, self.config)
        with patch.object(runner.time, 'sleep', side_effect=lambda _: (
                self.output / 'attempt-001/ready').write_text('different request')):
            with self.assertRaisesRegex(ValueError, 'another request'):
                runner.run(self.manifest, self.output)
        self.assertEqual([], runner.read(self.output / 'state.json')['completed'])

    def test_quota_failure_does_not_repeat_provider_call(self):
        def exhausted(argv, cwd, log, timeout, prompt):
            log.write_text('hit your usage limit')
            return 1
        with patch.object(runner, 'execute', side_effect=exhausted) as calls:
            with self.assertRaisesRegex(ValueError, 'quota unavailable'):
                runner.run(self.manifest, self.output)
        self.assertEqual(1, calls.call_count)

    def test_check_cannot_change_the_proposed_tree(self):
        def mutate(argv, cwd, log, timeout, prompt=None):
            self.fake_execute(argv, cwd, log, timeout, prompt)
            if argv[0] == 'verifier':
                (cwd / 'src/answer.txt').write_text('unverified replacement')
            return 0
        with patch.object(runner, 'execute', side_effect=mutate):
            with self.assertRaisesRegex(ValueError, 'during verification'):
                runner.run(self.manifest, self.output)
        self.assertEqual([], runner.read(self.output / 'state.json')['completed'])

    def test_manifest_drift_and_context_overflow_prevent_generation(self):
        runner.run(self.manifest, self.output, bootstrap=True)
        self.config['maxContextCharacters'] = 1
        runner.write(self.manifest, self.config)
        with self.assertRaisesRegex(ValueError, 'Manifest changed'):
            runner.run(self.manifest, self.output)
        with patch.object(runner, 'execute') as calls:
            with self.assertRaisesRegex(ValueError, 'budget'):
                runner.run(self.manifest, self.root / 'overflow')
        calls.assert_not_called()


if __name__ == '__main__':
    unittest.main()
