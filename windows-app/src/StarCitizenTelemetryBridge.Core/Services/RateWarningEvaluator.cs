namespace StarCitizenTelemetryBridge.Core.Services;

public enum RateSeverity
{
    Recommended,
    Warning,
    Critical,
}

public sealed record RateWarningInfo(
    RateSeverity Severity,
    string Title,
    string Message);

public static class RateWarningEvaluator
{
    public static RateWarningInfo Evaluate(double maxHz)
    {
        if (maxHz <= 5.0)
        {
            return new RateWarningInfo(
                RateSeverity.Recommended,
                "Recommended Rate Guidance (≤ 5.0 Hz)",
                $"Publishing numeric telemetry at 5.0 Hz or lower helps keep CPU usage, Mosquitto traffic, and Home Assistant Recorder database growth low on compact Home Assistant hosts (currently set to {maxHz:0.0} Hz). Binary states (gear, lights, shields, alerts) always publish immediately.");
        }

        if (maxHz <= 10.0)
        {
            return new RateWarningInfo(
                RateSeverity.Warning,
                "Moderate Load Warning",
                $"At {maxHz:0.0} Hz, numeric sensors write up to {(int)Math.Ceiling(maxHz)} updates/sec per active group. Consider disabling unused high-frequency sensors (such as Force Feedback) to reduce Home Assistant Recorder DB growth.");
        }

        return new RateWarningInfo(
            RateSeverity.Critical,
            "High Load Warning — May Overwhelm Home Assistant",
            $"Rates above 10 Hz ({maxHz:0.0} Hz) can flood Mosquitto, rapidly inflate the Home Assistant Recorder database, and cause UI lag or dropped frames on compact Home Assistant hosts. Use only for short diagnostics.");
    }
}
