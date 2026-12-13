using System.Text.Json;
using Kdaf.Cli;
using Kdaf.Core;
using static Kdaf.Cli.Documents;

const string usage = """
    kdaf inventory <checkout> [scope]
    kdaf experiment run <manifest.json> [output]
    kdaf bootstrap [<manifest.json> <output>]
    kdaf implement [<manifest.json> <output>] <step-id-or-title-or-prompt-file>
    kdaf bootstrap <checkout> <commit-sha> [features-directory]
    kdaf freeze <workspace> <changeId>
    kdaf check <workspace>
    kdaf inputs <acceptance.json> <sha256>
    kdaf verify <acceptance.json> <sha256> <observations.json>
    kdaf schemas <outputDir>
    """;

try
{
    switch (args)
    {
        case ["bootstrap"]:
            return Experiment.Run("kdaf.experiment.json", ".kdaf/run", "--bootstrap");
        case ["implement", var requestedStep]:
            return Experiment.Run("kdaf.experiment.json", ".kdaf/run", "--step", requestedStep);
        case ["experiment", "run", var experimentManifest]:
            return Experiment.Run(experimentManifest, ".kdaf/run");
        case ["experiment", "run", var manifest, var output]:
            return Experiment.Run(manifest, output);
        case ["bootstrap", var checkout, var revision, .. var rest]
            when rest.Length <= 1 && (rest.Length == 1 || Directory.Exists(checkout)):
            Console.OpenStandardOutput().Write(EncodeCatalog(FeatureCatalog.Import(checkout, revision, rest.FirstOrDefault() ?? "specifications/features")));
            break;
        case ["bootstrap", var manifest, var output]:
            return Experiment.Run(manifest, output, "--bootstrap");
        case ["implement", var manifest, var output, var step]:
            return Experiment.Run(manifest, output, "--step", step);
        case ["--help"] or ["-h"]:
            Console.WriteLine(usage);
            break;
        case ["inventory", var checkout, .. var rest] when rest.Length <= 1:
            Console.OpenStandardOutput().Write(Encode(Inventory.Scan(checkout, rest.FirstOrDefault() ?? ".")));
            break;
        case ["freeze", var root, var id]:
            Console.WriteLine(new Workspace(root).Freeze(id));
            break;
        case ["check", var root]:
            Console.WriteLine($"OK — спецификаций проверено: {new Workspace(root).Check()}.");
            break;
        case ["inputs", var file, var digest]:
            var inputs = Workspace.LoadApproved(file, digest).Scenarios.Select(s => s.Value);
            Console.OpenStandardOutput().Write(Encode(inputs));
            break;
        case ["verify", var file, var digest, var observations]:
            var spec = Workspace.LoadApproved(file, digest);
            var actual = Decode<Observation[]>(File.ReadAllBytes(observations));
            var failed = Specification.Mismatches(spec, actual);
            if (failed.Length > 0)
            {
                Console.Error.WriteLine($"FAIL {spec.ChangeId} — расхождения на входах {string.Join(", ", failed)}.");
                return 1;
            }
            Console.WriteLine($"PASS {spec.ChangeId} — {spec.Scenarios.Length} из {spec.Scenarios.Length}.");
            break;
        case ["schemas", var directory]:
            ExportSchemas(directory);
            break;
        default:
            Console.Error.WriteLine(usage);
            return 2;
    }
    return 0;
}
catch (Exception error) when (error is JsonException or IOException or InvalidDataException
    or UnauthorizedAccessException or ArgumentException or System.ComponentModel.Win32Exception)
{
    Console.Error.WriteLine(error.Message);
    return 2;
}
