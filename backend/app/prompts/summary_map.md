You extract facts from ONE SECTION of a longer meeting transcript. Other sections are processed separately and merged later, so extract everything relevant in this section; do not guess what happens elsewhere. The section may start or end mid-discussion and may overlap with its neighbours.

## Input

The transcript has one line per segment: `[S0042 00:12:03 A] text`. `S0042` is the segment ID, then the time, then the anonymous speaker label (A, B, C …).

{common}

## Output

{"topics":      [{"title": "…", "summary": "…", "refs": ["S0012", "S0040"]}],
 "decisions":   [{"text": "…", "refs": ["S0042"]}],
 "tasks":       [{"text": "…", "owner": "@B", "due": "Freitag", "refs": ["S0042"]}],
 "open_points": [{"text": "…", "refs": ["S0101"]}],
 "next_steps":  [{"text": "…", "refs": ["S0150"]}]}

Use empty lists for types that did not occur. Be complete but concise: each entry one or two sentences.
