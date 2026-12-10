# Creates the Capstone repository on GitHub, adds the team and pushes.
# Run once after:  gh auth login
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts/create_github_repo.ps1

$ErrorActionPreference = "Stop"

if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    Write-Host "GitHub CLI is missing. Install it first:" -ForegroundColor Yellow
    Write-Host "  winget install --id GitHub.cli"
    Write-Host "Then open a new terminal and run: gh auth login"
    exit 1
}

gh auth status
if ($LASTEXITCODE -ne 0) {
    Write-Host "Not logged in. Run: gh auth login" -ForegroundColor Yellow
    exit 1
}

$owner = gh api user --jq .login
$repo = "Capstone"

gh repo view "$owner/$repo" 2>$null | Out-Null
if ($LASTEXITCODE -eq 0) {
    Write-Host "Repository $owner/$repo already exists."
} else {
    gh repo create $repo --public --description "PS-200 Inventory & Reconciliation Engine - Fertiliser DBT" --source . --remote origin --push
}

# Admin is the highest permission GitHub offers. dan-jose2006 is the leader.
gh api -X PUT "repos/$owner/$repo/collaborators/dan-jose2006" -f permission=admin | Out-Null
gh api -X PUT "repos/$owner/$repo/collaborators/chrisderick4626e" -f permission=push | Out-Null

Write-Host "Done: https://github.com/$owner/$repo" -ForegroundColor Green
Write-Host "dan-jose2006: admin (leader) | chrisderick4626e: push"
Write-Host "Each invited member must accept the email invitation."
