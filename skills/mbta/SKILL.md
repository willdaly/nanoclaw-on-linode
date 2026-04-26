---
name: mbta
description: Answer questions about MBTA subway, bus, commuter rail, stops, routes, departures, and service alerts in Boston. Use when the user asks natural-language MBTA questions like next train/bus times, which routes serve a stop, what stops are on a line, or whether there are active alerts or delays.
---

# MBTA

Use the bundled script to answer MBTA rider questions with live MBTA V3 API data.

## Workflow

1. Run the script with the user's full question:
   - `python3 ${CLAUDE_SKILL_DIR}/scripts/mbta_ask.py "<user question>"`
   - Use the workspace as the working directory so the script can read `.env` and reuse cache files.
2. Return the result directly if it already answers the question cleanly.
3. If needed, lightly rewrite for clarity, but do not invent transit details the script did not return.

## Good fits

- "When is the next Red Line train from Park Street to Alewife?"
- "What routes serve South Station?"
- "Are there any alerts on the Orange Line?"
- "What stops are on the Green Line B?"

## Limits

- Prefer the script over memory or guesswork for MBTA facts.
- If the script cannot determine the stop or route, ask one short follow-up question.
- If the user asks for something beyond current support, say so plainly and offer the closest supported MBTA lookup.
