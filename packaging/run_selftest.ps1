# Roda o autoteste do programa com limite de tempo e mostra o relatório.
# Antes, um erro na abertura mostrava uma janela que ninguém fechava e o passo
# ficava parado até o job estourar o tempo (0.13.10, teste da atualização).
param([string]$Exe, [string]$Report, [string]$Title, [int]$TimeoutS = 600)
Remove-Item $Report -ErrorAction SilentlyContinue
$p = Start-Process -FilePath $Exe -ArgumentList '--selftest', $Report -PassThru
$null = $p.Handle   # sem isso o ExitCode pode vir vazio
if (-not $p.WaitForExit($TimeoutS * 1000)) {
    Get-Process R6Rounds -ErrorAction SilentlyContinue | Stop-Process -Force
    $log = Join-Path $env:APPDATA 'R6 Rounds\erro.txt'
    if (Test-Path $log) { Get-Content $log }
    Write-Output "::error title=$Title::o autoteste não terminou em $TimeoutS s"
    exit 1
}
if (Test-Path $Report) { Get-Content $Report }
if ($p.ExitCode -ne 0) {
    ./packaging/ci_error.ps1 $Title $Report
    exit 1
}
exit 0   # deixa o $LASTEXITCODE de quem chamou em 0
