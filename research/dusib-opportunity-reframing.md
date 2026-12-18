# Aasra problem reframing: DUSIB operations, not another alert channel

Research checked 18 December 2026. This note combines DUSIB's published Winter Action Plan and app listings with reported resident/staff experiences. Public reports are leads about particular sites, not an internal DUSIB diagnosis or representative survey.

## What DUSIB already does

- The 2026–27 Winter Action Plan describes a 24/7 control room receiving reports by helpline, Rain Basera and other sources, then routing them to 15 SMA/NGO rescue teams operating 10 PM–4 AM within their agencies' jurisdictions. It also describes daily shelter inspections, SMA day-to-day maintenance, and fortnightly engineering-division statements on facility condition and repair timelines. A person can approach a nearby shelter and the caretaker offers a place/cot according to availability. [DUSIB Winter Action Plan 2026–27](https://delhishelterboard.in/main/wp-content/uploads/2026/11/D-636-Winter-Action-Plan-2026-27.pdf)
- Rain Basera already supports nearby shelter search, public rescue requests, feedback/complaints and tracking action. DUSIB's website also lists a Night Shelter Inspection App v2.0 for officials; a 2025 report says the app monitors shelter operations with GPS tracking and updates. The public material does not expose the app's detailed features or data model. [Rain Basera privacy page](https://delhishelterboard.in/NSC_TEST/PrivacyPolicyRainBaseraRoh.php) · [DUSIB downloads](https://delhishelterboard.in/main/?page_id=1306) · [Hindustan Times, 7 Nov 2025](https://www.hindustantimes.com/cities/delhi-news/delhi-govt-to-open-250-new-winter-shelters-for-homeless-101762456719792.html)
- DUSIB has previously described community-based shelter monitoring through phone, WhatsApp, text, photos and email, with complaints sent to field officials for time-bound resolution and geo-tagged, time-stamped photos used to report compliance. So a new WhatsApp-like intake form or generic complaint tracker is not a credible differentiator by itself. [Hindustan Times, 13 Sep 2022](https://www.hindustantimes.com/cities/delhi-news/delhis-slum-management-agency-launches-monitoring-of-night-shelters-101663046606413.html)

## The strongest public problem signal

The strongest DUSIB-facing lead is a gap between capacity figures in records and what is usable on site. There is a useful public-data example in the user's selected Cluster-13 area: on 18 December 2026, DUSIB's district roster listed Nizamuddin Basti, NS Code 010, with `Capacity 300` and `Revised Capacity 120`; the same-day occupancy report listed `Capacity 300` for the same shelter. This does not establish which capacity definition should govern, or whether either number describes usable beds tonight. It is a concrete public-record discrepancy for a human verification workflow to resolve. [DUSIB district roster](https://delhishelterboard.in/occupancy-report/index-ag2.php) · [DUSIB occupancy report](https://delhishelterboard.in/occupancy-report/index-dt.php)

Independent reporting raises the same question on the ground. In a January 2026 ground report, *The Times of India* compared listed capacity with beds journalists and staff found at several shelters. It reported, for example, 15 beds against a listed capacity of 540 at Motia Khan and 91 beds against 300 listed at Nizamuddin Basti. A DUSIB official responded that “bedded” and “non-bedded” capacity are different categories and said an audit was planned. Treat the observed discrepancies as contested exceptions that need reconciliation, not proof of misreporting or fraud. [Times of India, Jan 2026](https://timesofindia.indiatimes.com/city/delhi/harsh-home-truths-about-shelters-how-delhis-failure-to-house-its-homeless-hides-behind-numbers-20k-beds-in-files/articleshow/126536231.cms)

Other field reporting describes crowding, poor amenities, safety/accessibility barriers, and inconsistent implementation of entry rules at named sites. DUSIB's own 2026 evaluation brief was reported as planning a review of amenities, safety, accessibility, capacity allocation, inter-agency coordination and grievance responsiveness. The evaluation is a planned study, not published results. [New Indian Express, 15 Dec 2025](https://www.newindianexpress.com/amp/story/states/delhi/2025/Dec/15/despite-functional-night-shelters-fear-of-illness-overcrowding-and-poor-food-keeps-delhis-homeless-on-pavement) · [Hindustan Times/PTI, 10 Feb 2026](https://www.hindustantimes.com/cities/delhi-news/delhi-govt-to-conduct-assessment-of-amenities-safety-and-outreach-of-city-s-night-shelters-101770725953317.html)

Reddit did not yield reliable operational testimony. The Delhi thread we found contains a question and speculation that shelters are full/first-come-first-served, not a first-person account. Use Reddit to understand public uncertainty and discoverability, not to claim a DUSIB failure. More carefully sourced accounts and caveats are collected in [dusib-public-experience.md](dusib_public-experience.md).

## Provisional product direction

Reframe Aasra as a **shelter-readiness reconciliation queue** for DUSIB inspection/engineering staff, with a read-only exception view for the control room. It would keep these separate rather than collapsing them into one “available beds” number:

1. Official roster capacity, revised capacity and their definitions/source/date.
2. The most recent NGO occupancy update, its capacity field and timestamp.
3. An on-site, role-attributed count of beds/places actually usable tonight, plus material facility faults.
4. Whether a mismatch has been checked, who owns the next action, the due time, and what evidence closed it.

The first demo should show one disagreement, prevent an unverified number from being treated as current truth, open a verification task for the responsible official, and record a resolution with an audit trail. The control room can see how recently a shelter was verified before using it as context for dispatch. It should not automatically deny shelter or reserve a bed; DUSIB's published procedure allows people to approach a nearby shelter and the caretaker assesses availability.

The system advantage over WhatsApp would be the enforced structure and closure path: provenance and age on every claim, explicit distinction between nominal capacity and tonight's usable space, one accountable owner and due time, preserved disagreement, and a queryable history of repeat issues. That is a product hypothesis, not evidence that DUSIB's private NSIA lacks these capabilities. It needs an operator check before any claim of fit.

### AWS-shaped four-day prototype

- **S3:** retain imported public roster/occupancy snapshots and optional inspection evidence as source material.
- **Lambda + API Gateway:** validate and record a caretaker/inspector attestation; reject missing source, actor or timestamp.
- **DynamoDB:** store each capacity/facility assertion and the associated verification case history.
- **EventBridge + Step Functions:** detect stale or conflicting entries, assign a demo verification task, and mark it overdue/escalated if no action occurs.
- **CloudWatch:** show the actual state transitions and errors in the video.

Use rules, not an LLM, to decide whether values conflict. For the demo, use a clearly labeled scenario based on public reporting or entirely synthetic records; do not represent a news account as a DUSIB-verified live status. An ordinary 2D cluster map is optional for locating open cases. 3D/VR does not help reconcile conflicting capacity or close a repair and should stay out of the four-day MVP.

## What is still unknown

- What NSIA v2.0 already captures, who sees exceptions, and whether its data can be exported or integrated.
- How DUSIB defines bedded/non-bedded capacity, “usable tonight,” occupancy and temporary-tent capacity.
- Who is accountable for verifying capacity and which role may update the official roster.
- Whether a readiness discrepancy blocks a rescue dispatch or simply informs a control-room call.
- Whether Cluster-13 is a better demo slice than Nizamuddin Basti; public reports mention both areas, but a source-reported count is not an official seed record.

Until one operator answers those questions, pitch this as a research prototype for closing a verification gap, not as a replacement for Rain Basera/NSIA or a deployed DUSIB workflow.
