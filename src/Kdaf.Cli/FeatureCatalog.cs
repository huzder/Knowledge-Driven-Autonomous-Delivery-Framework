using System.Text.RegularExpressions;

namespace Kdaf.Cli;

public static class FeatureCatalog
{
    public sealed record Case(string Id, string Title, string Given, string When, string Then, int Line);
    public sealed record Feature(string Path, string Blob, Case[] Cases);
    public sealed record Catalog(int SchemaVersion, string Revision, Feature[] Features);

    public static Catalog Import(string checkout, string revision, string directory)
    {
        var snapshot = Inventory.Scan(checkout, directory, revision);
        var seen = new HashSet<string>(StringComparer.Ordinal);
        var features = new List<Feature>();
        foreach (var file in snapshot.Files.Where(f => f.Kind == "document" && Path.GetFileName(f.Path) == "README.md"))
        {
            var markdown = Inventory.Git(checkout, "cat-file", "blob", file.ObjectId);
            var cases = ReadTable(markdown, file.Path);
            foreach (var item in cases)
                if (!seen.Add(item.Id)) throw new InvalidDataException($"Повтор сценария {item.Id} в {file.Path}");
            features.Add(new Feature(file.Path, file.ObjectId, cases));
        }
        if (seen.Count == 0) throw new InvalidDataException("В области отсутствуют таблицы приёмки.");
        return new Catalog(1, snapshot.Revision, features.ToArray());
    }

    public static Case[] ReadTable(string markdown, string path)
    {
        var cases = new List<Case>();
        bool rows = false, found = false;
        string? fence = null;
        int number = 0;
        foreach (var raw in markdown.Split('\n'))
        {
            number++;
            var line = raw.Trim();
            if (fence != null)
            {
                if (line.StartsWith(fence) && line.Trim(fence[0]).Length == 0) fence = null;
                continue;
            }
            var opening = Regex.Match(line, @"^(`{3,}|~{3,})");
            if (opening.Success) { fence = opening.Value; rows = false; continue; }
            if (!line.StartsWith('|')) { rows = false; continue; }
            var content = line[1..];
            if (content.EndsWith('|') && !content.EndsWith(@"\|")) content = content[..^1];
            var cells = Regex.Split(content, @"(?<!\\)\|").Select(v => v.Trim().Replace(@"\|", "|")).ToArray();
            if (cells.SequenceEqual(new[] { "ID", "Сценарий", "Предусловия", "Действие", "Ожидаемый результат" }))
            {
                found = rows = true;
                continue;
            }
            if (!rows) continue;
            if (cells.Length == 5 && cells.All(x => Regex.IsMatch(x, "^:?-{3,}:?$"))) continue;
            if (cells.Length != 5 || cells.Any(string.IsNullOrEmpty) || !Regex.IsMatch(cells[0], @"^[A-Z][A-Z0-9]*-[0-9]+[a-z]*$"))
                throw new InvalidDataException($"{path}:{number} — неполная строка сценария.");
            cases.Add(new Case(cells[0], cells[1], cells[2], cells[3], cells[4], number));
        }
        if (!found || cases.Count == 0) throw new InvalidDataException($"{path} — отсутствуют сценарии в поддерживаемом формате.");
        return cases.ToArray();
    }
}
