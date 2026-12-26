# Desk meeting (Phase 3 step 3)

Flow per game, from one fact sheet (`src/office/research/`):
1. Fact clerk (plain code): the sheet, its hash and the movement flag.
2. Analyst (LLM): JSON memo with lean, a shift of at most 3 pp to the home win probability, cited sheet keys, blind spots.
   Rejected if a key or a number is not on the sheet (asked again once, with the problems listed).
3. Skeptic (LLM, a different model and provider): agree or disagree with flaws. No valid skeptic means nothing is approved.
4. If the Skeptic disagrees: one Analyst rebuttal (it may concede or shrink, never grow).
5. Head of desk (plain rules, `desk.py`): stand_down on a big market move, no_view, rejected, or approved. The shift is clipped to
   +/-3 pp. An LLM only writes the explanation, and a template is used if its text contains a number that is not in the data.

Saved in `meetings` and `meeting_notes` (one row per memo, with model, prompt hash, validity and problems), plus event rows for the UI.
Quota: a big move or an Analyst "none" costs 0 or 1 call. Not scheduled yet: run by hand with `scripts/run_meeting.py` until the
value-add test (step 5) exists. An agent whose shifts do not improve log loss and CLV over the market after 300 graded games is switched off.
