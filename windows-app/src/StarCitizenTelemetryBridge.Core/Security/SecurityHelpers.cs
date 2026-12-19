using System.Net;
using System.Net.Sockets;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;

namespace StarCitizenTelemetryBridge.Core.Security;

public static class DpapiSecretProtector
{
    // App-specific entropy bound into DPAPI CurrentUser protection.
    private static readonly byte[] DefaultEntropy = Encoding.UTF8.GetBytes("StarCitizenTelemetryBridge::DPAPI::v1");

    public static string Protect(string? plaintext, byte[]? entropy = null)
    {
        if (string.IsNullOrEmpty(plaintext))
        {
            return string.Empty;
        }

        var raw = Encoding.UTF8.GetBytes(plaintext);
        var cipher = ProtectedData.Protect(raw, entropy ?? DefaultEntropy, DataProtectionScope.CurrentUser);
        return Convert.ToBase64String(cipher);
    }

    public static string Unprotect(string? protectedBase64, byte[]? entropy = null)
    {
        if (string.IsNullOrWhiteSpace(protectedBase64))
        {
            return string.Empty;
        }

        var cipher = Convert.FromBase64String(protectedBase64);
        var raw = ProtectedData.Unprotect(cipher, entropy ?? DefaultEntropy, DataProtectionScope.CurrentUser);
        return Encoding.UTF8.GetString(raw);
    }
}

public static partial class SecurityHelpers
{
    public static string GenerateBearerToken(int byteLength = 32)
    {
        if (byteLength < 16)
        {
            throw new ArgumentOutOfRangeException(nameof(byteLength), "Token must be at least 16 bytes.");
        }

        var bytes = RandomNumberGenerator.GetBytes(byteLength);
        return Convert.ToBase64String(bytes)
            .TrimEnd('=')
            .Replace('+', '-')
            .Replace('/', '_');
    }

    public static bool FixedTimeEquals(string? a, string? b)
    {
        var bytesA = Encoding.UTF8.GetBytes(a ?? string.Empty);
        var bytesB = Encoding.UTF8.GetBytes(b ?? string.Empty);
        return CryptographicOperations.FixedTimeEquals(bytesA, bytesB);
    }

    public static (bool IsValid, string Trimmed, string? Error) ValidateTelemetryPassphrase(string? raw)
    {
        var trimmed = (raw ?? string.Empty).Trim();
        if (trimmed.Length == 0)
        {
            return (false, string.Empty, "Enter the Game Telemetry Passphrase from Star Citizen.");
        }

        if (Encoding.UTF8.GetByteCount(trimmed) > 128)
        {
            return (false, trimmed, "Passphrase must be 128 bytes or fewer.");
        }

        foreach (var ch in trimmed)
        {
            if (ch < 0x20 || ch > 0x7E)
            {
                return (false, trimmed, "Passphrase must contain only printable ASCII characters.");
            }
        }

        return (true, trimmed, null);
    }
}

public static partial class PrivacyScrubber
{
    private static readonly HashSet<string> GenericSystemNames = new(StringComparer.OrdinalIgnoreCase)
    {
        "user",
        "users",
        "root",
        "admin",
        "administrator",
        "system",
        "default",
        "public",
        "runner",
        "runneradmin",
        "app",
        "sc_telemetry",
        "guest",
        "localservice",
        "networkservice",
        "defaultaccount",
    };

    [GeneratedRegex(@"(Bearer\s+)[^\s""',;]+", RegexOptions.IgnoreCase | RegexOptions.Compiled)]
    private static partial Regex BearerRegex();

    [GeneratedRegex(@"((?:ws_token|mqtt_password|password|token|sc_ws_token|sc_mqtt_password|telemetry_passphrase|sc_telemetry_passphrase|passphrase)\s*[:=]\s*[""']?)([^""'\s,}]+)([""']?)", RegexOptions.IgnoreCase | RegexOptions.Compiled)]
    private static partial Regex SecretFieldRegex();

    [GeneratedRegex(@"(--(?:ws-token|mqtt-password|telemetry-passphrase)(?:\s+|=)[""']?)([^""'\s]+)([""']?)", RegexOptions.IgnoreCase | RegexOptions.Compiled)]
    private static partial Regex CliSecretRegex();

    [GeneratedRegex(@"([?&](?:token|access_token)=)[^&\s""']+", RegexOptions.IgnoreCase | RegexOptions.Compiled)]
    private static partial Regex QueryTokenRegex();

    [GeneratedRegex(@"[A-Za-z]:\\{1,2}Users\\{1,2}[^\\\s""']+", RegexOptions.IgnoreCase | RegexOptions.Compiled)]
    private static partial Regex WindowsUserPathRegex();

    [GeneratedRegex(@"[A-Za-z]:/Users/[^/\s""']+", RegexOptions.IgnoreCase | RegexOptions.Compiled)]
    private static partial Regex WindowsUserSlashPathRegex();

    [GeneratedRegex(@"/home/[^/\s""']+", RegexOptions.Compiled)]
    private static partial Regex PosixUserPathRegex();

    [GeneratedRegex(@"\[([0-9A-Fa-f:.]+(?:%[A-Za-z0-9_.-]+)?)\](?::(\d{1,5}))?", RegexOptions.Compiled)]
    private static partial Regex BracketedIpv6Regex();

    [GeneratedRegex(@"(?<![A-Za-z0-9_:.])((?:[0-9A-Fa-f]{0,4}:){2,7}(?:[0-9A-Fa-f]{0,4}|(?:\d{1,3}\.){3}\d{1,3})(?:%[A-Za-z0-9_.-]+)?)(?![A-Za-z0-9_:.])", RegexOptions.Compiled)]
    private static partial Regex BareIpv6Regex();

    [GeneratedRegex(@"(?<![A-Za-z0-9_.])((?:\d{1,3}\.){3}\d{1,3})(?::(\d{1,5}))?(?![A-Za-z0-9_.])", RegexOptions.Compiled)]
    private static partial Regex Ipv4Regex();

    public static string Scrub(
        string? text,
        IEnumerable<string?>? secrets = null,
        IEnumerable<string?>? usernames = null,
        bool scrubLanIps = false,
        IDictionary<string, string>? lanIpMap = null)
    {
        if (string.IsNullOrEmpty(text))
        {
            return text ?? string.Empty;
        }

        var output = text;
        if (secrets is not null)
        {
            foreach (var secret in secrets)
            {
                if (!string.IsNullOrEmpty(secret) && secret.Length >= 2)
                {
                    output = output.Replace(secret, "[REDACTED]", StringComparison.Ordinal);
                }
            }
        }

        output = BearerRegex().Replace(output, "$1[REDACTED]");
        output = SecretFieldRegex().Replace(output, "$1[REDACTED]$3");
        output = CliSecretRegex().Replace(output, "$1[REDACTED]$3");
        output = QueryTokenRegex().Replace(output, "$1[REDACTED]");
        output = WindowsUserPathRegex().Replace(output, @"C:\Users\<REDACTED>");
        output = WindowsUserSlashPathRegex().Replace(output, "C:/Users/<REDACTED>");
        output = PosixUserPathRegex().Replace(output, "/home/<REDACTED>");

        foreach (var uname in ResolveUsernames(usernames))
        {
            var escaped = Regex.Escape(uname);
            output = Regex.Replace(output, $@"([A-Za-z0-9_.-]+\\{{1,2}}){escaped}\b", "$1<REDACTED>", RegexOptions.IgnoreCase);
            output = Regex.Replace(output, $@"\b{escaped}\b", "<REDACTED>", RegexOptions.IgnoreCase);
        }

        return ScrubIps(output, scrubLanIps, lanIpMap);
    }

    private static string ClassifyIp(IPAddress address)
    {
        var ip = address.IsIPv4MappedToIPv6 ? address.MapToIPv4() : address;
        if (IPAddress.IsLoopback(ip) || ip.Equals(IPAddress.Any) || ip.Equals(IPAddress.IPv6Any))
        {
            return "preserve";
        }

        var bytes = ip.GetAddressBytes();
        if (ip.AddressFamily == AddressFamily.InterNetwork && bytes.Length == 4)
        {
            if (bytes[0] == 10
                || (bytes[0] == 172 && bytes[1] >= 16 && bytes[1] <= 31)
                || (bytes[0] == 192 && bytes[1] == 168)
                || (bytes[0] == 100 && (bytes[1] & 0xC0) == 64)
                || (bytes[0] == 169 && bytes[1] == 254))
            {
                return "lan";
            }

            return "public";
        }

        if (ip.AddressFamily == AddressFamily.InterNetworkV6 && bytes.Length == 16)
        {
            if ((bytes[0] & 0xFE) == 0xFC || (bytes[0] == 0xFE && (bytes[1] & 0xC0) == 0x80))
            {
                return "lan";
            }

            return "public";
        }

        return "public";
    }

    private static bool IsValidPort(string? portText) =>
        string.IsNullOrEmpty(portText)
        || (int.TryParse(portText, out var port) && port is >= 1 and <= 65535);

    private static string? GetIpReplacementToken(
        IPAddress address,
        bool scrubLanIps,
        IDictionary<string, string> ipMap)
    {
        var tier = ClassifyIp(address);
        if (tier == "preserve")
        {
            return null;
        }
        if (tier == "public")
        {
            return "<PUBLIC_IP_REDACTED>";
        }
        if (!scrubLanIps)
        {
            return null;
        }

        var normalized = (address.IsIPv4MappedToIPv6 ? address.MapToIPv4() : address).ToString();
        if (!ipMap.TryGetValue(normalized, out var token))
        {
            token = $"<LAN_IP_{ipMap.Count + 1}>";
            ipMap[normalized] = token;
        }
        return token;
    }

    private static string ScrubIps(
        string text,
        bool scrubLanIps,
        IDictionary<string, string>? lanIpMap)
    {
        var ipMap = lanIpMap ?? new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);

        var output = BracketedIpv6Regex().Replace(text, match =>
        {
            var rawInner = match.Groups[1].Value;
            var portText = match.Groups[2].Success ? match.Groups[2].Value : null;
            if (!rawInner.Contains(':') || !IsValidPort(portText))
            {
                return match.Value;
            }

            var scopeIdx = rawInner.IndexOf('%');
            var bare = scopeIdx >= 0 ? rawInner[..scopeIdx] : rawInner;
            if (!IPAddress.TryParse(bare, out var parsed) || parsed.AddressFamily != AddressFamily.InterNetworkV6)
            {
                return match.Value;
            }

            var token = GetIpReplacementToken(parsed, scrubLanIps, ipMap);
            if (token is null)
            {
                return match.Value;
            }

            return portText is not null ? $"[{token}]:{portText}" : $"[{token}]";
        });

        output = BareIpv6Regex().Replace(output, match =>
        {
            var rawIp = match.Groups[1].Value;
            var scopeIdx = rawIp.IndexOf('%');
            var bare = scopeIdx >= 0 ? rawIp[..scopeIdx] : rawIp;
            if (!IPAddress.TryParse(bare, out var parsed) || parsed.AddressFamily != AddressFamily.InterNetworkV6)
            {
                return match.Value;
            }

            return GetIpReplacementToken(parsed, scrubLanIps, ipMap) ?? match.Value;
        });

        output = Ipv4Regex().Replace(output, match =>
        {
            var rawIp = match.Groups[1].Value;
            var portText = match.Groups[2].Success ? match.Groups[2].Value : null;
            if (!IsValidPort(portText))
            {
                return match.Value;
            }

            if (!IPAddress.TryParse(rawIp, out var parsed) || parsed.AddressFamily != AddressFamily.InterNetwork)
            {
                return match.Value;
            }

            var token = GetIpReplacementToken(parsed, scrubLanIps, ipMap);
            if (token is null)
            {
                return match.Value;
            }

            return portText is not null ? $"{token}:{portText}" : token;
        });

        return output;
    }

    private static IEnumerable<string> ResolveUsernames(IEnumerable<string?>? explicitUsernames)
    {
        IEnumerable<string?> raw = explicitUsernames is not null
            ? explicitUsernames
            : [
                Environment.UserName,
                Path.GetFileName(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile)),
            ];

        return raw
            .Where(u => !string.IsNullOrWhiteSpace(u))
            .Select(u => u!.Trim())
            .Where(u => u.Length >= 3 && !GenericSystemNames.Contains(u))
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .OrderByDescending(u => u.Length);
    }
}

public static class DirectoryAclHelper
{
    /// <summary>
    /// Ensures the target directory exists and is protected with a restrictive ACL
    /// granting FullControl only to the current Windows user and LocalSystem.
    /// </summary>
    public static void EnsureCurrentUserOnlyAcl(string directoryPath)
    {
        var dirInfo = Directory.CreateDirectory(directoryPath);
        if (dirInfo.Attributes.HasFlag(FileAttributes.ReparsePoint))
        {
            throw new IOException($"Refusing to apply ACL to reparse point directory '{directoryPath}'.");
        }

        var identity = WindowsIdentity.GetCurrent();
        var currentSid = identity.User
            ?? throw new InvalidOperationException("Unable to determine current Windows user SID.");
        var systemSid = new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null);

        var security = new DirectorySecurity();
        security.SetAccessRuleProtection(isProtected: true, preserveInheritance: false);
        security.AddAccessRule(new FileSystemAccessRule(
            currentSid,
            FileSystemRights.FullControl,
            InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit,
            PropagationFlags.None,
            AccessControlType.Allow));
        security.AddAccessRule(new FileSystemAccessRule(
            systemSid,
            FileSystemRights.FullControl,
            InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit,
            PropagationFlags.None,
            AccessControlType.Allow));

        dirInfo.SetAccessControl(security);
    }
}
