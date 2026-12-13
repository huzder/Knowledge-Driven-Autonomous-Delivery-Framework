using Kdaf.Cli;
using Kdaf.Core;
using static Kdaf.Cli.Documents;

namespace Kdaf.Tests;

public sealed class WorkspaceTests : IDisposable
{
    private readonly DirectoryInfo root = Directory.CreateTempSubdirectory("kdaf-test-");
    private readonly Workspace workspace;
    private readonly Rule rule = new(1, "R", 1, "shop", "target", "accepted",
        new Evidence("terms", "1", "1"), "amount", "RUB", 100);

    public WorkspaceTests()
    {
        workspace = new(root.FullName);
        Write("project.json", new Project(1, "shop", "org/shop"));
        Write("policies/coverage/v1.json", new Coverage(1, 1, 12));
        Write("knowledge/domain/R/v1.json", rule);
        AddChange("C1", rule, 80);
    }

    private void Write<T>(string relative, T document)
    {
        var file = Path.Combine(root.FullName, relative);
        Directory.CreateDirectory(Path.GetDirectoryName(file)!);
        File.WriteAllBytes(file, Encode(document));
    }

    private Rule AddChange(string id, Rule baseline, int minimum)
    {
        var target = baseline with
        {
            Minimum = minimum, Version = baseline.Version + 1,
            Evidence = new Evidence($"changes/{id}/request.md", id, "1")
        };
        Write($"changes/{id}/delta.json",
            new DomainDelta(1, id, "replaceMinimum", baseline.Version, target, 1, [50]));
        File.WriteAllText(Path.Combine(root.FullName, target.Evidence.Source), $"Request {id}");
        return target;
    }

    [Fact]
    public void PinIsExternalAndFileCannotBeOverwritten()
    {
        var digest = workspace.Freeze("C1");
        var path = Path.Combine(root.FullName, "changes/C1/acceptance.json");
        Assert.Equal("C1", Workspace.LoadApproved(path, digest).ChangeId);
        Assert.Throws<IOException>(() => workspace.Freeze("C1"));
        File.AppendAllText(path, " ");
        Assert.Throws<InvalidDataException>(() => Workspace.LoadApproved(path, digest));
        Assert.Throws<InvalidDataException>(() => workspace.Check());
    }

    [Fact]
    public void SourceDriftInvalidatesFrozenSpecification()
    {
        workspace.Freeze("C1");
        File.AppendAllText(Path.Combine(root.FullName, "changes/C1/request.md"), " new requirement");
        Assert.Throws<InvalidDataException>(() => workspace.Check());
    }

    [Fact]
    public void NextIterationReusesPublishedVersionAndPreservesFirstSnapshot()
    {
        var pin = workspace.Freeze("C1");
        var delta = Decode<DomainDelta>(File.ReadAllBytes(Path.Combine(root.FullName, "changes/C1/delta.json")));
        // Simulate a separately reviewed publication after the product merge.
        Write("knowledge/domain/R/v2.json", delta.Target);
        AddChange("C2", delta.Target, 70);
        workspace.Freeze("C2");
        Assert.Equal(2, workspace.Check());
        var original = Workspace.LoadApproved(Path.Combine(root.FullName, "changes/C1/acceptance.json"), pin);
        Assert.Equal(1, original.BaseVersion);
    }

    public void Dispose() => root.Delete(recursive: true);
}
