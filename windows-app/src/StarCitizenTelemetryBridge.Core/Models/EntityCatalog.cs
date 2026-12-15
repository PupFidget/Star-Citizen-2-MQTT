using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

namespace StarCitizenTelemetryBridge.Core.Models;

public sealed class EntityCatalog
{
    [JsonPropertyName("schema_version")]
    public string SchemaVersion { get; set; } = "";

    [JsonPropertyName("description")]
    public string Description { get; set; } = "";

    [JsonPropertyName("categories")]
    public List<EntityCategory> Categories { get; set; } = new();

    [JsonPropertyName("entities")]
    public List<EntityCatalogItem> Entities { get; set; } = new();
}

public sealed class EntityCategory
{
    [JsonPropertyName("id")]
    public string Id { get; set; } = "";

    [JsonPropertyName("name")]
    public string Name { get; set; } = "";

    [JsonPropertyName("description")]
    public string Description { get; set; } = "";
}

public sealed class EntityCatalogItem
{
    [JsonPropertyName("entity_id")]
    public string EntityId { get; set; } = "";

    [JsonPropertyName("domain")]
    public string Domain { get; set; } = "";

    [JsonPropertyName("default_entity_id")]
    public string DefaultEntityId { get; set; } = "";

    [JsonPropertyName("name")]
    public string Name { get; set; } = "";

    [JsonPropertyName("device")]
    public string Device { get; set; } = "";

    [JsonPropertyName("kind")]
    public string Kind { get; set; } = ""; // sensor | control

    [JsonPropertyName("category")]
    public string Category { get; set; } = "";

    [JsonPropertyName("telemetry_group")]
    public string TelemetryGroup { get; set; } = "";

    [JsonPropertyName("action_name")]
    public string? ActionName { get; set; }

    [JsonPropertyName("description")]
    public string Description { get; set; } = "";

    [JsonPropertyName("preset_essential")]
    public bool PresetEssential { get; set; }

    [JsonPropertyName("preset_minimal")]
    public bool PresetMinimal { get; set; }
}

public static partial class EntityCatalogLoader
{
    [GeneratedRegex("^[a-z0-9_]+$", RegexOptions.Compiled)]
    private static partial Regex EntityIdRegex();

    public static EntityCatalog LoadFromFile(string catalogPath)
    {
        if (!File.Exists(catalogPath))
        {
            throw new FileNotFoundException($"Entity catalog not found at '{catalogPath}'.", catalogPath);
        }

        var json = File.ReadAllText(catalogPath);
        var catalog = JsonSerializer.Deserialize<EntityCatalog>(json)
            ?? throw new InvalidDataException("Entity catalog JSON deserialized to null.");

        foreach (var item in catalog.Entities)
        {
            if (!EntityIdRegex().IsMatch(item.EntityId))
            {
                throw new InvalidDataException($"Invalid entity_id '{item.EntityId}' in entity_catalog.json.");
            }
        }

        return catalog;
    }

    public static EntityCatalog LoadFromBaseDirectory(string? baseDir = null)
    {
        var root = string.IsNullOrWhiteSpace(baseDir) ? AppContext.BaseDirectory : baseDir;
        var candidates = new[]
        {
            Path.Combine(root, "contract", "entity_catalog.json"),
            Path.Combine(root, "shared", "contract", "entity_catalog.json"),
            Path.GetFullPath(Path.Combine(root, "..", "..", "..", "..", "..", "shared", "contract", "entity_catalog.json")),
        };

        foreach (var candidate in candidates)
        {
            if (File.Exists(candidate))
            {
                return LoadFromFile(candidate);
            }
        }

        throw new FileNotFoundException(
            $"Unable to locate entity_catalog.json under '{root}'. Searched: {string.Join(", ", candidates)}"
        );
    }
}
