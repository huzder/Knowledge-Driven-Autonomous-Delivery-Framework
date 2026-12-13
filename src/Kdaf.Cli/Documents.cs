using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Schema;
using System.Text.Json.Serialization;
using Kdaf.Core;

namespace Kdaf.Cli;

public static class Documents
{
    private static readonly JsonSerializerOptions Options = new()
    {
        TypeInfoResolver = new System.Text.Json.Serialization.Metadata.DefaultJsonTypeInfoResolver(),
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
        WriteIndented = true,
        NewLine = "\n",
        RespectNullableAnnotations = true,
        RespectRequiredConstructorParameters = true,
        AllowDuplicateProperties = false,
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow
    };

    public static byte[] Encode<T>(T value) =>
        Encoding.UTF8.GetBytes(JsonSerializer.Serialize(value, Options) + "\n");

    // Keep Russian source excerpts readable in the reviewable bootstrap catalog.
    private static readonly JsonSerializerOptions CatalogOptions = new(Options)
    {
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.Create(
            System.Text.Unicode.UnicodeRanges.BasicLatin, System.Text.Unicode.UnicodeRanges.Cyrillic)
    };

    public static byte[] EncodeCatalog(FeatureCatalog.Catalog value) =>
        Encoding.UTF8.GetBytes(JsonSerializer.Serialize(value, CatalogOptions) + "\n");

    public static T Decode<T>(byte[] data) =>
        JsonSerializer.Deserialize<T>(data, Options) ?? throw new InvalidDataException("Пустой JSON.");

    public static string Digest(byte[] bytes) => Convert.ToHexStringLower(SHA256.HashData(bytes));

    public static void ExportSchemas(string path)
    {
        Directory.CreateDirectory(path);
        Type[] contracts = [typeof(Project), typeof(Rule), typeof(DomainDelta), typeof(Coverage),
                            typeof(Acceptance), typeof(Observation[])];
        foreach (var type in contracts)
        {
            var schema = Options.GetJsonSchemaAsNode(type, new() { TreatNullObliviousAsNonNullable = true });
            schema.AsObject().Insert(0, "$schema", "https://json-schema.org/draft/2020-12/schema");
            var name = type.IsArray ? "observations" : JsonNamingPolicy.KebabCaseLower.ConvertName(type.Name);
            File.WriteAllBytes(Path.Combine(path, $"{name}.schema.json"), Encode(schema));
        }
    }
}
