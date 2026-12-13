using Kdaf.Cli;

namespace Kdaf.Tests;

public sealed class FeatureCatalogTests
{
    private const string Table = """
        | ID | Сценарий | Предусловия | Действие | Ожидаемый результат |
        | --- | --- | --- | --- | --- |
        """;

    [Fact]
    public void PreservesCoordinateSuffixAndEscapedPipesAndIgnoresFencedExample()
    {
        var markdown = string.Join("\n", "```md", Table, "| BAD-01 | a | b | c | d |", "```",
                                   Table, @"| SHIP-01a | доставка | заказ | рассчитать | A\|B |");
        var row = Assert.Single(FeatureCatalog.ReadTable(markdown, "feature.md"));
        Assert.Equal(new FeatureCatalog.Case("SHIP-01a", "доставка", "заказ", "рассчитать", "A|B", 8), row);
    }

    [Theory]
    [InlineData("| A-01 | a | b | c | |")]
    [InlineData("| A-01 | a | b | c | d ||")]
    [InlineData("| произвольное имя | a | b | c | d |")]
    public void ReportsMalformedRowsAtTheirSource(string row)
    {
        var error = Assert.Throws<InvalidDataException>(() =>
            FeatureCatalog.ReadTable(Table + "\r\n" + row, "feature.md"));
        Assert.Contains("feature.md:3", error.Message);
    }
}
