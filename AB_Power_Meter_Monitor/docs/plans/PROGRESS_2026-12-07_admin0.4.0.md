# Progress 2026-12-07 - admin 0.4.0 / monitor 1.8.1 (work in progress, resume point)

## Root cause found (2026-12-06 data)
- Site 1403-NENET cards: PCCC offset p returns manual element p; offset 0 is clamped to element 1.
  -> element_base 0 is correct. Whole-table reads (offset 0) worked under either base, which is why most things looked fine.
- With base 1, the N30 write-status read (elements 36-37) returned elements 35-36 = [GP status bits, block id].
  .54 GP bits = 0x0002 (snapshot buffer full), 0x0003 when a capture is ready -> "[2,0]", "[3,0]", "[2,22]".
  So the "wrong password" messages were FALSE; the password was always right.
- The N30 block id is the SIZE of the rejected table: 22 = N13, 9 = N22.

## Waveform (first real captures, type 0)
- 2592 points per channel, 184.9 samples per line cycle (about 11.09 kHz, 14 cycles), NOT 36/cycle.
- V-I angle from the waveforms: .54 35.3 deg (F15 34.4), .51 86.1 deg (F15 83.6), so Ch-A = V1 and Ch-B = I1 are confirmed.
- V1 rms about 2430 V vs F14 about 2475 V (2 % low): check the ratio again with the new contemporaneous F14 cross-check.
- .51 N29 stamp invalid -> fall back to the F14 clock read at the trigger.

## Done so far (cloud workspace /home/claude/AB_Admin_Module)
- [x] registry.py (per-meter settings: element_base, clock_sync, clock_trim_s, name)
- [x] client 0.4.0: base default from registry/0, detect_element_base (N30 offset-5 test), ensure before every write, N30 before/after, block_name(), PasswordBook
- [x] safety 0.4.0: PasswordBook / get_passwords (per meter, AB_ADMIN_PASSWORD_<ip_underscores>)
- [x] CLI: --element-base default None, --per-meter-passwords, probe uses the single-element test, clocksync --trim, meter-settings subcommand
- [x] clocksync 0.4.0: clock_sync flag (.54 excluded), trim, suggested_trim_s
- [x] waveform 0.4.0: fs measured, F14 RMS cross-check, stamp fallback, release only after an accepted trigger, legend dataset names (c001_GBT_V1_V)
- [x] emulator 0.0.5 (real card), tests 54 pass on py3.7

## Still to do
- GUI: per-meter password tick box, waveform tick boxes + panel base, element base "auto", interactive column widths, Qt.py warning, harmonics select + read, min/max clamp
- inventory MAC retry/fallback; "partial" explanation in the GUI tooltip
- monitor 1.8.1: tab names = meter names, legend-style vszh5 names, energy fraction / fiber loop back / verify tolerance
- docs, 7z bundle, commit, project handoff; firmware update research
