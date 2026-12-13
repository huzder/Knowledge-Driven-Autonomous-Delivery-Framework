namespace Kdaf.Core;

// Wire format v1. Only one decidable rule is supported: an inclusive integer minimum.
public sealed record Project(int SchemaVersion, string Id, string Repository);
public sealed record Evidence(string Source, string Revision, string Locator);
public sealed record Rule(int SchemaVersion, string Id, int Version, string Scope, string View,
    string Status, Evidence Evidence, string Input, string Unit, int Minimum);
public sealed record DomainDelta(int SchemaVersion, string ChangeId, string Operation,
    int BaseVersion, Rule Target, int CoverageVersion, int[] Fixtures);
public sealed record Coverage(int SchemaVersion, int Version, int MaxScenarios);
public sealed record SpecificationInput(Project Project, Rule Baseline, DomainDelta Delta,
    Coverage Coverage, string RequestSha256);

public sealed record Scenario(int Value, bool Expected);
public sealed record Acceptance(string Compiler, string ProjectId, string ChangeId, string RuleId,
    int BaseVersion, int TargetVersion, string Input, string Unit, string InputsSha256,
    Scenario[] Scenarios);
public sealed record Observation(int Value, bool Actual);
