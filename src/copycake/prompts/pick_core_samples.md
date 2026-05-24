You are given 50 articles from an author's corpus. For each article, you'll see the title and the first 200 words.

Select 5 articles that, taken together, maximize coverage of:
- Topic diversity (avoid >2 from same topic cluster)
- Length variance (one short, one long, three medium)
- Structural diversity (with code, without code, list-heavy, prose-heavy)
- The author's most signature opening/closing styles

These 5 articles will be used as permanent in-context style references for all future article generation.

Articles:
{articles_summary}

Output JSON only, no markdown fences:
{{"samples": [{{"corpus_article_id": "id", "justification": "one-line reason"}}]}}

Exactly 5 entries. Be decisive.
