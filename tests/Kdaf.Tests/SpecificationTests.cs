using Kdaf.Cli;
using Kdaf.Core;

namespace Kdaf.Tests;

public class SpecificationTests
{
    private static SpecificationInput Example()
    {
        var rule = new Rule(1, "R", 3, "checkout", "target", "accepted",
            new Evidence("terms.md", "r1", "§1"), "amount", "RUB", 5);
        var target = rule with { Version = 4, Minimum = 3, Evidence = new Evidence("request.md", "r2", "§2") };
        var delta = new DomainDelta(1, "C", "replaceMinimum", 3, target, 1, [1, 5, 1]);
        return new(new Project(1, "shop", "org/shop"), rule, delta, new Coverage(1, 1, 7), new string('a', 64));
    }

    [Fact]
    public void BoundariesAreSortedUniqueAndComputedFromTarget()
    {
        var scenarios = Specification.Generate(Example());
        Assert.Equal([0, 1, 2, 3, 4, 5, 6], scenarios.Select(s => s.Value));
        Assert.Equal([false, false, false, true, true, true, true], scenarios.Select(s => s.Expected));
    }

    [Theory]
    [InlineData("target", "proposed")]
    [InlineData("target", "conflicting")]
    [InlineData("planned", "accepted")]
    [InlineData("as-is", "observed")]
    public void NonNormativeInputsAreRejected(string view, string status)
    {
        var input = Example();
        var target = input.Delta.Target with { View = view, Status = status };
        Assert.Throws<InvalidDataException>(() => Specification.Generate(input with
            { Delta = input.Delta with { Target = target } }));
    }

    [Fact]
    public void NoSilentTruncationOrRebasing()
    {
        var input = Example();
        Assert.Throws<InvalidDataException>(() => Specification.Generate(input with
            { Coverage = input.Coverage with { MaxScenarios = 6 } }));
        Assert.Throws<InvalidDataException>(() => Specification.Generate(input with
            { Delta = input.Delta with { BaseVersion = 2 } }));
        Assert.Throws<InvalidDataException>(() => Specification.Generate(input with
            { Delta = input.Delta with { Fixtures = [-1] } }));
    }

    [Theory]
    [InlineData(0)]
    [InlineData(int.MaxValue)]
    public void UnsupportedBoundariesFailExplicitly(int minimum)
    {
        var input = Example();
        Assert.Throws<InvalidDataException>(() => Specification.Generate(input with
            { Baseline = input.Baseline with { Minimum = minimum } }));
    }

    [Fact]
    public void VerificationRequiresExactInputs()
    {
        var spec = new Acceptance(Specification.Version, "P", "C", "R", 3, 4, "amount", "RUB", "digest",
            [new(2, false), new(3, true)]);
        Assert.Empty(Specification.Mismatches(spec, [new(3, true), new(2, false)]));
        Assert.Equal([3], Specification.Mismatches(spec, [new(2, false), new(3, false)]));
        Assert.Throws<InvalidDataException>(() => Specification.Mismatches(spec, [new(2, false)]));
        Assert.Throws<InvalidDataException>(() => Specification.Mismatches(spec, [new(2, false), new(2, true)]));
        Assert.Throws<InvalidDataException>(() => Specification.Mismatches(spec, [new(2, false), new(4, true)]));
    }

    [Theory]
    [InlineData("""{"value":5}""")]
    [InlineData("""{"value":5,"actual":false,"actual":true}""")]
    [InlineData("""{"value":5,"actual":true,"expected":true}""")]
    public void InvalidObservationsCannotDefaultToSuccess(string json) =>
        Assert.Throws<System.Text.Json.JsonException>(() =>
            Documents.Decode<Observation>(System.Text.Encoding.UTF8.GetBytes(json)));

    [Theory]
    [InlineData("../root")]
    [InlineData("a/b")]
    [InlineData("..")]
    [InlineData("x\n")]
    public void IdCannotEscapeWorkspace(string id) =>
        Assert.Throws<InvalidDataException>(() => Specification.Identifier(id));
}
