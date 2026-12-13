using System.Diagnostics;
using System.Text;

namespace Kdaf.Cli;

public static class Inventory
{
    public sealed record Entry(string Path, string ObjectId, string Kind);
    public sealed record Snapshot(string Revision, Entry[] Files);

    // Read committed object names, never check out, build or execute the product.
    public static Snapshot Scan(string checkout, string scope = ".", string? revision = null)
    {
        if (Path.IsPathRooted(scope) || scope.Split('/', '\\').Contains("..") || scope.Length == 0)
            throw new InvalidDataException("Укажите относительный путь внутри проекта.");
        if (revision != null && !System.Text.RegularExpressions.Regex.IsMatch(revision, @"\A(?:[a-f0-9]{40}|[a-f0-9]{64})\z"))
            throw new InvalidDataException("Нужен полный SHA коммита.");
        if (Git(checkout, "rev-parse", "--show-prefix").TrimEnd().Length != 0)
            throw new InvalidDataException("Укажите корень Git-репозитория приложения.");
        var sha = Git(checkout, "rev-parse", "--verify", (revision ?? "HEAD") + "^{commit}").Trim();
        var files = Git(checkout, "ls-tree", "-r", "-z", "--full-tree", sha, "--", scope)
            .Split('\0', StringSplitOptions.RemoveEmptyEntries)
            .Select(record =>
            {
                int tab = record.IndexOf('\t');
                string[] header = record[..tab].Split(' ');
                string path = record[(tab + 1)..];
                string kind = header[0] switch
                {
                    "120000" => "link",
                    "160000" => "submodule",
                    _ => Path.GetExtension(path).ToLowerInvariant() switch
                    {
                        ".md" or ".rst" or ".txt" => "document",
                        ".sql" => "sql",
                        ".csproj" or ".sln" or ".slnx" => "dotnet",
                        ".cs" or ".ts" or ".java" or ".py" or ".js" => "source",
                        _ => "other"
                    }
                };
                return new Entry(path, header[2], kind);
            }).ToArray();
        if (files.Length == 0) throw new InvalidDataException("В выбранной области снимка нет файлов.");
        return new Snapshot(sha, files);
    }

    internal static string Git(string checkout, params string[] args)
    {
        var info = new ProcessStartInfo("git")
        {
            WorkingDirectory = Path.GetFullPath(checkout),
            RedirectStandardOutput = true,
            StandardOutputEncoding = new UTF8Encoding(false, true),
            UseShellExecute = false,
            ArgumentList = { "--literal-pathspecs", "--no-replace-objects", "--no-lazy-fetch" }
        };
        foreach (string arg in args) info.ArgumentList.Add(arg);
        using var process = Process.Start(info)!;
        var output = process.StandardOutput.ReadToEnd();
        process.WaitForExit();
        if (process.ExitCode != 0) throw new InvalidDataException("Не удалось прочитать снимок Git.");
        return output;
    }
}
