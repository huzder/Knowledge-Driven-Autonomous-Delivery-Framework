"""Build a pinned FitnessClub acceptance suite and run it against disposable services."""
import argparse
from contextlib import ExitStack
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
BASE = "b8fdb5d5091e6dbafe2ed91f86476b594fb3f1c7"
INITIAL = "82363206b17354a247585a42aea3c33c95174319"
SUITE = "2fd9cda206963f75348f20e7e327ef8dc03ef8ac"
CASE = re.compile(r"(?<![A-Za-z0-9])([A-Z]+)[_-]([0-9]+[a-z]*)(?=[^a-zA-Z0-9]|$)")


def git(repo, *args):
    return subprocess.check_output(["git", "--no-replace-objects", "--no-lazy-fetch", "-C", repo, *args])


def suite_file(path):
    return git(HERE.parents[1], "cat-file", "blob", f"{SUITE}:examples/fitnessclub/{path}")


def validate_revision(repo, revision):
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("--application-sha requires a full commit SHA")
    if git(repo, "cat-file", "-t", revision).strip() != b"commit":
        raise ValueError("Expected an application commit")
    if git(repo, "merge-base", INITIAL, revision).decode().strip() != INITIAL:
        raise ValueError(f"Application must descend from {INITIAL}")


def restore_tree(repo, revision, root, *paths):
    listing = git(repo, "ls-tree", "-rz", revision, "--", *paths)
    for record in listing.split(b"\0"):
        if not record:
            continue
        meta, path = record.decode().split("\t", 1)
        mode, kind, blob = meta.split()
        if mode not in ("100644", "100755") or kind != "blob" or not (root / path).resolve().is_relative_to(root):
            raise ValueError(f"Unsupported entry {path}")
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(git(repo, "cat-file", "blob", blob))


def generate_refunds(repo, profile):
    source = git(repo, "show", profile["revision"] + ":" + profile["source"])
    if hashlib.sha256(source).hexdigest() != profile["sha256"]:
        raise ValueError("Refund source changed")
    threshold = profile["fullRefundSeconds"]
    if type(threshold) is not int or threshold < 2:
        raise ValueError("Invalid refund boundary")
    rows = []
    for seats in profile["seats"]:
        if type(seats) is not int or not 1 <= seats <= 8:
            raise ValueError("Invalid fixture size")
        for seconds in (threshold - 1, threshold, threshold + 1):
            refund = seats if seconds >= threshold else 0
            rows.append(f"    [DataRow({seconds}, {seats}, {refund})]")
    return '''namespace WebApi.Tests.AcceptanceTests;
[TestClass]
[TestCategory("Acceptance")]
internal sealed class GeneratedRefundTests : AcceptanceTest
{
    [TestMethod]
''' + "\n".join(rows) + '''
    public async Task RefundBoundaryReplaysAfterStart(int seconds, int seats, int expected)
    {
        var user = await User(0);
        var training = await Class(seats, Now.AddSeconds(seconds));
        var booking = await Enrollment(user, training, seats);
        await EnrollmentCancelAcceptanceTests.ReadCancellation(Cancel(user, booking.Id), booking.Id, expected);
        var firstState = await State(training, user);
        Now = training.StartsAt.AddSeconds(1);
        await EnrollmentCancelAcceptanceTests.ReadCancellation(Cancel(user, booking.Id), booking.Id, expected);
        Assert.AreEqual(firstState, await State(training, user));
        Assert.AreEqual(expected, await Visits(user));
        Assert.AreEqual(seats, await FreeSeats(training));
    }
}
'''


def assemble(repo, revision, root):
    restore_tree(repo, revision, root, "Common", "DataAccessLayer", "WebApi")
    restore_tree(repo, BASE, root, "FitnessClub.sln", "WebApi.Tests/AcceptanceTests", "WebApi.Tests/Usings.cs",
                 "WebApi.Tests/WebApi.Tests.csproj", "WebApi.Tests/Infrastructure/TestDatabase.cs",
                 "WebApi.Tests/Infrastructure/ApiApplicationFactory.cs")
    tests = root / "WebApi.Tests/AcceptanceTests"
    (tests / "QueueAndRefundTests.cs").write_bytes(suite_file("acceptance/QueueAndRefundTests.cs"))
    profile = json.loads(suite_file("acceptance/refund-profile.json"))
    (tests / "GeneratedRefundTests.cs").write_text(generate_refunds(repo, profile))


def test_digests(root):
    inputs = root / "WebApi.Tests"
    return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(inputs.rglob("*"))
            if path.is_file() and not {"bin", "obj"}.intersection(path.relative_to(inputs).parts)}


def container(stack, image, port, options=()):
    ident = subprocess.check_output(["docker", "run", "-d", "--rm", "-p", f"127.0.0.1::{port}",
                                     *options, image], text=True).strip()
    stack.callback(subprocess.run, ["docker", "stop", "-t", "1", ident], stdout=subprocess.DEVNULL, check=True)
    address = subprocess.check_output(["docker", "port", ident, f"{port}/tcp"], text=True).strip()
    return ident, address.split(":")[-1]


def observations(trx):
    ns = {"t": "http://microsoft.com/schemas/VisualStudio/TeamTest/2010"}
    root = ET.parse(trx).getroot()
    return [(r.attrib["testName"], r.attrib["outcome"])
            for r in root.findall("./t:Results/t:UnitTestResult", ns)]


def report(trx, catalog, revision):
    expected = {c["id"] for f in catalog["features"] for c in f["cases"]}
    required = set(json.loads(suite_file("expected-tests.json")))
    observed = Counter()
    cases = {key: [] for key in sorted(expected)}
    extra = []
    counts = Counter()
    for name, status in sorted(observations(trx)):
        observed[name] += 1
        counts[status] += 1
        hits = {f"{a}-{b}" for a, b in CASE.findall(name)}
        if hits - expected or len(hits) > 1:
            raise ValueError(f"Unexpected scenario identifier in {name}")
        item = {"name": name, "outcome": status}
        if hits:
            cases[hits.pop()].append(item)
        else:
            extra.append(item)
    missing = [key for key, runs in cases.items() if not runs]
    return {"applicationRevision": revision, "specificationRevision": catalog["revision"],
            "acceptanceRevision": SUITE,
            "missingTests": sorted(required - observed.keys()),
            "unexpectedTests": sorted(observed.keys() - required),
            "repeatedTests": sorted(name for name, count in observed.items() if count > 1),
            "outcomes": dict(counts), "missing": missing, "cases": cases, "additional": extra}


def run(args):
    validate_revision(args.repo, args.application_sha)
    out = Path(args.output).resolve()
    out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="kdaf-fitness-") as directory, ExitStack() as stack:
        root = Path(directory).resolve()
        cli = HERE.parents[1] / "src/Kdaf.Cli/bin/Debug/net10.0/kdaf.dll"
        catalog = json.loads(subprocess.check_output(
            ["dotnet", cli, "bootstrap", args.repo, BASE]))
        if catalog != json.loads(suite_file("cases.json")):
            raise ValueError("Stored scenario catalog differs from the pinned Git source")
        assemble(args.repo, args.application_sha, root)
        digests = test_digests(root)
        (out / "tests.json").write_text(json.dumps(digests, indent=2) + "\n")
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
        env = dict(os.environ, TEST_POSTGRES=f"Host=127.0.0.1;Port={port};Username=postgres;Password={secret};Database=postgres",
                   TEST_REDIS=f"127.0.0.1:{rport}", DOTNET_ROLL_FORWARD="Major")
        def execute(name, selection):
            return subprocess.run(["dotnet", "test", "WebApi.Tests", "--disable-build-servers", "-m:1",
                                   "-p:NuGetAudit=false", "--filter", selection, "--results-directory",
                                   str(out), "--logger", f"trx;LogFileName={name}.trx"], cwd=root, env=env)

        result = execute("acceptance", "TestCategory=Acceptance")
        if digests != test_digests(root):
            raise RuntimeError("Test inputs changed during execution")
        if not (out / "acceptance.trx").is_file():
            raise RuntimeError("No acceptance results. Check the build and test output.")
        matrix = report(out / "acceptance.trx", catalog, args.application_sha)
        assemblies = root / "WebApi.Tests/bin/Debug/net9.0"
        matrix["assemblySHA256"] = {
            name: hashlib.sha256((assemblies / f"{name}.dll").read_bytes()).hexdigest()
            for name in ["WebApi", "DataAccessLayer", "Common", "WebApi.Tests"]
        }
        (out / "coverage.json").write_text(json.dumps(matrix, ensure_ascii=False, indent=2) + "\n")
        print(matrix["outcomes"], "missing:", matrix["missing"])
        if (result.returncode or set(matrix["outcomes"]) != {"Passed"} or
                any(matrix[k] for k in ("missing", "missingTests", "unexpectedTests", "repeatedTests"))):
            return 1
        if args.check_mutant:
            sql = root / "DataAccessLayer/Repositories/BookingRepository.Changes.cs"
            original = sql.read_text()
            boundary = "training.starts_at - request.requested_at >= INTERVAL '2 hours'"
            if original.count(boundary) != 1:
                raise ValueError("Mutation site changed")
            sql.write_text(original.replace(boundary, boundary.replace(">=", ">")))
            mutant = execute("mutant", "FullyQualifiedName~GeneratedRefundTests")
            expected = {r["name"]: ("Failed" if "(7200," in r["name"] else "Passed")
                        for r in matrix["additional"] if r["name"].startswith("RefundBoundaryReplaysAfterStart ")}
            actual = observations(out / "mutant.trx")
            detected = (mutant.returncode == 1 and len(expected) == len(actual) == 6
                        and dict(actual) == expected)
            (out / "mutation.json").write_text(json.dumps({"detected": detected, "observations": sorted(actual)},
                                                          indent=2) + "\n")
            return int(not detected)
        return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", help="Local truecode-test Git repository")
    parser.add_argument("output", help="New results directory")
    parser.add_argument("--application-sha", type=str.lower, default=BASE,
                        help="Full application commit SHA. Defaults to the published baseline.")
    parser.add_argument("--check-mutant", action="store_true", help="Verify the refund boundary detects a SQL mutation")
    arguments = parser.parse_args()
    if arguments.check_mutant and arguments.application_sha != BASE:
        parser.error("--check-mutant requires the published baseline")
    try:
        raise SystemExit(run(arguments))
    except (ValueError, subprocess.CalledProcessError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
