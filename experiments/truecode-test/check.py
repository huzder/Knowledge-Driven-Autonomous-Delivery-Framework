"""Check a generated step with fresh services and a separately sourced final suite."""
from contextlib import ExitStack, contextmanager
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

suite = Path(__file__).resolve().parents[2] / "examples/fitnessclub"
sys.path.insert(0, str(suite))
from run import assemble, BASE, container, report, suite_file, test_digests


@contextmanager
def disposable_environment():
    with ExitStack() as stack:
        secret = secrets.token_hex(24)
        pg, port = container(stack, "postgres:16-alpine", 5432, ["-e", f"POSTGRES_PASSWORD={secret}"])
        redis, rport = container(stack, "redis:7-alpine", 6379)
        for ident, probe in [(pg, ["pg_isready", "-h", "127.0.0.1", "-U", "postgres"]),
                             (redis, ["redis-cli", "ping"])]:
            for _ in range(90):
                if subprocess.run(["docker", "exec", ident, *probe], capture_output=True).returncode == 0:
                    break
                time.sleep(1)
            else:
                raise RuntimeError("Fixture startup timed out")
        yield dict(os.environ, TEST_POSTGRES=f"Host=127.0.0.1;Port={port};Username=postgres;Password={secret};Database=postgres",
                   TEST_REDIS=f"127.0.0.1:{rport}", DOTNET_ROLL_FORWARD="Major")


def test(root, name, selection=()):
    return subprocess.run(["dotnet", "test", "WebApi.Tests", "-m:1", "-p:NuGetAudit=false", *selection,
                           "--logger", f"trx;LogFileName={name}.trx", "--results-directory", str(evidence)],
                          cwd=root, env=env).returncode


repo, app, evidence = map(Path, sys.argv[1:])
with disposable_environment() as env:
    env.update(Jwt__Issuer='test', Jwt__Audience='test-client', Jwt__Key=secrets.token_hex(40),
               Jwt__LifetimeMinutes='60')
    if test(app, "own"):
        raise SystemExit(1)
    rows = ET.parse(evidence / "own.trx").findall(".//{*}UnitTestResult")
    if not rows or any(r.attrib['outcome'] != 'Passed' for r in rows):
        raise RuntimeError("Expected a nonempty passing suite")
    if 'MediatR' not in (app / 'WebApi/WebApi.csproj').read_text():
        raise RuntimeError("Missing MediatR dependency")
    context = json.loads((evidence / 'context.json').read_text())
    if len(context['implementationHistory']) < 8:
        raise SystemExit(0)
    with tempfile.TemporaryDirectory(prefix='kdaf-blind-') as directory:
        root = Path(directory).resolve()
        assemble(repo, BASE, root)
        for name in ['Common', 'DataAccessLayer', 'WebApi']:
            shutil.rmtree(root / name)
            shutil.copytree(app / name, root / name, ignore=shutil.ignore_patterns('bin', 'obj', '.git'))
        digests = test_digests(root)
        code = test(root, "acceptance", ["--filter", "TestCategory=Acceptance"])
        if digests != test_digests(root):
            raise RuntimeError("Test inputs changed during execution")
        matrix = report(evidence / "acceptance.trx", json.loads(suite_file("cases.json")), "working-tree")
        (evidence / 'coverage.json').write_text(json.dumps(matrix, indent=2))
        if any(matrix[k] for k in ('missing', 'missingTests', 'repeatedTests', 'unexpectedTests')):
            raise SystemExit(1)
        raise SystemExit(code or int(matrix['outcomes'] != {'Passed': 226}))
