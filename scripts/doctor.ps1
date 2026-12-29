[CmdletBinding()]
param(
    [string]$Python = "python",
    [switch]$Json,
    [switch]$Strict
)

$ErrorActionPreference = "Stop"
$checks = [System.Collections.Generic.List[object]]::new()

function Add-Check {
    param(
        [string]$Name,
        [ValidateSet("pass", "warn", "fail")][string]$Status,
        [bool]$Required,
        [string]$Detail
    )
    $checks.Add([pscustomobject]@{
        name = $Name
        status = $Status
        required = $Required
        detail = $Detail
    })
}

function Get-CommandPath {
    param([string]$Name)
    $command = Get-Command $Name -ErrorAction SilentlyContinue
    if ($null -eq $command) { return $null }
    return $command.Source
}

function Test-MinimumVersion {
    param([string]$Actual, [version]$Minimum)
    try {
        $parsed = [version]($Actual.Trim() -replace "^[^0-9]*", "")
        return ($parsed -ge $Minimum)
    } catch {
        return $false
    }
}

$pythonPath = Get-CommandPath $Python
if (-not $pythonPath) {
    Add-Check "Python 3.11+" "fail" $true "Python executable '$Python' was not found. Activate the project virtual environment or pass -Python."
} else {
    $pythonVersionText = (& $Python --version 2>&1 | Out-String).Trim()
    $pythonVersion = ($pythonVersionText -replace "^Python\s+", "").Trim()
    if (Test-MinimumVersion $pythonVersion ([version]"3.11")) {
        Add-Check "Python 3.11+" "pass" $true "$pythonVersionText ($pythonPath)"
    } else {
        Add-Check "Python 3.11+" "fail" $true "Found $pythonVersionText; Python 3.11 or newer is required."
    }

    $probe = @'
import importlib.util, json
modules = ["fastapi", "uvicorn", "pydantic", "pypdf", "pptx", "PIL", "pytesseract", "faster_whisper", "sentence_transformers", "pyttsx3"]
print(json.dumps({name: importlib.util.find_spec(name) is not None for name in modules}))
'@
    try {
        $moduleJson = (& $Python -c $probe 2>&1 | Out-String).Trim()
        $modules = $moduleJson | ConvertFrom-Json
        foreach ($name in @("fastapi", "uvicorn", "pydantic", "pypdf", "pptx")) {
            if ($modules.$name) {
                Add-Check "Python package: $name" "pass" $true "Installed."
            } else {
                Add-Check "Python package: $name" "fail" $true "Missing. Install services/ai-engine/requirements-dev.txt."
            }
        }
        foreach ($name in @("PIL", "pytesseract", "faster_whisper", "sentence_transformers", "pyttsx3")) {
            if ($modules.$name) {
                Add-Check "Optional Python package: $name" "pass" $false "Installed."
            } else {
                Add-Check "Optional Python package: $name" "warn" $false "Not installed; the corresponding optional feature may be unavailable."
            }
        }
    } catch {
        Add-Check "Python package probe" "warn" $false "Could not inspect imports: $($_.Exception.Message)"
    }
}

$nodePath = Get-CommandPath "node"
if (-not $nodePath) {
    Add-Check "Node.js 22+" "fail" $true "Node.js was not found."
} else {
    $nodeVersion = (& node --version 2>&1 | Out-String).Trim()
    if (Test-MinimumVersion $nodeVersion ([version]"22.0")) {
        Add-Check "Node.js 22+" "pass" $true "$nodeVersion ($nodePath)"
    } else {
        Add-Check "Node.js 22+" "fail" $true "Found $nodeVersion; Node.js 22 or newer is required."
    }
}
$npmPath = Get-CommandPath "npm"
if ($npmPath) {
    $npmVersion = (& npm --version 2>&1 | Out-String).Trim()
    Add-Check "npm" "pass" $true "$npmVersion ($npmPath)"
} else {
    Add-Check "npm" "fail" $true "npm was not found."
}

$ffmpegPath = Get-CommandPath "ffmpeg"
if ($ffmpegPath) {
    $ffmpegVersion = (& ffmpeg -version 2>&1 | Select-Object -First 1)
    Add-Check "FFmpeg" "pass" $true "$ffmpegVersion ($ffmpegPath)"
} else {
    Add-Check "FFmpeg" "fail" $true "Required for video/audio extraction; add ffmpeg to PATH."
}

$tesseractPath = Get-CommandPath "tesseract"
if ($tesseractPath) {
    $languages = (& tesseract --list-langs 2>&1 | Select-Object -Skip 1) -join ", "
    Add-Check "Tesseract OCR" "pass" $false "Installed. Languages: $languages"
} else {
    Add-Check "Tesseract OCR" "warn" $false "Not found; OCR slide extraction will be unavailable."
}

$ollamaPath = Get-CommandPath "ollama"
if ($ollamaPath) {
    try {
        $ollama = Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3
        $modelCount = @($ollama.models).Count
        if ($modelCount -gt 0) {
            Add-Check "Ollama local models" "pass" $false "$modelCount model(s) available at loopback."
        } else {
            Add-Check "Ollama local models" "warn" $false "Ollama is running but no models are installed."
        }
    } catch {
        Add-Check "Ollama local models" "warn" $false "CLI is installed but the local API is not responding at 127.0.0.1:11434."
    }
} else {
    Add-Check "Ollama local models" "warn" $false "Not installed; local AI tutor/exam features will be unavailable."
}

try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" -TimeoutSec 3
    if ($health.status -eq "ok") {
        Add-Check "AI Engine health" "pass" $false "Local engine responds. FFmpeg available: $($health.ffmpeg_available)."
    } else {
        Add-Check "AI Engine health" "warn" $false "Engine responded but did not report status=ok."
    }
} catch {
    Add-Check "AI Engine health" "warn" $false "Local engine is not running at 127.0.0.1:8000. Start it to run API smoke tests."
}

$failedRequired = @($checks | Where-Object { $_.required -and $_.status -eq "fail" }).Count
$summary = [pscustomobject]@{
    generated_at = (Get-Date).ToUniversalTime().ToString("o")
    overall = if ($failedRequired -eq 0) { "ready_for_smoke_test" } else { "prerequisites_missing" }
    required_failures = $failedRequired
    checks = $checks
    note = "Read-only prerequisite check. It does not test real media imports, model quality, GPU performance, accessibility, or production deployment."
}

if ($Json) {
    $summary | ConvertTo-Json -Depth 6
} else {
    Write-Host ""
    Write-Host "AI Student local readiness"
    foreach ($check in $checks) {
        $symbol = switch ($check.status) { "pass" { "[OK]" } "warn" { "[--]" } "fail" { "[!!]" } }
        Write-Host ("{0} {1}: {2}" -f $symbol, $check.name, $check.detail)
    }
    Write-Host ""
    Write-Host ("Overall: {0} (required failures: {1})" -f $summary.overall, $failedRequired)
    Write-Host $summary.note
}

if ($Strict -and $failedRequired -gt 0) { exit 1 }
