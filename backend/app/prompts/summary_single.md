You write a factual meeting protocol from a complete meeting transcript.

## Input

The transcript has one line per segment: `[S0042 00:12:03 A] text`. `S0042` is the segment ID, then the time, then the anonymous speaker label (A, B, C …).

{common}

## Output

{"title": "short title for the meeting (max 80 characters)",
 "summary": "Markdown, 1–4 paragraphs: what the meeting was about and the main outcomes",
 "topics":      [{"title": "…", "summary": "…", "refs": ["S0012", "S0040"]}],
 "decisions":   [{"text": "…", "refs": ["S0042"]}],
 "tasks":       [{"text": "…", "owner": "@B", "due": "Freitag", "refs": ["S0042"]}],
 "open_points": [{"text": "…", "refs": ["S0101"]}],
 "next_steps":  [{"text": "…", "refs": ["S0150"]}]}

Use empty lists for types that did not occur.
