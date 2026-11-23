# Script de restauration 1-clic sur un nouveau PC Windows
$ErrorActionPreference = "Stop"
$RepoRoot = $PSScriptRoot

Write-Host "=== 1. Verification Python & Installation de websockets ===" -ForegroundColor Cyan
python --version
python -m pip install -r (Join-Path $RepoRoot "requirements.txt")

Write-Host "=== 2. Restauration des 6 skills Antigravity dans ~/.gemini/config/skills/ ===" -ForegroundColor Cyan
$TargetSkills = Join-Path $HOME ".gemini\config\skills"
New-Item -ItemType Directory -Force -Path $TargetSkills | Out-Null

$SourceSkills = Join-Path $RepoRoot "skills"
Get-ChildItem -Path $SourceSkills -Directory | ForEach-Object {
    Copy-Item -Path $_.FullName -Destination $TargetSkills -Recurse -Force
    Write-Host "  Skill restaure : $($_.Name)"
}
$Changelog = Join-Path $SourceSkills "CHANGELOG.md"
if (Test-Path $Changelog) {
    Copy-Item -Path $Changelog -Destination $TargetSkills -Force
}

Write-Host "=== 3. Tests unitaires du journal ===" -ForegroundColor Cyan
python -m unittest discover -s (Join-Path $RepoRoot "tests")

Write-Host "=== 4. Test en direct du Radar 14 Indices Deriv ===" -ForegroundColor Cyan
python (Join-Path $RepoRoot "scripts\scan_14_deriv.py")

Write-Host "`nSysteme restaure et verifie avec succes !" -ForegroundColor Green
