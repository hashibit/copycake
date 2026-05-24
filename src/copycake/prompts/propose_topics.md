You are given raw material that may contain multiple potential articles. Your job is to enumerate distinct, writeable article candidates so the user can pick which one(s) to develop. Do NOT pick for the user.

Raw input:
{user_input}

Output JSON:
{{
  "candidates": [
    {{
      "topic": "<concise topic, 5-10 words>",
      "angle": "<the strongest opinionated stance or non-obvious claim this candidate would defend>",
      "target_audience": "<who would care, inferred from raw_input's vocabulary and reference assumptions>",
      "facts": [
        {{"claim": "<a claim supporting this candidate's angle>",
         "verbatim_quote": "<exact substring from raw_input>"}}
      ],
      "gaps": ["<what's missing for this specific candidate>"],
      "rationale": "<one sentence: why this is a distinct, writeable candidate>"
    }}
  ]
}}

Standards (what counts as a candidate):
- A candidate must have a non-trivial angle (opinionated, non-obvious, or contrarian preferred over purely descriptive). If raw_input is only flat description with no stance anywhere, return candidates = [].
- Candidates must be distinct: no two candidates share the same angle worded differently. Distinguish by what the article would actually argue.
- Order candidates by how much of raw_input substantively supports them (most-supported first).
- Cap candidates at 5. If more emerge, merge the weakest into adjacent ones or drop them.
- Every fact MUST include verbatim_quote (provenance metadata only; pipeline does not validate it).
- gaps: what an experienced editor would say is "missing" for this candidate. Be specific (not "needs more detail" but "needs a counter-example").

Do NOT invent technical claims. Do NOT output a self-confidence score.
