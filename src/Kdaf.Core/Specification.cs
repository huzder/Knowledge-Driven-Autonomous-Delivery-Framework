using System.Text.RegularExpressions;

namespace Kdaf.Core;

public static class Specification
{
    public const string Version = "integer-minimum/1";

    public static string Identifier(string id)
    {
        if (!Regex.IsMatch(id, @"\A[A-Za-z0-9][A-Za-z0-9_-]{0,63}\z"))
            throw new InvalidDataException($"Некорректный идентификатор «{id}».");
        return id;
    }

    public static void Validate(Project project)
    {
        Identifier(project.Id);
        if (project.SchemaVersion != 1 || string.IsNullOrWhiteSpace(project.Repository))
            throw new InvalidDataException("Нужны версия схемы 1 и ссылка на репозиторий.");
    }

    public static void Validate(Rule rule)
    {
        Identifier(rule.Id);
        if (rule.SchemaVersion != 1 || rule.Version < 1 || rule.View != "target" || rule.Status != "accepted")
            throw new InvalidDataException($"{rule.Id}: требуется принятая норма target/accepted версии ≥ 1.");
        string[] fields = [rule.Input, rule.Unit, rule.Scope, rule.Evidence.Source,
                           rule.Evidence.Revision, rule.Evidence.Locator];
        if (fields.Any(string.IsNullOrWhiteSpace))
            throw new InvalidDataException($"{rule.Id}: неполные данные о правиле или источнике.");
        if (rule.Minimum is < 1 or int.MaxValue)
            throw new InvalidDataException($"{rule.Id}: порог должен допускать двух соседей в диапазоне 0..2147483647.");
    }

    public static void Validate(Coverage policy)
    {
        if (policy.SchemaVersion != 1 || policy.Version < 1 || policy.MaxScenarios is < 1 or > 256)
            throw new InvalidDataException("Некорректная политика покрытия.");
    }

    public static Scenario[] Generate(SpecificationInput input)
    {
        var (project, baseline, delta, policy, _) = input;
        var target = delta.Target;
        Validate(project);
        Validate(baseline);
        Validate(target);
        Validate(policy);
        Identifier(delta.ChangeId);
        if (delta.SchemaVersion != 1 || delta.Operation != "replaceMinimum" ||
            delta.BaseVersion != baseline.Version || target.Version != (long)baseline.Version + 1 ||
            baseline.Id != target.Id || baseline.Scope != target.Scope || baseline.Input != target.Input ||
            baseline.Unit != target.Unit || baseline.Minimum == target.Minimum)
            throw new InvalidDataException("Дельта должна менять только порог правила и ссылаться на точную базовую версию.");
        if (delta.CoverageVersion != policy.Version || delta.Fixtures.Length is < 1 or > 256 ||
            delta.Fixtures.Any(x => x < 0))
            throw new InvalidDataException("Некорректные фикстуры или политика покрытия.");

        // Old boundaries remain regression probes. The target is the only oracle.
        var values = new SortedSet<int>(delta.Fixtures) { 0 };
        foreach (int minimum in new[] { baseline.Minimum, target.Minimum })
            values.UnionWith([minimum - 1, minimum, minimum + 1]);
        if (values.Count > policy.MaxScenarios)
            throw new InvalidDataException($"Необходимо {values.Count} сценариев при лимите {policy.MaxScenarios}.");
        return values.Select(x => new Scenario(x, x >= target.Minimum)).ToArray();
    }

    public static int[] Mismatches(Acceptance spec, Observation[] observations)
    {
        var actual = new Dictionary<int, bool>();
        foreach (var observation in observations)
            if (observation is null || !actual.TryAdd(observation.Value, observation.Actual))
                throw new InvalidDataException("Пустое или повторное наблюдение.");

        if (spec.Compiler != Version || spec.Scenarios.Length == 0 ||
            spec.Scenarios.Any(s => s is null) ||
            !spec.Scenarios.Select(s => s.Value).SequenceEqual(actual.Keys.Order()))
            throw new InvalidDataException("Требуется ровно одно наблюдение на каждый вход зафиксированной спецификации.");
        return spec.Scenarios.Where(s => actual[s.Value] != s.Expected).Select(s => s.Value).ToArray();
    }
}
