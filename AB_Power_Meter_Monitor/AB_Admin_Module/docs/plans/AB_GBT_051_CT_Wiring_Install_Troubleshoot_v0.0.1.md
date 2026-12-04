---
title: GBT meter 10.16.130.51 - CT wiring, installation reference and troubleshooting
version: 0.0.1
date: 2026-12-03
author: William W. Wallace (NRAO/GBO), with Claude
companion: AB_PF_Wiring_Analysis_2026-12-03.md (the measurements and the sequence check)
manuals: PowerMeter_Manuals\abb_1403-in001_-en-p.pdf (1403-IN001A-US-P), abb_1403-in005_-en-p.pdf (1403-IN005A-EN-P)
---

# GBT meter (10.16.130.51): CT wiring, installation and troubleshooting

> **Safety first.** Work on CT and PT secondaries must be done by qualified electrical staff following the site's lockout and electrical-safety procedures (NFPA 70E in the US).
>
> **Never open a CT secondary while primary current flows.** The open secondary develops a hazardous voltage and can destroy the CT [1, pp. 2-3, 3-3].

## 1. Where the manuals cover this (page map)

"Manual page" is the number printed on the page. "PDF page" is the page number in the local PDF viewer.

### 1403-IN001A-US-P - Powermonitor II Instruction Sheet (`abb_1403-in001_-en-p.pdf`)

| Manual page | PDF page | Content | Why it matters for .51 |
|---|---|---|---|
| 1-2 | 10 | **Quick Start - minimum configuration**:<br>(1) PT/CT ratios to match the system;<br>(2) Voltage Mode chosen from wiring diagrams Fig. 2.2 - 2.13;<br>the note on a PT secondary > 137 V for high-voltage mode. | Confirms the three settings that must agree with the wiring. On .51: Wye, 2400:120 and 200:5 all agree. |
| 2-2 | 14 | **Fig. 2.1 terminal layout**: V1, V2, V3, N; I1+/I1- … I4+/I4-. Chassis bonding; wire sizes and torques (App. C). | Identifies the **I3+ / I3- terminals**, where the reversal is corrected. |
| 2-3 | 15 | **PT selection** (instrument-accuracy PTs, minimal phase shift) and **CT selection** (Instrument Class 1 or better, burden matched to the CT VA rating).<br>**ATTENTION:** wire the CTs through a terminal block that can short the CT secondary. | Accuracy requirements, and the reason a shorting/test block must exist before any CT lead is touched. |
| **2-7** | **19** | **Fig. 2.5 - 3-phase 4-wire with PTs Wiring Diagram (Voltage Mode = Wye)**: three PTs, fused primaries, grounded secondary neutral to N.<br>Each phase CT goes through the **customer-supplied CT shorting switch or test block** to Ix+ / Ix-, with **the Ix- side grounded** at the block.<br>Note: *"Careful attention must be paid to correct phasing and polarity"*; all grounds go individually to a single point. | **This is the .51 and .54 configuration.** The CT polarity mark (dot, H1 on the primary, X1 on the secondary) must face the line, and **X1 must land on I3+**. |
| 2-6 | 18 | Fig. 2.4 - 3-phase 4-wire Wye **direct** connection | For comparison only (no PTs). |
| 3-2 | 34 | Battery replacement, step 5: *"A command should be issued to reset the real time clock and clear the battery usage counter"* | Relevant to the **.51 clock (2022-12-30)**. Check the battery; a `set_time` follows (admin, Phase 1). |
| 3-3 | 35 | **Field Service Considerations**: provide a **CT shorting block** so the meter's current inputs can be disconnected without opening the CTs; route the wiring for easy access. ATTENTION about open CTs. | Required provision for the repair. |
| 4-6 | 42 | **Voltage Mode** 0 Demo, 1 Single Phase, 2 Open Delta, 3 Delta, **4 Wye**; PT and CT primary/secondary definitions; the high-voltage note. | .51 reads Voltage Mode 4 = Wye: correct for Fig. 2.5. |
| 4-11 | 47 | **Table 4.4**: Phase Rotation (None / ABC / ACB); definitions of positive/negative sequence V and I; voltage and current **unbalance = negative / positive sequence**. | The meaning of the 167 % current unbalance. |
| **4-12 - 4-13** | **48 - 49** | **Fig. 4.3 Power Metering (four quadrants)** and **Table 4.5**: P and Q per phase are **signed to show direction**; True and Displacement PF are **signed lead (+) / lag (−)**; Distortion PF is unsigned. | The basis of the diagnosis: **L3 alone in quadrant III** (−kW, −kvar) is the signature of a reversed CT. A negative PF on its own is normal (lagging). |
| 4-19 - 4-21 | 55 - 57 | **Setpoints**: type 4 = *current unbalance*, type 30 = *phase rotation* (equal / not-equal setpoints). | These can raise an alarm or event-log entry if the wiring goes wrong again. Writing them is a later T2 admin step. |

### 1403-IN005A-EN-P - Ethernet Communications Card (`abb_1403-in005_-en-p.pdf`)

| Manual page | PDF page | Content | Why it matters |
|---|---|---|---|
| B-9 - B-10 | 23 - 24 | **Table B.8 Voltage/Current data (F14)**: currents, voltages, positive/negative sequence, unbalance; element 27 **Phase Rotation 0 = none, 1 = ABC, 2 = ACB**. | The source of the sequence values the admin tool reads. Both meters report **2 = ACB**. |
| B-11 | 25 | **Table B.9 Real-Time Power data (F15)**: per-phase W, var, VA, True, Displacement and Distortion PF. | The per-phase P and Q used for the quadrant test. |

**There is no dedicated wiring-troubleshooting chapter in either manual.** Their guidance consists of:

* the wiring diagram (Fig. 2.5) and its polarity note;
* the shorting-block warnings;
* the sign conventions of Fig. 4.3 / Table 4.5.

The procedure in sections 3-5 below applies those pages together with standard instrument-transformer practice (polarity marks per IEEE C57.13 [3]).

## 2. How a correct installation looks (Fig. 2.5, p. 2-7)

### Voltage path

* L1, L2 and L3 are fused into three PT primaries.
* The **PT secondaries feed V1, V2 and V3**, and the **secondary common (neutral) goes to N and is grounded**.
* The configuration is **Voltage Mode = 4 (Wye)** with PT primary : secondary = 2400 : 120.
  * The page-0 float is 2399.999756; the N11 integer reads 2399.
  * The secondary is 120 V, so it is at or below the 137 V threshold [1, pp. 1-2, 4-6].

### Current path, one CT per phase plus the neutral (I4)

1. The **polarity mark H1** of each CT primary (the dot in Fig. 2.5) faces the **source (line)** side.
2. The secondary **X1** (dot) goes through the **shorting/test block** to **Ix+**, and **X2** goes to **Ix−**.
3. The **Ix− side is grounded once**, at the shorting block. Fig. 2.5 shows one ground per CT circuit, taken individually to the single-point chassis ground.
4. **Phasing:** the CT on conductor L*k* must feed I*k*, the same phase as the PT that feeds V*k*.

### Result for a load drawing power

Every phase lies in **quadrant I** (+kW, +kvar, PF shown negative = lagging) or in quadrant IV if it is leading. All three phases show similar angles, and the current unbalance is low.

**.54 shows exactly this pattern.**

## 3. What is wrong on .51, and why the readings look the way they do

On .51, L1 and L2 sit in quadrant I (φ = 78° and 66°), but **L3 sits in quadrant III**: −31.1 kW and −101.6 kvar, φ = −107°, which is 73° + 180°.

A **reversed CT** turns its current phasor through 180°. That is the only change needed to move one phase from quadrant I to quadrant III while the other two stay put.

### Derivation: one reversed CT in a balanced load

Write $a = e^{j120^\circ}$. Let the phase currents be $I_1 = I\angle{-\varphi}$, $I_2 = a^2 I_1$, $I_3 = a I_1$, so $I_+ = I$ and $I_- = 0$.

If the L3 CT is reversed, the meter sees $I_3' = -I_3$. Then:

$$
\begin{aligned}
I_+ &= \tfrac13\,\bigl|I_1 + aI_2 + a^2 I_3'\bigr| = \tfrac13\,\bigl|I_1 + I_1 - I_1\bigr| = \tfrac{I}{3},\\
I_- &= \tfrac13\,\bigl|I_1 + a^2 I_2 + a I_3'\bigr| = \tfrac13\,\bigl|I_1\,(1 + a - a^{2})\bigr| = \tfrac13\,\bigl|1 + j\sqrt3\bigr|\,I = \tfrac{2I}{3},\\
\frac{I_-}{I_+} &= 2 \;(200\,\%),\qquad P_{\text{measured}} = P_1 + P_2 - P_3 = \tfrac13\,P_{\text{true}} .
\end{aligned}
$$

### Comparison with .51

* The meter reports **167 % current unbalance**. Close to 200 %; the three currents differ (53 / 52 / 42 A).
* The meter reports **49.5 kW total** against about **111.7 kW** once L3's sign is corrected, a factor of 0.44. The theoretical factor is 1/3 for a balanced load.
* Re-computing with the L3 current inverted gives $I_-/I_+ \approx 1\,\%$ (companion document, section 3).

### Other possible causes, and why they fit worse

| Possible cause | What it would show | Fits .51? |
|---|---|---|
| L3 CT secondary leads swapped (X1 on I3−, X2 on I3+), at the CT, the shorting block or the meter | L3 in quadrant III, about 200 % unbalance | **Yes** |
| L3 CT mounted backwards (H1 facing the load) | Same as above | **Yes** (indistinguishable from the meter) |
| L3 CT on the wrong phase (for example, on L1 or L2) | L3 shifted by ±120°, not 180°; quadrant II or IV is likely | No |
| V3 PT secondary reversed | V3 shifted by 180°, so the voltage negative sequence becomes large | No: voltage unbalance is 0.76 % |
| Real export (generation) on L3 only | Physically implausible on a feeder phase | No |

## 4. Troubleshooting procedure for the electrician (in this order)

**A. Desk checks** (read-only; no site work):

1. **Settings.** Confirm Voltage Mode = 4 (Wye), PT 2400 : 120 and CT 200 : 5 on .51 against the drawings [1, pp. 1-2, 4-6; Fig. 2.5]. *Already confirmed by `inventory`.*
2. **Quadrants and sequence.** Read F14 and F15 [2, Tables B.8, B.9]. Expect L3 in quadrant III, current unbalance well above 50 %, and voltage unbalance below 2 %. *Confirmed by the websnap. Admin 0.1.0 will automate this as `wiring`.*
3. **Phase rotation.** Both meters read **ACB (2)**. Compare with the site single-line diagram. This does not cause the .51 power error, but if the site standard is ABC it points to a V2/V3 labelling swap. Record it.

**B. Field verification** (qualified staff; the meter stays energised; nothing is disconnected):

4. At the CT test block or shorting switch, inspect the **I3 pair**:
   * The conductor from **CT X1 (polarity)** must land on **I3+**; X2 must land on I3−.
   * Look for crossed leads or a re-terminated block.
   * Check that **exactly one ground** is on the I3− side (Fig. 2.5).
5. Check the **CT physical orientation** on the L3 primary conductor: the H1 / polarity dot must face the source.
6. *Optional, non-invasive:* use a clamp-on phase-angle meter or a power-quality analyser on V3 and the L3 primary (or the I3 secondary loop). Compare the angle with L1 and L2.
   * **Expected on .51:** L3 differs from the others by about 180°.

**C. Correction** (qualified staff, site lockout procedure):

7. **Short the L3 CT secondary at the shorting switch or test block first.**
8. Swap the **I3+ and I3−** leads on the *meter side* of the shorting block.
   * If the CT itself is mounted backwards, re-terminate X1/X2 at the CT instead.
   * Never open the CT circuit while it is unshorted.
9. Remove the short and confirm that the meter reads current on L3.

**D. Verification after the fix** (read-only; the admin tool or the web pages):

10. **L3 kW and kvar are positive.** All three phases are in the same quadrant, with similar φ.
11. **Current unbalance is in the single digits** (like .54's 9.5 %), and I− is much smaller than I+.
12. **Total kW is about 2× higher** than before, roughly 110 kW at the earlier loading.
13. **Re-check the PF.** After the fix the expected value is about **0.30 lagging** (φ ≈ 66° - 78°). That is low for a feeder. If it persists, ask whether the GBT load (lightly loaded transformers, idle drives, cable charging) explains it before suspecting another wiring fault.

**E. After the fix** (admin tool, Phase 1; writes are tiered):

14. **Energy and demand registers** on .51 accumulated with L3 inverted.
    * kWh-F and kWh-R and the demand peaks are not trustworthy for the period before the fix.
    * Record the values (inventory or backup), then decide whether to clear or preset them. That is a T3 command in the admin tool.
15. Set the clock (`set_time`, local time). Check the **battery and RTC** [1, p. 3-2]: .51 still runs on a 2022 date.
16. *Optional:* program setpoints that **alarm on current unbalance** (type 4) and **phase-rotation change** (type 30) [1, pp. 4-19 - 4-21]. That is a T2 write with snapshot and restore.

## 5. Staged in the code (Phase 1, admin 0.1.0)

A read-only `wiring` command, also run inside `inventory`, implements checks A2 and D10-D12 automatically for every meter, including .50, .52 and .53 once they are connected. It flags:

* any phase in quadrant II or III while the others are in I or IV;
* a current unbalance above 50 % while the voltage unbalance is below 2 %;
* per-phase PFs that disagree with the total.

For each phase it also runs a "single CT inverted" test.

## References

| # | Reference (IEEE) |
|---|---|
| [1] | Rockwell Automation, *Bulletin 1403 Powermonitor II Instruction Sheet*, Publ. 1403-IN001A-US-P: pp. 1-2, 2-2, 2-3, 2-6, 2-7 (Fig. 2.5), 3-2, 3-3, 4-6, 4-11, 4-12 - 4-13 (Fig. 4.3, Table 4.5), 4-19 - 4-21. Local copy: `PowerMeter_Manuals\abb_1403-in001_-en-p.pdf`. |
| [2] | Rockwell Automation, *Bulletin 1403 Ethernet Communications Card Installation Instructions*, Publ. 1403-IN005A-EN-P, Jun. 2000, Tables B.8 - B.9, pp. B-9 - B-11. [Online]. Available: https://literature.rockwellautomation.com/idc/groups/literature/documents/in/1403-in005_-en-p.pdf |
| [3] | *IEEE Standard Requirements for Instrument Transformers*, IEEE Std C57.13-2016 (polarity marking H1/X1). [Online]. Available: https://standards.ieee.org/standard/c57_13-2016.html |
| [4] | C. L. Fortescue, "Method of symmetrical co-ordinates applied to the solution of polyphase networks," *Trans. AIEE*, vol. 37, no. 2, pp. 1027-1140, 1918, doi: 10.1109/T-AIEE.1918.4765570. [Online]. Available: https://zenodo.org/records/1557391 |
| [5] | NFPA, *NFPA 70E: Standard for Electrical Safety in the Workplace*. [Online]. Available: https://www.nfpa.org/codes-and-standards/nfpa-70e-standard-development/70e |
