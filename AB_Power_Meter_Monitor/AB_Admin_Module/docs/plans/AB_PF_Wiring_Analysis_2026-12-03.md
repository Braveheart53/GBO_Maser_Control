---
title: Negative power factor and CT wiring - 10.16.130.51 and .54
version: 0.0.1
date: 2026-12-03
author: William W. Wallace (NRAO/GBO), with Claude
sources: 1403-IN001A-US-P Table 4.5 / Fig. 4.3; websnap 2026-12-03 17:23 (pages 2 and 3)
supersedes: the ".54 reversed CT polarity" remark in plan v0.0.4 section 0C (that remark was WRONG)
---

# Negative power factor and CT wiring - .51 GBT and .54 Main Site Feeder

## 1. What the manual says

The Powermonitor II signs the power factor to show **lead or lag, not the direction of power flow** [1, Table 4.5]:

> "True Power Factor ... this value is signed to show lead (+) or lag (-)."

Figure 4.3 [1, p. 4-12] defines the four quadrants:

| Quadrant | kW | kVAR | Load | PF sign shown by the meter |
|---|---|---|---|---|
| I | + (import) | + | lagging (inductive) | **−** |
| II | − (export) | + | leading | + |
| III | − (export) | − | lagging | **−** |
| IV | + (import) | − | leading (capacitive) | + |

From the table, the sign can be written directly:

$$
\operatorname{sign}(\mathrm{PF}) = -\operatorname{sign}(P\,Q),\qquad
|\mathrm{PF}| = \frac{|P|}{S} = \frac{|P|}{\sqrt{P^{2}+Q^{2}}}\ \ (\text{fundamental, displacement})
$$

**A negative PF is therefore the normal reading for an inductive load that is drawing power.** The direction of power flow is carried by the sign of **kW**:

* a CT with reversed polarity makes that phase's kW and kVAR negative (quadrant III);
* its PF sign stays negative, because the product $P\,Q$ is still positive.

Distortion PF is unsigned, 0-100 % [1].

## 2. 10.16.130.54 Main Site Feeder: normal

| Phase | P (kW) | Q (kvar) | $\varphi=\operatorname{atan2}(Q,P)$ | Quadrant | PF |
|---|---|---|---|---|---|
| L1 | 94.3 | 62.4 | 33.5° | I | 0.834 lagging (−83.4 %) |
| L2 | 111.6 | 60.0 | 28.3° | I | 0.881 lagging (−88.1 %) |
| L3 | 100.2 | 44.3 | 23.9° | I | 0.915 lagging (−91.5 %) |

* All three phases import power and are lagging.
* The current sequence is positive (current unbalance 9.5 %).
* The negative PF (total −86.3 %) is the meter's sign convention for a **0.86 lagging load**. **No wiring fault is indicated.**
* My remark in plan v0.0.4 about "reversed CT polarity on all three phases" was wrong. It is corrected in plan v0.0.5.

## 3. 10.16.130.51 GBT: the L3 CT looks reversed

| Phase | P (kW) | Q (kvar) | $\varphi$ | Quadrant | \|PF\| |
|---|---|---|---|---|---|
| L1 | 28.0 | 130.7 | 77.9° | I | 0.209 |
| L2 | 52.6 | 120.5 | 66.4° | I | 0.400 |
| **L3** | **−31.1** | **−101.6** | **−107.0°** | **III** | 0.293 |

L3 alone sits in quadrant III. Taken at face value, that means power is flowing *out* on one phase while the other two import.

**Sequence check.** To test this, I rebuilt the current phasors from the measured magnitudes and the per-phase angles. The model is $I_k = |I_k|\,\angle(\theta_{V,k}-\varphi_k)$ with $\theta_V = 0°, -120°, +120°$. The sequence components then follow with $a = e^{j2\pi/3}$:

$$
I_{+} = \tfrac13\left|I_1 + a I_2 + a^{2} I_3\right|,\qquad
I_{-} = \tfrac13\left|I_1 + a^{2} I_2 + a I_3\right|
$$

| Case | $I_{+}$ | $I_{-}$ | Unbalance $I_-/I_+$ |
|---|---|---|---|
| Meter (web page 2) | 20.7 A | 34.7 A | 167 % |
| Reconstructed as measured | 20.8 A | 28.4 A | 137 % |
| Reconstructed with the **L3 current inverted** | **48.9 A** | **0.4 A** | **1 %** |

Inverting only L3 turns a wildly unbalanced, mostly negative-sequence current set into an almost perfectly balanced positive-sequence one. In an ideal balanced system, reversing one CT gives $|I_-|/|I_+| = 2$ (200 %). The measured 167 % with unequal phase currents fits that case.

**Conclusion:** the L3 CT on .51 is almost certainly reversed. Its secondary leads are swapped at the CT or at the meter's I3 terminals, or the CT is mounted backwards. An electrician should check this; nothing in the meter configuration can fix it. Until it is corrected:

* L3 kW and kVAR on .51 have the wrong sign;
* the total kW reads **49.5 kW instead of about 111.7 kW**;
* the totals for kVAR, PF, energy and demand are wrong;
* the current unbalance and sequence values are wrong.

With L3 corrected, all phases are lagging with $\varphi$ between 66° and 78°. The total is about 111.7 kW and 352.8 kvar, which is **PF 0.30 lagging**. That is low for a feeder. It may be real, for example lightly loaded transformers or idle drives, but it should be re-checked once the CT is fixed.

## 4. For the software team (Grafana unchanged)

* Negative True or Displacement PF means **lagging**; positive means **leading**. Use the sign of kW for the direction of power.
* A dashboard note, or a future derived metric such as |PF| with a lead/lag label, can make this clearer. The Grafana JSON is not changed by this work.

## 5. Staged for Phase 1: a read-only `wiring` check in the admin module

* For each meter, `wiring` will read F14 and F15 over CSP, read-only, and compute:
  * the per-phase quadrant and $\varphi$;
  * the reconstructed $I_+$ and $I_-$;
  * the "single CT inverted" test for each phase;
  * phase rotation;
  * the PT/CT ratio plausibility.
* It flags:
  * any phase in quadrant II or III while the others are in I or IV;
  * current unbalance above 50 % when the voltage unbalance is below 2 %;
  * per-phase PF disagreeing with the total.
* The output is a table plus JSON, and it is included in `inventory`.

## References

| # | Reference (IEEE) |
|---|---|
| [1] | Rockwell Automation, *Bulletin 1403 Powermonitor II Instruction Sheet*, Publ. 1403-IN001A-US-P, Table 4.5 and Fig. 4.3, pp. 4-12 - 4-13. Local copy: `PowerMeter_Manuals\abb_1403-in001_-en-p.pdf`. |
| [2] | Rockwell Automation, *Bulletin 1403 Ethernet Communications Card Installation Instructions*, Publ. 1403-IN005A-EN-P, Jun. 2000, Tables B.8-B.9 (PF range −100 … +100). [Online]. Available: https://literature.rockwellautomation.com/idc/groups/literature/documents/in/1403-in005_-en-p.pdf |
| [3] | C. L. Fortescue, "Method of symmetrical co-ordinates applied to the solution of polyphase networks," *Trans. AIEE*, vol. 37, no. 2, pp. 1027-1140, 1918, doi: 10.1109/T-AIEE.1918.4765570. [Online]. Available: https://zenodo.org/records/1557391 |
