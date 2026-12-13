using System.Diagnostics;
using System.Text.Json;
using Kdaf.Cli;

namespace Kdaf.Tests;

public sealed class BootstrapCliTests : IDisposable
{
    private readonly DirectoryInfo root = Directory.CreateTempSubdirectory("kdaf-bootstrap-");
    private string Repository => Path.Combine(root.FullName, "repo");

    private async Task<string> Run(string command, params string[] args)
    {
        var info = new ProcessStartInfo(command)
        {
            WorkingDirectory = root.FullName, UseShellExecute = false,
            RedirectStandardOutput = true, RedirectStandardError = true
        };
        foreach (var arg in args) info.ArgumentList.Add(arg);
        using var process = Process.Start(info)!;
        var output = process.StandardOutput.ReadToEndAsync();
        var error = process.StandardError.ReadToEndAsync();
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(60));
        try { await process.WaitForExitAsync(timeout.Token); }
        catch { process.Kill(entireProcessTree: true); throw; }
        Assert.True(process.ExitCode == 0, await error);
        return (await output).Trim();
    }

    private Task<string> Git(params string[] args) => Run("git", ["-C", Repository, .. args]);
    private Task<string> Cli(params string[] args) => Run("dotnet", [typeof(Experiment).Assembly.Location, .. args]);

    private async Task<string> CreateRepository()
    {
        Directory.CreateDirectory(Repository);
        await Git("init");
        await Git("config", "user.name", "KDAF test");
        await Git("config", "user.email", "test@example.invalid");
        var directory = Path.Combine(Repository, "specifications/features/FIRST");
        Directory.CreateDirectory(directory);
        await File.WriteAllTextAsync(Path.Combine(directory, "README.md"), """
            # Feature
            | ID | Сценарий | Предусловия | Действие | Ожидаемый результат |
            | --- | --- | --- | --- | --- |
            | FIRST-01 | Первый | Исходное состояние | Запрос | Результат |
            """);
        await Git("add", ".");
        await Git("-c", "commit.gpgsign=false", "commit", "-m", "initial");
        return await Git("rev-parse", "HEAD");
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task ImportsPinnedCatalogWithDefaultOrExplicitDirectory(bool explicitDirectory)
    {
        var revision = await CreateRepository();
        await File.WriteAllTextAsync(Path.Combine(Repository, "specifications/features/FIRST/README.md"), "changed");
        string[] args = ["bootstrap", Repository, revision];
        if (explicitDirectory) args = [.. args, "specifications/features"];
        using var catalog = JsonDocument.Parse(await Cli(args));
        Assert.Equal(revision, catalog.RootElement.GetProperty("revision").GetString());
        var feature = Assert.Single(catalog.RootElement.GetProperty("features").EnumerateArray());
        var scenario = Assert.Single(feature.GetProperty("cases").EnumerateArray());
        Assert.Equal("FIRST-01", scenario.GetProperty("id").GetString());
        Assert.False(Directory.Exists(Path.Combine(root.FullName, ".kdaf")));
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task BootstrapsExperimentWithDefaultOrExplicitManifest(bool explicitManifest)
    {
        var revision = await CreateRepository();
        var manifest = new
        {
            repository = Repository, initialRevision = revision,
            sources = new[] { "specifications/features/FIRST/README.md" },
            steps = new[] { new { id = "ONE", prompt = "Implement", checks = new[] { new[] { "unused" } } } }
        };
        await File.WriteAllTextAsync(Path.Combine(root.FullName, "kdaf.experiment.json"), JsonSerializer.Serialize(manifest));
        // A SHA-shaped output name must still select the manifest form.
        var output = explicitManifest ? revision : ".kdaf/run";
        if (explicitManifest) await Cli("bootstrap", "kdaf.experiment.json", output);
        else await Cli("bootstrap");
        var folder = Path.Combine(root.FullName, output);
        using var state = JsonDocument.Parse(await File.ReadAllTextAsync(Path.Combine(folder, "state.json")));
        Assert.Equal("ready", state.RootElement.GetProperty("status").GetString());
        Assert.Empty(state.RootElement.GetProperty("completed").EnumerateArray());
        Assert.Equal(await Git("rev-parse", revision + "^{tree}"),
            await Run("git", "-C", Path.Combine(folder, "application"), "rev-parse", "HEAD^{tree}"));
        Assert.True(File.Exists(Path.Combine(folder, "knowledge.json")));
    }

    public void Dispose() => root.Delete(recursive: true);
}
