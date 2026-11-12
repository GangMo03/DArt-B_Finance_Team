# Prompted key is never passed as a command-line argument or written to a file.
$ErrorActionPreference = 'Stop'
$reviewRoot = $PSScriptRoot
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $reviewRoot '..\..')).Path
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$collectorPath = Join-Path $projectRoot 'src\pipeline\dart_collect.py'
$dataPath = Join-Path $reviewRoot 'collection_data'
if (-not (Test-Path -LiteralPath (Join-Path $dataPath 'meta\universe.csv'))) {
    throw 'Run prepare_collection_environment.py with the project venv first.'
}
$secureKey = Read-Host 'OpenDART API key (hidden; session only)' -AsSecureString
$keyPointer = [IntPtr]::Zero
$previousKey = $env:DART_API_KEY
try {
    $keyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
    $env:DART_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyPointer)
    if ([string]::IsNullOrWhiteSpace($env:DART_API_KEY)) { throw 'API key is empty.' }
    & $pythonPath $collectorPath filings --out $dataPath --start 20230101 --end 20261031
    if ($LASTEXITCODE -ne 0) { throw "Collector failed (exit $LASTEXITCODE)." }
    & $pythonPath $collectorPath summary --out $dataPath --start 20230101 --end 20261031 --n-corps 51
    if ($LASTEXITCODE -ne 0) { throw "Summary failed (exit $LASTEXITCODE)." }
}
finally {
    $env:DART_API_KEY = $previousKey
    $previousKey = $null
    if ($keyPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($keyPointer) }
    if ($null -ne $secureKey) { $secureKey.Dispose() }
}
