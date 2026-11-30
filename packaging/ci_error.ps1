# Mostra o fim de um log como anotação de erro no GitHub Actions.
param([string]$Title, [string]$File)
$tail = Get-Content $File -Tail 60 -ErrorAction SilentlyContinue
$msg = ($tail -join "`n") -replace '%', '%25' -replace "`r", '' -replace "`n", '%0A'
Write-Output "::error title=$Title::$msg"
