$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$scriptPath = Join-Path $PSScriptRoot 'fetch_remaining_document.py'
$secureKey = Read-Host 'OpenDART API key VALUE ONLY (hidden; 40 characters)' -AsSecureString
$keyPointer = [IntPtr]::Zero
$previousKey = $env:DART_API_KEY
try {
    $keyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
    $env:DART_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyPointer)
    & $pythonPath $scriptPath
}
finally {
    $env:DART_API_KEY = $previousKey
    $previousKey = $null
    if ($keyPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($keyPointer) }
    if ($null -ne $secureKey) { $secureKey.Dispose() }
}
Write-Host 'Finished. A saved ZIP still needs an independent body review before completion.'
