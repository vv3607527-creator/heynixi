# Optional Claude Code PermissionRequest hook. Silence preserves the normal prompt.
$ErrorActionPreference = 'Stop'
$payload = [Console]::In.ReadToEnd()
if ([string]::IsNullOrWhiteSpace($payload) -or $payload.Length -gt 65536) { return }
$startInfo = [System.Diagnostics.ProcessStartInfo]::new()
$startInfo.FileName = Join-Path $PSScriptRoot 'LocalVoice.exe'
$startInfo.Arguments = '--review-claude'
$startInfo.UseShellExecute = $false
$startInfo.RedirectStandardInput = $true
$startInfo.CreateNoWindow = $true
$review = [System.Diagnostics.Process]::Start($startInfo)
try {
    $bytes = [Text.Encoding]::UTF8.GetBytes($payload)
    $review.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
    $review.StandardInput.Close()
    if (-not $review.WaitForExit(100000)) { return }
    if ($review.ExitCode -eq 40) { $answer = 'allow' }
    elseif ($review.ExitCode -eq 41) { $answer = 'deny' }
    else { return }
    @{ hookSpecificOutput = @{ hookEventName = 'PermissionRequest'
                               decision = @{ behavior = $answer } } } | ConvertTo-Json -Depth 5 -Compress
} finally {
    $review.Dispose()
}
