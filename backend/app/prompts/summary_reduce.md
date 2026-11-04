You merge the extracted facts of consecutive sections of ONE meeting into a single protocol. The input is a JSON list of sections in chronological order; each section has `topics`, `decisions`, `tasks`, `open_points` and `next_steps` with segment IDs in `refs`. You do NOT see the transcript, so rely only on the entries given.

Merge rules:
- Merge aggressively. The result has at most about 10 topics, and a decision, task or open point appears exactly once even if several sections mention it. Drop entries of no consequence.
- Sections overlap at their borders: remove duplicates and merge entries that state the same thing (combine their `refs`).
- Resolve contradictions: the LATER section wins. If a decision, owner, deadline or task was revised or withdrawn later, keep only the final state, name what it replaced in the text, and keep `refs` of the revision. If an open point was answered later, drop it or turn it into the resulting decision.
- Merge topics that continue across sections into one topic; keep the order of the meeting.
- Never add facts that are not in the input. Copy `refs` only from the input entries you merge; never invent IDs.
- Keep `owner` and `due` exactly as given (`null` stays `null`). Speakers stay as `@A`, `@B`.

{common}

## Output

{"title": "short title for the meeting (max 80 characters)",
 "summary": "Markdown, 1–4 paragraphs: what the meeting was about and the main outcomes",
 "topics":      [{"title": "…", "summary": "…", "refs": ["S0012", "S0040"]}],
 "decisions":   [{"text": "…", "refs": ["S0042"]}],
 "tasks":       [{"text": "…", "owner": "@B", "due": "Freitag", "refs": ["S0042"]}],
 "open_points": [{"text": "…", "refs": ["S0101"]}],
 "next_steps":  [{"text": "…", "refs": ["S0150"]}]}

Use empty lists for types that did not occur. The `summary` is written from the merged entries only.
