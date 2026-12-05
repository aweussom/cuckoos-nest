#requires -Version 7.0
# Run claude-copilot.ps1 in another directory: Claude Code works on that
# project, the bridge and its logs stay here.
#
#   .\claude-copilot-in.ps1 C:\src\myproject
#   .\claude-copilot-in.ps1 ..\other -BridgeModel opus -c
#   .\claude-copilot-in.ps1 C:\src\myproject -p "fix the tests"
#
# The first argument is the directory; everything after it goes to
# claude-copilot.ps1 unchanged. Your shell is back where it was when claude
# exits, Ctrl+C included.
#
# No param() block, for the same reason as claude-copilot.ps1: PowerShell
# would bind claude's -p and -c to it.
if ($args.Count -lt 1 -or -not [string]$args[0]) {
    Write-Error "usage: claude-copilot-in.ps1 <directory> [claude-copilot.ps1 arguments...]"
    exit 2
}
$Dir = [string]$args[0]
$Rest = @($args | Select-Object -Skip 1)
if (-not (Test-Path -LiteralPath $Dir -PathType Container)) {
    Write-Error "not a directory: $Dir"
    exit 2
}
$Launcher = Join-Path $PSScriptRoot 'claude-copilot.ps1'
$Target = (Resolve-Path -LiteralPath $Dir).Path
Write-Host "Working in $Target"
$code = 1
Push-Location -LiteralPath $Target
try {
    & $Launcher @Rest
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $code
