param(
    [string]$Python = "python"
)

$scriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
& $Python -m streamlit run (Join-Path $scriptRoot "gui\app.py") --server.address 127.0.0.1
