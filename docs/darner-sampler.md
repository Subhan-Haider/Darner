# Windows resource sampler

From PowerShell in the repository root, run the script with an unused output filename.

```powershell
& "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -File tools/darner_sample.ps1 -Samples 60 -OutputFile host.csv
```

The script follows one Darner process or samples only the system if none is running. Specify `-ProcessId 1234` for a particular process. The sampler opens an output file exclusively for creation and leaves it readable during capture. Stop with Ctrl+C. No scheduled task is created.

Available memory below 1,024 MiB or system commit at least 90% raises the pressure flag. Once raised, it persists until available memory reaches 1,536 MiB and commit falls below 85%. These thresholds govern only the sampler. Normal sampling waits one second between rows and at least five seconds between GPU launches. High pressure or missing data increases these intervals to three and ten seconds. Row times include query overhead. No memory is purged and no other application's priority or settings change.

The optional NVIDIA query reads device zero through the system copy of nvidia-smi. Only its own probe may be terminated on timeout. Blank cells mean no reading, including CPU temperature, which has no provider here. Counter names may be unavailable on localized Windows systems. Process CPU is normalized across logical processors. Process and system memory use MiB. GPU memory covers the device, not just Darner. Pages input counts pages brought in for hard faults system-wide. File-backed pages can contribute. Disk reads cover all physical disks.

The offline dashboard flags sustained private-memory growth only after five minutes and at least ten samples, using three increasing group medians with at least 512 MiB total growth. Compare equivalent scenes after warm-up and check allocation lifetimes before calling it a leak. The CPU and GPU utilization flags require at least three samples with 80% of them at or above 95%. These are investigative signals.

See [Frame delivery](frame-delivery.md) for capture pairing, limitations and offline reports.
