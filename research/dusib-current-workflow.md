# DUSIB Night Rescue Workflow: Public-System Review

Checked 17 December 2026 against DUSIB's current 2026–27 Winter Action Plan, official shelter pages/reports, and the Rain Basera app listing. This note separates documented facts from product assumptions.

## What the public sources say happens

1. **Intake:** DUSIB's Winter Action Plan says a central control room receives reports 24/7 through a helpline, mobile app and other sources. The published contacts include toll-free 14461, two landlines, WhatsApp and email. The plan describes the Rain Basera app flow: a member of the public photographs and reports a person in need; the app provides GPS location to the control room, which informs rescue teams. The app also supports complaint-status tracking. [Winter Action Plan, 2026–27](https://delhishelterboard.in/main/wp-content/uploads/2026/11/D-636-Winter-Action-Plan-2026-27.pdf) · [DUSIB contact page](https://delhishelterboard.in/main/) · [Rain Basera app listing](https://play.google.com/store/apps/details?id=com.dusib.renbaseranightshelter)
2. **Dispatch:** The plan says 15 SMA/NGO rescue teams operate 10 PM–4 AM during winter. Each team has one vehicle, a driver and two attendants; teams work within the jurisdiction of their respective SMA/NGO. On receiving information from the control room or another source, a team goes to the reported location and takes the person to a nearby shelter or hospital as needed. [Winter Action Plan, 2026–27](https://delhishelterboard.in/main/wp-content/uploads/2026/11/D-636-Winter-Action-Plan-2026-27.pdf)
3. **Shelter arrival:** The same plan says a person may approach any nearby shelter of their choice. On arrival, the caretaker provides a place/cot according to availability. The plan does not describe an advance bed-reservation or caretaker pre-confirmation process. [Winter Action Plan, 2026–27](https://delhishelterboard.in/main/wp-content/uploads/2026/11/D-636-Winter-Action-Plan-2026-27.pdf)
4. **Existing public tools/data:** Rain Basera already advertises nearby shelter search and directions, reporting a person at risk, and tracking complaint status. The public shelter roster includes shelter code, district/name, type, stated/revised capacity, division, cluster, purpose and managing agency. The occupancy report publishes day/night counts by date; on 17 December its latest visible data covered dates through 16 December, although DUSIB labels the report as live. These counts are useful context, but they are not a per-bed, per-family, moment-of-dispatch availability confirmation. [Rain Basera app listing](https://play.google.com/store/apps/details?id=com.dusib.renbaseranightshelter) · [Shelter roster](https://delhishelterboard.in/occupancy-report/index-ag2.php) · [Occupancy report](https://delhishelterboard.in/occupancy-report/index-dt.php)

## What this confirms—and what it does not

**Confirmed:** DUSIB has a control-room-to-rescue-team process during a defined winter-night window; response is constrained by SMA/NGO jurisdiction; cases may need a shelter or hospital; shelter staff decide where a person can stay based on availability; Rain Basera already covers public-side discovery/reporting; public occupancy data is dated and aggregated.

**Not established by the public sources reviewed:** that families or people with access needs are currently being sent to incompatible shelters; that no internal DUSIB/SMA live-capacity or confirmation tool exists; that a coordinator formally reserves beds; which official staff role can authorize an advance hold; or what accessibility/family-specific spaces are currently available in each shelter. The roster's `Purpose` field includes some specialized categories, but does not expose structured live compatible capacity. Treat these as research gaps, not proven operational failures.

## Implications for Aasra

- Position Aasra as a **prototype dispatch-assist/arrival-readiness view for an already-received case**, not as another citizen shelter-finder or replacement for Rain Basera.
- The most directly documented primary operator is the **DUSIB control-room dispatcher**, because the plan explicitly says the control room receives cases and forwards them to rescue teams. A rescue-team coordinator could still be the persona, but that precise role is not established by the public workflow.
- Respect SMA/NGO jurisdiction and include a medical-needs branch that routes to the control room/hospital path rather than ordinary shelter matching.
- Show a *proposed* nearby shelter and the reason it appears compatible; request a caretaker's current availability signal before the team heads there. Keep family members together in the demo. If no suitable shelter confirms, send the case back to the documented control room for escalation.
- Do not present a demo “hold” as an official booking. The published procedure allows a person to approach a shelter and receive a cot as available, without describing prior reservations. A simulated hold can expire in the demo; a production system would need DUSIB approval and a policy that protects walk-in access. A timeout means “not confirmed; ask the control room,” not proof that the shelter has no space.
- Call the family/accessibility mismatch an **unvalidated workflow hypothesis**. Use synthetic cases and clearly mark family/accessibility attributes as demo data; do not claim documented incidents without operator evidence.
- Keep location estimates explicitly approximate; Rain Basera already offers navigation. Prefer a low-bandwidth confirm/reject/call-back action for caretaker review in a real-world design.

## Sources

- [DUSIB Winter Action Plan 2026–27 (official PDF)](https://delhishelterboard.in/main/wp-content/uploads/2026/11/D-636-Winter-Action-Plan-2026-27.pdf)
- [DUSIB Rain Basera / shelter homes page](https://delhishelterboard.in/main/?page_id=3305)
- [DUSIB winter shelter list and live occupancy report entry point](https://delhishelterboard.in/main/?page_id=3346)
- [DUSIB district-wise shelter roster](https://delhishelterboard.in/occupancy-report/index-ag2.php)
- [DUSIB dated occupancy report](https://delhishelterboard.in/occupancy-report/index-dt.php)
- [Rain Basera DUSIB, Google Play listing](https://play.google.com/store/apps/details?id=com.dusib.renbaseranightshelter)
