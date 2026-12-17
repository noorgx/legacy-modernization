// Strangler-fig gateway: the only public entry point. Every request goes to the monolith unless the
// "catalog-read" flag sends a catalog read to the extracted Rust service. "catalog-shadow" mirrors catalog
// reads to the new service and compares responses without affecting the caller.
using System.Diagnostics;
using OpenFeature;
using OpenFeature.Model;
using OpenFeature.Providers.Flagd;
using Prometheus;
using Yarp.ReverseProxy.Model;

var builder = WebApplication.CreateBuilder(args);
builder.Services.AddReverseProxy().LoadFromConfig(builder.Configuration.GetSection("ReverseProxy"));
builder.Services.AddHttpClient("shadow", c => c.Timeout = TimeSpan.FromSeconds(2));
builder.Services.AddSingleton<ShadowComparer>();

var app = builder.Build();
await Api.Instance.SetProviderAsync(new FlagdProvider(new Uri(app.Configuration["Flagd:Url"] ?? "http://flagd:8013")));
var flags = Api.Instance.GetClient("gateway");

var routed = Metrics.CreateCounter("gateway_requests_total", "Requests by route target and status", "target", "status");
var latency = Metrics.CreateHistogram("gateway_request_seconds", "Upstream latency by target", new HistogramConfiguration
{
    LabelNames = ["target"],
    Buckets = Histogram.ExponentialBuckets(0.001, 2, 14),
});

app.UseHttpMetrics();
app.MapMetrics("/gw/metrics");
app.MapGet("/gw/health", () => Results.Ok(new { status = "ok" }));

app.MapReverseProxy(pipeline =>
{
    pipeline.Use(async (ctx, next) =>
    {
        var feature = ctx.GetReverseProxyFeature();
        var target = "monolith";
        if (feature.Route.Config.RouteId == "catalog-read")
        {
            // Sticky per user when the caller sends one, random otherwise; X-Route-To is the operator override.
            var key = ctx.Request.Headers["X-User-Id"].FirstOrDefault() ?? Guid.NewGuid().ToString();
            var evalCtx = EvaluationContext.Builder().SetTargetingKey(key).Build();
            target = ctx.Request.Headers["X-Route-To"].FirstOrDefault()
                     ?? await flags.GetStringValueAsync("catalog-read", "monolith", evalCtx);
            if (target == "catalog")
            {
                var lookup = ctx.RequestServices.GetRequiredService<Yarp.ReverseProxy.IProxyStateLookup>();
                if (lookup.TryGetCluster("catalog", out var cluster))
                    ctx.ReassignProxyRequest(cluster);
                else
                    target = "monolith";
            }
            else if (await flags.GetBooleanValueAsync("catalog-shadow", false, evalCtx))
            {
                ctx.Items["shadow"] = true;
            }
        }
        ctx.Response.Headers["X-Served-By"] = target;
        var sw = Stopwatch.StartNew();
        var shadow = ctx.Items.ContainsKey("shadow");
        var original = ctx.Response.Body;
        var copy = shadow ? new MemoryStream() : null;
        if (copy is not null) ctx.Response.Body = new TeeStream(original, copy);
        try
        {
            await next();
        }
        finally
        {
            ctx.Response.Body = original;
            latency.WithLabels(target).Observe(sw.Elapsed.TotalSeconds);
            routed.WithLabels(target, ctx.Response.StatusCode.ToString()).Inc();
        }
        if (copy is not null && ctx.Response.StatusCode == 200)
        {
            var comparer = ctx.RequestServices.GetRequiredService<ShadowComparer>();
            var pathAndQuery = ctx.Request.Path + ctx.Request.QueryString;
            var body = copy.ToArray();
            _ = Task.Run(() => comparer.CompareAsync(pathAndQuery, body));
        }
    });
});

app.Run();

/// Writes to the client and keeps a copy for the shadow comparison.
sealed class TeeStream(Stream primary, Stream copy) : Stream
{
    public override bool CanRead => false;
    public override bool CanSeek => false;
    public override bool CanWrite => true;
    public override long Length => throw new NotSupportedException();
    public override long Position { get => throw new NotSupportedException(); set => throw new NotSupportedException(); }
    public override void Flush() => primary.Flush();
    public override Task FlushAsync(CancellationToken ct) => primary.FlushAsync(ct);
    public override int Read(byte[] buffer, int offset, int count) => throw new NotSupportedException();
    public override long Seek(long offset, SeekOrigin origin) => throw new NotSupportedException();
    public override void SetLength(long value) => throw new NotSupportedException();
    public override void Write(byte[] buffer, int offset, int count) { primary.Write(buffer, offset, count); copy.Write(buffer, offset, count); }
    public override async ValueTask WriteAsync(ReadOnlyMemory<byte> buffer, CancellationToken ct = default)
    {
        await primary.WriteAsync(buffer, ct);
        copy.Write(buffer.Span);
    }
}
