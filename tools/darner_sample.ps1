# Read-only system counters. See docs/darner-sampler.md for units and limitations.
[CmdletBinding()]
param(
    [ValidateRange(1, 2147483647)][int]$ProcessId,
    [ValidateRange(1, 86400)][int]$Samples = 60,
    [string]$OutputFile = ("darner-{0}.csv" -f [DateTime]::UtcNow.ToString("yyyyMMdd-HHmmss-fff"))
)

$ErrorActionPreference = 'Stop'
function Open-Counter($category, $name, $instance = '') {
    $counter = $null
    try {
        $counter = [Diagnostics.PerformanceCounter]::new($category, $name, $instance, $true)
        $null = $counter.NextValue()
        return $counter
    } catch {
        if ($counter) { $counter.Dispose() }
        Write-Warning "Counter unavailable: $category / $name"
    }
}
function Read-Counter($counter) {
    if ($null -ne $counter) {
        try { return [double]$counter.NextValue() } catch { return $null }
    }
}
function Next-Pressure($previous, $available, $commit) {
    if (($null -ne $available -and $available -lt 1024) -or $commit -ge 90) { return 'high' }
    if ($null -eq $available -or $null -eq $commit) { return 'unknown' }
    if ($previous -eq 'high' -and ($available -lt 1536 -or $commit -ge 85)) { return 'high' }
    return 'normal'
}
function Start-GpuProbe($path) {
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName = $path
    $start.Arguments = '--id=0 --query-gpu=utilization.gpu,memory.used,temperature.gpu --format=csv,noheader,nounits'
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    try { return [Diagnostics.Process]::Start($start) } catch { return $null }
}
function Format-Cell($value) {
    if ($null -eq $value) { return '' }
    return $value.ToString('0.##', [Globalization.CultureInfo]::InvariantCulture)
}
$target = if ($ProcessId) { Get-Process -Id $ProcessId } else { Get-Process -Name darner -ErrorAction SilentlyContinue }
if (@($target).Count -gt 1) { throw 'Multiple processes found. Specify -ProcessId.' }
if (!$target) { Write-Warning 'No Darner process found. Recording system counters only.' }
$file = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputFile)
$stream = [IO.File]::Open($file, 'CreateNew', 'Write', 'Read')
$gpu = $null
$counters = @{}
try {
    $writer = [IO.StreamWriter]::new($stream, [Text.UTF8Encoding]::new($false))
    $writer.AutoFlush = $true
    $writer.WriteLine('utc,cpu_pct,process_cpu_pct,available_mb,commit_pct,private_mb,working_set_mb,pages_input_sec,disk_read_mb_s,gpu_pct,vram_mb,gpu_temp_c,cpu_temp_c,pressure')
    $counters.cpu = Open-Counter 'Processor' '% Processor Time' '_Total'
    $counters.ram = Open-Counter 'Memory' 'Available MBytes'
    $counters.commit = Open-Counter 'Memory' '% Committed Bytes In Use'
    $counters.pages = Open-Counter 'Memory' 'Pages Input/sec'
    $counters.disk = Open-Counter 'PhysicalDisk' 'Disk Read Bytes/sec' '_Total'
    $smi = Join-Path $env:SystemRoot 'System32\nvidia-smi.exe'
    $supported = Test-Path -LiteralPath $smi -PathType Leaf
    $pressure = 'normal'
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $previous = 0.0
    $nextProbe = 0.0
    if ($target) { $lastCpu = $target.TotalProcessorTime.TotalSeconds }
    for ($i = 0; $i -lt $Samples; $i++) {
        $slow = $pressure -ne 'normal'
        if ($supported -and $clock.Elapsed.TotalSeconds -ge $nextProbe) {
            $gpu = Start-GpuProbe $smi
            $supported = $null -ne $gpu
            $nextProbe = $clock.Elapsed.TotalSeconds + $(if ($slow) { 10 } else { 5 })
        }
        Start-Sleep -Seconds $(if ($slow) { 3 } else { 1 })
        $utc = [DateTime]::UtcNow.ToString('o')
        if ($target) {
            $target.Refresh()
            if ($target.HasExited) { break }
            $now = $clock.Elapsed.TotalSeconds
            $cpu = $target.TotalProcessorTime.TotalSeconds
            $pct = 100 * ($cpu - $lastCpu) / (($now - $previous) * [Environment]::ProcessorCount)
            $previous = $now
            $lastCpu = $cpu
            $privateMb = $target.PrivateMemorySize64 / 1MB
            $working = $target.WorkingSet64 / 1MB
        }
        $ram = Read-Counter $counters.ram
        $commit = Read-Counter $counters.commit
        $pressure = Next-Pressure $pressure $ram $commit
        $disk = Read-Counter $counters.disk
        if ($null -ne $disk) { $disk /= 1MB }
        $values = @((Read-Counter $counters.cpu), $pct, $ram, $commit, $privateMb, $working,
                    (Read-Counter $counters.pages), $disk)
        $cells = foreach ($value in $values) { Format-Cell $value }
        $sensors = @('', '', '')
        if ($gpu) {
            if (!$gpu.HasExited) { $gpu.Kill(); $supported = $false }
            elseif ($gpu.ExitCode -eq 0) {
                $fields = $gpu.StandardOutput.ReadToEnd().Trim() -split ',\s*'
                for ($j=0; $j -lt 3; $j++) {
                    if ($fields[$j] -match '^\d+(\.\d+)?$') { $sensors[$j] = $fields[$j] }
                }
            } else { $supported = $false }
            $gpu.Dispose()
            $gpu = $null
        }
        $writer.WriteLine((@($utc) + $cells + $sensors + @('', $pressure)) -join ',')
    }
} finally {
    if ($gpu) { $gpu.Dispose() }
    foreach ($c in $counters.Values) { if ($c) { $c.Dispose() } }
    if ($writer) { $writer.Dispose() }
    $stream.Dispose()
}
Write-Output $file
