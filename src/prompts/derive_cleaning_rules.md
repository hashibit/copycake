Analyze these 5 random article excerpts (first 800 + last 400 words each) and output cleaning rules to remove site-template noise (image proxies, footer subscription CTAs, discussion links, navigation fragments, repeated boilerplate).

Excerpts:
{excerpts}

Output JSON only, no markdown fences:
{{
  "regex_replace": [{{"pattern": "...", "replacement": "[image]"}}],
  "string_strip": [],
  "section_strip": []
}}

Be conservative—only target patterns appearing in 3+ excerpts. Do not modify actual article content.
