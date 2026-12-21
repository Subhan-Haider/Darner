# Verify the actual sampler control law without imposing artificial memory pressure.
$ErrorActionPreference = "Stop"
$script = Join-Path $PSScriptRoot "darner_sample.ps1"
$file = Join-Path ([IO.Path]::GetTempPath()) ("darner-sample-" + [guid]::NewGuid() + ".csv")
try {
    . $script -Samples 1 -ProcessId $PID -OutputFile $file
    $sample = Import-Csv -LiteralPath $file
    if ($sample.PSObject.Properties.Name.Count -ne 14 -or !$sample.utc -or !$sample.private_mb) {
        throw 'Missing process sample'
    }
    $state = 'normal'
    foreach ($case in @(@(950, 75, 'high'), @(1300, 83, 'high'), @(2048, 84, 'normal'),
                         @(2048, 91, 'high'), @(2048, 86, 'high'), @(2048, 80, 'normal'),
                         @($null, $null, 'unknown'))) {
        $state = Next-Pressure $state $case[0] $case[1]
        if ($state -ne $case[2]) { throw "Unexpected pressure state $state" }
    }
    Write-Output 'Process capture and pressure transitions passed'
} finally {
    if (Test-Path -LiteralPath $file) { Remove-Item -LiteralPath $file }
}
