
param(
    [switch]$InstallDependencies
)

# ==========================================
# CONFIGURATION
# ==========================================

$services = @(
    "user-service",
    "budget-service",
    "shopping-service",
    "analytics-service"
)

$python = "py"
$pythonVersion = "-3.12"

$root = $PSScriptRoot
$resultsDir = Join-Path $root "test-results"

# Додаємо спільний пакет FamilyPlan до Python import path
$commonPath = Join-Path $root "backend\common"

$previousPythonPath = $env:PYTHONPATH

if ([string]::IsNullOrWhiteSpace($previousPythonPath)) {
    $env:PYTHONPATH = $commonPath
}
else {
    $env:PYTHONPATH = "$commonPath$([IO.Path]::PathSeparator)$previousPythonPath"
}

$results = @()
$failedServices = @()

New-Item -ItemType Directory -Path $resultsDir -Force | Out-Null

# ==========================================
# PYTHON CHECK
# ==========================================

Write-Host "`n====================================" -ForegroundColor Cyan
Write-Host "       FAMILYPLAN TEST RUNNER       " -ForegroundColor Cyan
Write-Host "====================================" -ForegroundColor Cyan

Write-Host "`nChecking Python 3.12..." -ForegroundColor Yellow

& $python $pythonVersion --version

if ($LASTEXITCODE -ne 0) {
    Write-Host "Python 3.12 not found!" -ForegroundColor Red
    exit 1
}

# ==========================================
# SERVICE TESTS
# ==========================================

foreach ($service in $services) {

    $servicePath = Join-Path $root "backend\$service"

    $serviceFailed = $false

    Write-Host "`n====================================" -ForegroundColor Cyan
    Write-Host "Testing: $service" -ForegroundColor Cyan
    Write-Host "====================================" -ForegroundColor Cyan

    if (-not (Test-Path $servicePath)) {
        Write-Host "Service folder not found!" -ForegroundColor Red

        $results += [PSCustomObject]@{
            Service  = $service
            Status   = "NOT FOUND"
            Tests    = 0
            Failures = 0
            Errors   = 0
            Skipped  = 0
        }

        $failedServices += $service
        continue
    }

    Push-Location $servicePath

    try {

        # ----------------------------------
        # 1. Optional dependency installation
        # ----------------------------------

        if ($InstallDependencies) {

            Write-Host "`nInstalling dependencies..." -ForegroundColor Yellow

            $requirements = Join-Path $servicePath "requirements.txt"
            $testRequirements = Join-Path $servicePath "requirements-test.txt"

            if (Test-Path $requirements) {

                & $python $pythonVersion -m pip install -r $requirements --quiet

                if ($LASTEXITCODE -ne 0) {
                    Write-Host "Main dependencies installation failed!" -ForegroundColor Red
                    $serviceFailed = $true
                }
            }

            if (-not $serviceFailed) {

                if (Test-Path $testRequirements) {

                    & $python $pythonVersion -m pip install -r $testRequirements --quiet

                }
                else {

                    & $python $pythonVersion -m pip install pytest httpx --quiet

                }

                if ($LASTEXITCODE -ne 0) {
                    Write-Host "Test dependencies installation failed!" -ForegroundColor Red
                    $serviceFailed = $true
                }
            }
        }

        if ($serviceFailed) {
            throw "Dependency installation failed."
        }

        # ----------------------------------
        # 2. Discover test files
        # ----------------------------------

        Write-Host "`nDiscovering test files..." -ForegroundColor Yellow

        $testFiles = @(
            Get-ChildItem $servicePath -Recurse -File -Filter "test_*.py" |
            Where-Object {
                $_.FullName -notmatch '\\(venv|\.venv|__pycache__|\.pytest_cache|site-packages)\\'
            }
        )

        if ($testFiles.Count -eq 0) {

            Write-Host "No test files found!" -ForegroundColor Red

            $results += [PSCustomObject]@{
                Service  = $service
                Status   = "NO TESTS"
                Tests    = 0
                Failures = 0
                Errors   = 0
                Skipped  = 0
            }

            $failedServices += $service
            continue
        }

        Write-Host "Found $($testFiles.Count) test files." -ForegroundColor Green

        # ----------------------------------
        # 3. Run tests
        # ----------------------------------

        Write-Host "`nRunning tests..." -ForegroundColor Yellow

        $junitPath = Join-Path $resultsDir "$service-results.xml"
        $logPath = Join-Path $resultsDir "$service.log"

        $pytestArgs = @(
            "-3.12",
            "-m",
            "pytest",
            "-v",
            "--tb=short",
            "--junitxml=$junitPath"
        ) + @($testFiles | ForEach-Object { $_.FullName })

        & $python @pytestArgs 2>&1 |
            Tee-Object -FilePath $logPath

        $pytestExitCode = $LASTEXITCODE

        # ----------------------------------
        # 4. Read test statistics
        # ----------------------------------

        $totalTests = 0
        $failures = 0
        $errors = 0
        $skipped = 0

        if (Test-Path $junitPath) {

            try {
                [xml]$report = Get-Content $junitPath -Raw

                $suites = @($report.SelectNodes("//testsuite"))

                foreach ($suite in $suites) {
                    $totalTests += [int]$suite.GetAttribute("tests")
                    $failures += [int]$suite.GetAttribute("failures")
                    $errors += [int]$suite.GetAttribute("errors")
                    $skipped += [int]$suite.GetAttribute("skipped")
                }
            }
            catch {
                Write-Host "Could not read JUnit report: $($_.Exception.Message)" -ForegroundColor Yellow
            }
        }

        # ----------------------------------
        # 5. Service result
        # ----------------------------------

        if ($pytestExitCode -eq 0) {

            Write-Host "`n$service : PASSED" -ForegroundColor Green
            $status = "PASSED"

        }
        else {

            Write-Host "`n$service : FAILED" -ForegroundColor Red
            $status = "FAILED"
            $serviceFailed = $true

        }

        $results += [PSCustomObject]@{
            Service  = $service
            Status   = $status
            Tests    = $totalTests
            Failures = $failures
            Errors   = $errors
            Skipped  = $skipped
        }

        if ($serviceFailed) {
            $failedServices += $service
        }

    }
    catch {

        Write-Host "`nError: $($_.Exception.Message)" -ForegroundColor Red

        if (-not ($results | Where-Object { $_.Service -eq $service })) {

            $results += [PSCustomObject]@{
                Service  = $service
                Status   = "ERROR"
                Tests    = 0
                Failures = 0
                Errors   = 1
                Skipped  = 0
            }
        }

        $failedServices += $service
    }
    finally {
        Pop-Location
    }
}

# ==========================================
# FINAL SUMMARY
# ==========================================

Write-Host "`n====================================" -ForegroundColor Cyan
Write-Host "           FINAL SUMMARY            " -ForegroundColor Cyan
Write-Host "====================================" -ForegroundColor Cyan

$results | Format-Table Service, Status, Tests, Failures, Errors, Skipped -AutoSize

$totalTests = ($results | Measure-Object -Property Tests -Sum).Sum
$totalFailures = ($results | Measure-Object -Property Failures -Sum).Sum
$totalErrors = ($results | Measure-Object -Property Errors -Sum).Sum
$totalSkipped = ($results | Measure-Object -Property Skipped -Sum).Sum

Write-Host "`nTOTAL TESTS: $totalTests" -ForegroundColor Cyan
Write-Host "FAILURES:    $totalFailures" -ForegroundColor Cyan
Write-Host "ERRORS:      $totalErrors" -ForegroundColor Cyan
Write-Host "SKIPPED:     $totalSkipped" -ForegroundColor Cyan

if ($failedServices.Count -eq 0) {

    Write-Host "`nALL MICROSERVICES PASSED!" -ForegroundColor Green

}
else {

    Write-Host "`nFAILED SERVICES:" -ForegroundColor Red

    $failedServices | Select-Object -Unique | ForEach-Object {
        Write-Host "- $_" -ForegroundColor Red
    }

    Write-Host "`nSome tests did not pass." -ForegroundColor Red
}

Write-Host "`nTest reports saved to: $resultsDir" -ForegroundColor Yellow

if ($failedServices.Count -gt 0) {
    exit 1
}

exit 0
