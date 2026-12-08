# Nocny przebieg Lab 3 dla wszystkich kandydatow. Uruchom przez noc.bat.
# Skrypt: nie pozwala komputerowi zasnac, upewnia sie ze Ollama dziala, w razie bledu wznawia (odpowiedzi modelu sa zapisywane),
# na koniec ponawia kandydatow, dla ktorych model nie dal odpowiedzi, i zapisuje log do wyniki_wszyscy\log_nocny.txt
param(
  [string]$InputDir = "C:\Users\mbuja\Desktop\SIR\Kandydaci",
  [string]$Out = "wyniki_wszyscy",
  [string]$Model = "qwen2.5:3b"
)
Set-Location -Path $PSScriptRoot
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUTF8 = "1"
Add-Type -Namespace Win32 -Name Power -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);'
$flags = [Convert]::ToUInt32("80000001", 16)
[void][Win32.Power]::SetThreadExecutionState($flags)

New-Item -ItemType Directory -Force -Path $Out | Out-Null
$log = Join-Path $Out "log_nocny.txt"

function Test-Ollama {
  try { Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -TimeoutSec 5 | Out-Null; return $true } catch { return $false }
}

for ($i = 1; $i -le 4; $i++) {
  ("=== Przebieg " + $i + ", start " + (Get-Date)) | Tee-Object -FilePath $log -Append
  if (-not (Test-Ollama)) {
    "Ollama nie odpowiada - uruchamiam ollama serve" | Tee-Object -FilePath $log -Append
    Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Minimized
    Start-Sleep -Seconds 15
  }
  python pipeline.py --input $InputDir --out $Out --backend ollama --model $Model --reuse-llm 2>&1 | Tee-Object -FilePath $log -Append
  $kod = $LASTEXITCODE
  ("Kod wyjscia: " + $kod) | Tee-Object -FilePath $log -Append
  if ($kod -eq 0) {
    $baza = Join-Path $Out "baza_kandydatow.json"
    $braki = 0
    try {
      $m = (Get-Content $baza -Raw -Encoding UTF8 | ConvertFrom-Json).meta
      $braki = @($m.kandydaci_bez_odpowiedzi_llm).Count
    } catch { $braki = 0 }
    ("Kandydaci bez odpowiedzi modelu: " + $braki) | Tee-Object -FilePath $log -Append
    if ($braki -eq 0) { break }
  }
}
[void][Win32.Power]::SetThreadExecutionState([Convert]::ToUInt32("80000000", 16))
("=== Koniec: " + (Get-Date)) | Tee-Object -FilePath $log -Append
