# Arrete l'ancien DataHub reste ouvert, pour que le nouveau prenne sa place. Lance par demarrer.cmd.
# Un autre programme qui utilise les memes ports n'est jamais arrete : son nom est affiche.
$dossier = $PSScriptRoot

function Get-Occupants {
    Get-NetTCPConnection -LocalPort 8000, 4200 -State Listen -ErrorAction SilentlyContinue | Select-Object -Property LocalPort, OwningProcess -Unique
}

foreach ($o in @(Get-Occupants)) {
    $p = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $($o.OwningProcess)" -ErrorAction SilentlyContinue
    if (-not $p) { continue }
    $commande = "$($p.CommandLine)"
    $serveur = $p.Name -like 'python*' -and $commande -match '-m app\s*$'
    $interface = $p.Name -like 'node*' -and $commande.ToLower().Contains($dossier.ToLower())
    if ($serveur -or $interface) {
        Stop-Process -Id $o.OwningProcess -Force -ErrorAction SilentlyContinue
        Write-Host 'Ancien DataHub ferme.'
    } else {
        Write-Host "Le programme $($p.Name) utilise deja le port $($o.LocalPort), dont DataHub a besoin. Fermez-le, puis relancez demarrer.cmd."
        exit 1
    }
}

# Windows libere les ports avec un leger retard.
foreach ($essai in 1..10) {
    if (-not @(Get-Occupants).Count) { exit 0 }
    Start-Sleep -Milliseconds 500
}
Write-Host 'Un ancien DataHub ne se ferme pas. Redemarrez l''ordinateur, puis relancez demarrer.cmd.'
exit 1
