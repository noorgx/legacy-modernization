using System.Text.Json;
using Prometheus;

/// Calls the new service with the same request and compares JSON semantically (numbers by value, so
/// 8.50 equals 8.5). Mismatches are counted and logged with the first differing path.
public sealed class ShadowComparer(IHttpClientFactory http, IConfiguration config, ILogger<ShadowComparer> log)
{
    private static readonly Counter Results = Metrics.CreateCounter("gateway_shadow_total", "Shadow comparisons by result", "result");
    private readonly string _base = config["Shadow:CatalogUrl"] ?? "http://catalog:8080";

    public async Task CompareAsync(string pathAndQuery, byte[] monolithBody)
    {
        try
        {
            using var resp = await http.CreateClient("shadow").GetAsync(_base + pathAndQuery);
            var newBody = await resp.Content.ReadAsByteArrayAsync();
            using var a = JsonDocument.Parse(monolithBody);
            using var b = JsonDocument.Parse(newBody);
            var diff = JsonDiff.FirstDifference(a.RootElement, b.RootElement, "$");
            if (diff is null) Results.WithLabels("match").Inc();
            else
            {
                Results.WithLabels("mismatch").Inc();
                log.LogWarning("shadow mismatch {Path} at {Diff}", pathAndQuery, diff);
            }
        }
        catch (Exception e)
        {
            Results.WithLabels("error").Inc();
            log.LogWarning("shadow error {Path}: {Error}", pathAndQuery, e.Message);
        }
    }
}

public static class JsonDiff
{
    /// Returns the JSON path of the first difference, or null when equal.
    public static string? FirstDifference(JsonElement a, JsonElement b, string path)
    {
        if (a.ValueKind != b.ValueKind) return $"{path} (type {a.ValueKind} vs {b.ValueKind})";
        switch (a.ValueKind)
        {
            case JsonValueKind.Object:
                var bProps = b.EnumerateObject().ToDictionary(p => p.Name, p => p.Value);
                foreach (var p in a.EnumerateObject())
                {
                    if (!bProps.Remove(p.Name, out var bv)) return $"{path}.{p.Name} (missing)";
                    var d = FirstDifference(p.Value, bv, $"{path}.{p.Name}");
                    if (d is not null) return d;
                }
                return bProps.Count > 0 ? $"{path}.{bProps.Keys.First()} (extra)" : null;
            case JsonValueKind.Array:
                var al = a.GetArrayLength();
                if (al != b.GetArrayLength()) return $"{path} (length {al} vs {b.GetArrayLength()})";
                for (var i = 0; i < al; i++)
                {
                    var d = FirstDifference(a[i], b[i], $"{path}[{i}]");
                    if (d is not null) return d;
                }
                return null;
            case JsonValueKind.Number:
                return a.GetDecimal() == b.GetDecimal() ? null : $"{path} ({a} vs {b})";
            default:
                return a.ToString() == b.ToString() ? null : $"{path} ({a} vs {b})";
        }
    }
}
