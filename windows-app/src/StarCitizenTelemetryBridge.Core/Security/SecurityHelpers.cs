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
}

public static partial class PrivacyScrubber
{
    [GeneratedRegex(@"(Bearer\s+)[^\s""',;]+", RegexOptions.IgnoreCase | RegexOptions.Compiled)]
    private static partial Regex BearerRegex();

    [GeneratedRegex(@"((?:ws_token|mqtt_password|password|token)\s*[:=]\s*[""']?)([^""'\s,}]+)([""']?)", RegexOptions.IgnoreCase | RegexOptions.Compiled)]
    private static partial Regex SecretFieldRegex();

    [GeneratedRegex(@"[A-Za-z]:\\Users\\[^\\\s""']+", RegexOptions.Compiled)]
    private static partial Regex WindowsUserPathRegex();

    [GeneratedRegex(@"/home/[^/\s""']+", RegexOptions.Compiled)]
    private static partial Regex PosixUserPathRegex();

    public static string Scrub(string? text, IEnumerable<string?>? secrets = null)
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
        output = WindowsUserPathRegex().Replace(output, @"C:\Users\<REDACTED>");
        output = PosixUserPathRegex().Replace(output, "/home/<REDACTED>");
        return output;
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
