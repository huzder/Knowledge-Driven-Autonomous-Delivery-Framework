using Kdaf.Core;
using static Kdaf.Cli.Documents;
using static Kdaf.Core.Specification;

namespace Kdaf.Cli;

public sealed class Workspace(string root)
{
    private readonly string domain = Path.Combine(root, "knowledge", "domain");
    private readonly string changes = Path.Combine(root, "changes");
    private readonly string policies = Path.Combine(root, "policies", "coverage");

    private static T Read<T>(string path) => Decode<T>(File.ReadAllBytes(path));

    private byte[] Compile(string id)
    {
        var folder = Path.Combine(changes, Identifier(id));
        var project = Read<Project>(Path.Combine(root, "project.json"));
        if (project.Id == "replace-me" || project.Repository == "owner/repository")
            throw new InvalidDataException("Заполните project.json перед первой компиляцией.");
        var request = File.ReadAllBytes(Path.Combine(folder, "request.md"));
        var delta = Read<DomainDelta>(Path.Combine(folder, "delta.json"));
        var rule = delta.Target;
        var baseline = Read<Rule>(Path.Combine(domain, Identifier(rule.Id), $"v{delta.BaseVersion}.json"));
        var coverage = Read<Coverage>(Path.Combine(policies, $"v{delta.CoverageVersion}.json"));

        if (delta.ChangeId != id || string.IsNullOrWhiteSpace(System.Text.Encoding.UTF8.GetString(request)))
            throw new InvalidDataException($"{id}: проверьте changeId и содержание запроса.");
        var input = new SpecificationInput(project, baseline, delta, coverage, Digest(request));
        var scenarios = Generate(input);
        return Encode(new Acceptance(Specification.Version, project.Id, id, rule.Id, baseline.Version, rule.Version,
            rule.Input, rule.Unit, Digest(Encode(input)), scenarios));
    }

    public string Freeze(string id)
    {
        var spec = Compile(id);
        var path = Path.Combine(changes, id, "acceptance.json");
        using var output = new FileStream(path, FileMode.CreateNew, FileAccess.Write);
        output.Write(spec);
        return Digest(spec);
    }

    public int Check()
    {
        Validate(Read<Project>(Path.Combine(root, "project.json")));
        foreach (var file in Directory.EnumerateFiles(policies, "*.json"))
        {
            var policy = Read<Coverage>(file);
            Validate(policy);
            if (Path.GetFileName(file) != $"v{policy.Version}.json")
                throw new InvalidDataException($"Путь не соответствует версии политики {file}.");
        }
        foreach (var file in Directory.EnumerateFiles(domain, "*.json", SearchOption.AllDirectories))
        {
            var rule = Read<Rule>(file);
            Validate(rule);
            if (Path.GetRelativePath(domain, file) != Path.Combine(rule.Id, $"v{rule.Version}.json"))
                throw new InvalidDataException($"Путь не соответствует правилу {file}.");
        }

        int count = 0;
        foreach (var folder in Directory.EnumerateDirectories(changes).Order(StringComparer.Ordinal))
        {
            var id = Path.GetFileName(folder);
            var compiled = Compile(id);
            if (!File.ReadAllBytes(Path.Combine(folder, "acceptance.json")).SequenceEqual(compiled))
                throw new InvalidDataException($"{id}: спецификация расходится с исходными данными.");
            count++;
        }
        return count;
    }

    public static Acceptance LoadApproved(string path, string digest)
    {
        var bytes = File.ReadAllBytes(path);
        if (!StringComparer.OrdinalIgnoreCase.Equals(Digest(bytes), digest))
            throw new InvalidDataException("SHA-256 спецификации не совпадает с утверждённым.");
        var acceptance = Decode<Acceptance>(bytes);
        if (acceptance.Compiler != Specification.Version || acceptance.Scenarios.Length == 0 ||
            acceptance.Scenarios.Any(s => s is null))
            throw new InvalidDataException("Неизвестная или пустая спецификация.");
        return acceptance;
    }
}
