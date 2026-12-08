$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (Test-Path ".venv\Scripts\python.exe") { $python = (Resolve-Path ".venv\Scripts\python.exe").Path }
elseif (Test-Path "..\.venv\Scripts\python.exe") { $python = (Resolve-Path "..\.venv\Scripts\python.exe").Path }
else { $python = (Get-Command python -ErrorAction Stop).Source }
$env:PYTHONUTF8 = "1"
$env:ATMOSFERA_RAG_BACKEND = "ollama"
$env:ATMOSFERA_RAG_MODEL = "qwen3:4b"
$env:ATMOSFERA_RAG_ENABLED = "1"
& $python manage.py check_local_model
if ($LASTEXITCODE -ne 0) { throw "Ollama/qwen3:4b unavailable. Read README.md. No model was downloaded and no generation was performed." }
& $python manage.py runserver 127.0.0.1:8000
