---
title: vszh5_writer version check and registry entry 0.0.33
date: 2026-12-07
result: master 0.0.33 = master 0.0.32 (RFI Evaluator) + VeuszAppender.rename(); the AB-only "0.0.20" is withdrawn
---

# vszh5_writer - version check, 2026-12-07

## Why
- Monitor 1.9.1 shipped a writer numbered **0.0.20**, built from the monitor's own 0.0.19 copy plus `rename()`.
- The master line already has a **0.0.20**: date-axis images, which joined the two 0.0.18 releases and the AB monitor's 0.0.19.
- So the AB build reused a taken number, and it is withdrawn.

## Copies found (Bracca; read only)

| Version | Where (Bracca) | Date | Notes |
|---|---|---|---|
| **0.0.32** | `GitHub\PowerLineRFI\rfi_evaluator\vszh5_writer.py`; `Claude\Projects\GBO_Power_RFI\PowerLineRFI\rfi_evaluator\vszh5_writer.py`; `Claude\Projects\AB Power Meter Monitor\AB_Admin_Module\vszh5_writer.py` | 2026-11-18 | Highest version found. SHA-256 `121c720b408f7538...`; all three copies are identical. |
| 0.0.31 | `GitHub\FitsAutoPlot\vszh5_writer.py`; `Claude\Projects\GBO_PostProcessing\FitsAutoPlot\vszh5_writer.py`; `rfi_evaluator\tests\vszh5_writer_0031.py` | 2026-11-17 | FitsAutoPlot suite 0.4.5 |
| 0.0.30 / 0.0.29 | `GitHub\FitsAutoPlot\docs\writer_0.0.30\`, `docs\writer_0.0.31\` | 2026-11-16 | Kept as references |
| 0.0.29 | `Claude\Projects\Maser Analysis\mhm2010_t4_workbench_v0.3.0`, `v0.3.1`; GitHub GBO_Maser_Control | 2026-11 | MHM2010 workbench |
| 0.0.27 / 0.0.24 | Maser workbench 0.2.3 / 0.2.0-0.2.2 | 2026-11 | Older |
| 0.0.19 | `AB_Power_Meter_Monitor_1.7.0\vszh5_writer.py` (GitHub 09b6c3c) | 2026-10-26 | AB monitor up to 1.9.0. The master lineage joined it in 0.0.20. |
| 0.0.13 | `Claude\Projects\EMF Envelope FFT\v0.0.4` | 2026-10 | Older |
| ~~0.0.20 (AB)~~ | Bundle `..._1.9.1_admin_0.6.0_...7z` only | 2026-12-07 | **Withdrawn**: number collision |

Searched with nothing found:
- `GitHub\Veusz_Plugins` (no writer in it).
- `Downloads`.
- `Claude_Sandbox`.
- The other `Claude\Projects` folders: GBT, QuickSyn, GBO_Docs, Veusz Integration.

Not reachable from this session:
- The computer **wallerlapacer**. It is not linked; only Bracca is.
- The RF project's own `claude/vszh5_writer.py` and `claude/vszh5-writer-registry.md`. That is another Claude project.

**Check those two places for a version above 0.0.32.** If one exists, 0.0.33 must be renumbered: tell me the number and I will rebase.

## Check wallerlapacer (run there, PowerShell, read only)
This session can reach only Bracca: wallerlapacer is not linked, and no Claude session is running there. On wallerlapacer, run:

```powershell
Get-ChildItem -Path $env:USERPROFILE -Recurse -Filter "vszh5_writer*.py" -ErrorAction SilentlyContinue |
  ForEach-Object {
    $m = Select-String -Path $_.FullName -Pattern '^__version__ = "([0-9.]+)"' | Select-Object -First 1
    "{0}`t{1}`t{2}" -f $m.Matches[0].Groups[1].Value, $_.LastWriteTime.ToString("yyyy-MM-dd"), $_.FullName
  } | Sort-Object
```

The command searches every folder under your profile, including the synced OneDrive folders. If it lists anything **above 0.0.32**, send me the list and that file. The rename() addition will then be renumbered on top of it.

## Release 0.0.33
- Built on master 0.0.32 (SHA-256 `121c720b408f7538...`).
- Adds `VeuszAppender.rename(old, new)`. It moves the HDF5 member, rewrites `vsz_name` and the tag lists, and copies no data.
- Additions only: the same calls write the same document as 0.0.32.
- SHA-256 of 0.0.33: see `SHA256SUMS.txt` in the bundle; it starts with `756b1b44c4389932`.
- Used by:
  - AB Power Meter Monitor **1.9.2**, which now ships the master writer instead of its own 0.0.19 line.
  - AB Admin **0.6.1**.

## Registry entry to paste into the RF project's `vszh5-writer-registry.md`

```
0.0.33  2026-12-07  AB Power Meter Monitor 1.9.2 / AB Admin 0.6.1 (AB power-meter chat).
                    Base: master 0.0.32 (121c720b408f7538...). NEW VeuszAppender.rename(old, new)
                    (in-place dataset rename: HDF5 move, vsz_name, tag lists). Additions only.
                    Note: an AB-only "0.0.20" (0.0.19 + rename) shipped in the AB bundle
                    1.9.1/0.6.0 of 2026-12-07 and is withdrawn (number already used by master 0.0.20).
```
