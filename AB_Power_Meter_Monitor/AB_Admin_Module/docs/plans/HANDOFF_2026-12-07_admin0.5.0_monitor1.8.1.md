---
title: HANDOFF 2026-12-07 - admin 0.5.0 / monitor 1.8.1 (then 0.6.0 / 1.9.0 tool tips)
date: 2026-12-07
bundle_A: AB_Power_Meter_Monitor_1.8.1_admin_0.5.0_2026-12-07.7z
bundle_B: AB_Power_Meter_Monitor_1.9.0_admin_0.6.0_2026-12-07.7z (pop-up help everywhere)
location: C:\Users\wwallace\Claude\Projects\AB Power Meter Monitor\
---

# Handoff 2026-12-07

## Findings from the 2026-12-04/06 real-meter data
1. **Element numbering.** The site 1403-NENET cards (FRN 202) count offsets from 1.
   - Offset *p* returns manual element *p*; offset 0 is clamped to element 1.
   - So element base 0 is correct.
   - Whole-table reads worked under either base.
2. **False "wrong password".** With base 1, the N30 status read returned elements 35-36.
   - Those are the GP status bits (0x0002 snapshot buffer full; 0x0003 with capture ready) and the block id.
   - That pair is where "[2,0]", "[3,0]" and "[2,22]" came from. The password was right.
   - Block id = table size: 22 = N13, 9 = N22.
3. **.51 clock set worked.** The CLI write reported SET FAILED, but the time was set.
   - Residual skew after the set: -1.1 s to -1.56 s.
4. **Waveform type 0, first captures.**
   - 2592 points per channel, 184.92 points/cycle, about 11.09 kHz, 14 cycles.
   - V-I angle from the waveforms: .54 35.3 deg, .51 86.1 deg. Matches F15 (34.4 / 83.6), so ChA = V1 and ChB = I1.
   - V rms is about 2 % below F14. New captures print the RMS ratio for checking.
5. **Min/Max.** First parameter 80 with 10 records was rejected: N22 parameter 2, the range runs past parameter 84. Now clamped.
   - The user's 2026-12-06 Logs screenshots show the EVENT log (records OK).
   - The Min/Max 80 x 1 test is still open.
6. **verify_map.** Static rows are the same.
   - Energy counters show "truncated": N16 holds whole kWh, the web shows a fraction.
   - Fiber Loop Back: web 64 vs table -3, now "known".
   - Real-time pages move 10-30 % between the two reads.
7. **Inventory "partial".** A web source failed (the index page with the MAC timed out); the table values are fine.

## Decisions (user)
- .54 clock: do NOT set yet. Use `meter-settings --ips 10.16.130.54 --clock-sync off`.
- Per-meter passwords: an option, default one password for all.
- Time axis for waveforms: capture / local ISO 8601 / UTC, selected from a menu.
- Pop-up descriptions on every GUI element: done AFTER all other updates, as a new version (0.6.0 / 1.9.0).

## Next tests for the user (superseded: see AB_Next_Steps_and_Tests_2026-12-07.md, bundle 1.9.1 / 0.6.0)
1. `ab_admin_cli.py probe --ip 10.16.130.51` (and .54).
   - Expect "element base 0 measured ... saved".
2. `ab_admin_cli.py meter-settings --ips 10.16.130.54 --clock-sync off`
3. `ab_admin_cli.py --tier 1 wave --ips 10.16.130.51,10.16.130.54 --channels all --out w.vszh5 --time-axis local --execute`
   - Send back: w.vszh5 and the console output (RMS ratios, fs).
4. `ab_admin_cli.py --tier 1 clocksync --ips 10.16.130.51 --execute`
   - Note the suggested trim, then run `meter-settings --clock-trim`.
5. GUI Logs: Min/Max, first parameter 80, records 10 (now clamped to 5).
6. GUI Tables: harmonics "Select channel + read F23-F28 (T1)".
7. Weekend: monitor `--data-source shadow`; send back logs/shadow_*.csv.

## Open items
- Waveform voltage scale: about 2 % low. Decide after the RMS ratios from new captures.
- .51 N29 stamp invalid; .51 RTC battery check.
- .51 L3 CT reversal (electrician).
- Firmware update (answered 2026-12-07):
  - Neither 1403-IN001A, 1403-IN005A nor the V3.xx release note (1403-RN001B, April 2001) describes a field or network firmware update for the 1403-MM master module or the 1403-NENET card.
  - The CSP/PCCC data-table interface has no download function, so these tools cannot update firmware, and that is by design.
  - .51 runs FRN 304 (V3.04) and .54 runs FRN 306 (V3.06), so both already have the V3.xx features (oscillograph types, snapshot logs, quadrant PF setpoints).
  - Ask Rockwell (PCDC / TechConnect) whether newer firmware exists and how it is installed. Expect a module exchange rather than a download.
