"""Storage — filesystem-based repositories for Author and Article aggregates.

Protocol interfaces + filesystem implementations.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Protocol, runtime_checkable

import aiofiles

from copycake.domain.exceptions import StorageError
from copycake.domain.models import (
    Article,
    ArticleID,
    ArticleStatus,
    Author,
    AuthorID,
    CleaningRuleSet,
    CoreSampleSelection,
    CorpusArticle,
    CorpusStatistics,
    LLMCall,
    TopicCandidate,
)


@runtime_checkable
class AuthorRepository(Protocol):
    """Protocol for author-level storage operations."""

    async def import_corpus(self, source: Path) -> list[CorpusArticle]:
        """Copy corpus.jsonl to authors/{slug}/corpus.jsonl and return parsed articles."""
        ...

    async def save_cleaning_rules(self, author_id: AuthorID, rule_set: CleaningRuleSet) -> None: ...

    async def load_cleaning_rules(self, author_id: AuthorID) -> CleaningRuleSet | None: ...

    async def save_core_samples(
        self, author_id: AuthorID, selection: CoreSampleSelection
    ) -> None: ...

    async def load_core_samples(self, author_id: AuthorID) -> CoreSampleSelection | None: ...

    async def save_corpus_stats(self, author_id: AuthorID, stats: CorpusStatistics) -> None: ...

    async def load_corpus_stats(self, author_id: AuthorID) -> CorpusStatistics | None: ...

    async def load_corpus(self, author_id: AuthorID) -> list[CorpusArticle]: ...

    async def load_cleaned_corpus(self, author_id: AuthorID) -> list[CorpusArticle]: ...

    async def save_cleaned_corpus(self, author_id: AuthorID, articles: list[CorpusArticle]) -> None: ...

    async def list_authors(self) -> list[Author]: ...

    async def load_author(self, slug: str) -> Author | None: ...

    async def save_author_profile(self, author: Author) -> None: ...

    async def load_surface_tells(self, author_id: AuthorID) -> list[str]: ...


@runtime_checkable
class ArticleRepository(Protocol):
    """Protocol for per-article storage operations."""

    async def save_article(self, article: Article) -> None:
        """Atomic write: tmp dir → fsync → rename."""
        ...

    async def load_article(self, article_id: ArticleID) -> Article | None: ...

    async def list_articles(self, author_id: AuthorID) -> list[Article]: ...

    async def append_index(self, author_id: AuthorID, article: Article) -> None:
        """Append a line to outputs/{slug}/index.jsonl."""
        ...

    async def save_llm_call(
        self, author_id: AuthorID, article_id: ArticleID, call: LLMCall
    ) -> None:
        """Append to outputs/{slug}/{article_id}/llm_calls.jsonl."""
        ...

    async def save_candidates(
        self, author_id: AuthorID, article_id: ArticleID, candidates: list[TopicCandidate]
    ) -> None: ...

    def article_dir(self, author_slug: str, article_id: ArticleID) -> Path: ...

    async def repair_orphans(self, author_slug: str) -> None:
        """Scan outputs/{slug}/ for dirs not in index, add cancelled entries."""
        ...


class FileAuthorRepository(AuthorRepository):
    """Filesystem implementation of AuthorRepository."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir

    def _author_dir(self, slug: str) -> Path:
        return self.base_dir / "authors" / slug

    async def import_corpus(self, source: Path) -> list[CorpusArticle]:
        """Import corpus from external path — copies to owned location."""
        articles: list[CorpusArticle] = []
        async with aiofiles.open(source, encoding="utf-8") as f:
            content = await f.read()

        for line_no, line in enumerate(content.splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
                inner = data.get("data", data)
                if not isinstance(inner, dict):
                    raise ValueError("Invalid line format")
                md = inner.get("markdown", "")
                articles.append(
                    CorpusArticle(
                        id=f"ca_{len(articles)}",
                        author_id=AuthorID(""),
                        markdown=md,
                        language="en",
                        word_count=len(md.split()),
                    )
                )
            except Exception as e:
                raise StorageError(f"Corpus line {line_no}: {e}")

        return articles

    async def copy_corpus_to(self, source: Path, target: Path) -> list[CorpusArticle]:
        """Copy corpus file and return parsed articles."""
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        return await self._read_jsonl_corpus(target)

    async def _read_jsonl_corpus(self, path: Path) -> list[CorpusArticle]:
        articles: list[CorpusArticle] = []
        if not path.exists():
            return articles
        async with aiofiles.open(path, encoding="utf-8") as f:
            content = await f.read()
        for line in content.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
                inner = data.get("data", data)
                if not isinstance(inner, dict):
                    continue
                if "id" in inner:
                    articles.append(CorpusArticle.model_validate(inner))
                else:
                    md = inner.get("markdown", "")
                    articles.append(
                        CorpusArticle(
                            id=f"ca_{len(articles)}",
                            author_id=AuthorID(""),
                            markdown=md,
                            language="en",
                            word_count=len(md.split()),
                        )
                    )
            except Exception:
                continue
        return articles

    async def _write_json(self, path: Path, data: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        async with aiofiles.open(path, "w", encoding="utf-8") as f:
            await f.write(json.dumps(data, indent=2, default=str, ensure_ascii=False))

    async def _read_json(self, path: Path) -> dict | None:
        if not path.exists():
            return None
        async with aiofiles.open(path, encoding="utf-8") as f:
            content = await f.read()
        return json.loads(content)

    async def _write_jsonl(self, path: Path, items: list[dict]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        async with aiofiles.open(path, "w", encoding="utf-8") as f:
            for item in items:
                await f.write(json.dumps(item, default=str, ensure_ascii=False) + "\n")

    async def _read_jsonl(self, path: Path) -> list[dict]:
        if not path.exists():
            return []
        async with aiofiles.open(path, encoding="utf-8") as f:
            content = await f.read()
        items: list[dict] = []
        for line in content.splitlines():
            line = line.strip()
            if line:
                items.append(json.loads(line))
        return items

    async def save_cleaning_rules(self, author_id: AuthorID, rule_set: CleaningRuleSet) -> None:
        # We need slug from somewhere — in practice the caller has it.
        # For now, use the author_id directly.
        path = self.base_dir / "authors" / str(author_id) / "cleaning_rules.json"
        await self._write_json(path, rule_set.model_dump(mode="json"))

    async def load_cleaning_rules(self, author_id: AuthorID) -> CleaningRuleSet | None:
        path = self.base_dir / "authors" / str(author_id) / "cleaning_rules.json"
        data = await self._read_json(path)
        if data is None:
            return None
        return CleaningRuleSet.model_validate(data)

    async def save_core_samples(self, author_id: AuthorID, selection: CoreSampleSelection) -> None:
        path = self.base_dir / "authors" / str(author_id) / "core_samples.json"
        await self._write_json(path, selection.model_dump(mode="json"))

    async def load_core_samples(self, author_id: AuthorID) -> CoreSampleSelection | None:
        path = self.base_dir / "authors" / str(author_id) / "core_samples.json"
        data = await self._read_json(path)
        if data is None:
            return None
        return CoreSampleSelection.model_validate(data)

    async def save_corpus_stats(self, author_id: AuthorID, stats: CorpusStatistics) -> None:
        path = self.base_dir / "authors" / str(author_id) / "corpus_stats.json"
        await self._write_json(path, stats.model_dump(mode="json"))

    async def load_corpus_stats(self, author_id: AuthorID) -> CorpusStatistics | None:
        path = self.base_dir / "authors" / str(author_id) / "corpus_stats.json"
        data = await self._read_json(path)
        if data is None:
            return None
        return CorpusStatistics.model_validate(data)

    async def load_corpus(self, author_id: AuthorID) -> list[CorpusArticle]:
        path = self.base_dir / "authors" / str(author_id) / "corpus.jsonl"
        return await self._read_jsonl_corpus(path)

    async def load_cleaned_corpus(self, author_id: AuthorID) -> list[CorpusArticle]:
        path = self.base_dir / "authors" / str(author_id) / "cleaned_corpus.jsonl"
        return await self._read_jsonl_corpus(path)

    async def list_authors(self) -> list[Author]:
        authors_dir = self.base_dir / "authors"
        if not authors_dir.exists():
            return []
        authors: list[Author] = []
        for entry in sorted(authors_dir.iterdir()):
            if entry.is_dir():
                profile = entry / "profile.json"
                if profile.exists():
                    async with aiofiles.open(profile, encoding="utf-8") as f:
                        data = json.loads(await f.read())
                    authors.append(Author.model_validate(data))
        return authors

    async def load_author(self, slug: str) -> Author | None:
        path = self._author_dir(slug) / "profile.json"
        data = await self._read_json(path)
        if data is None:
            return None
        return Author.model_validate(data)

    async def save_author_profile(self, author: Author) -> None:
        path = self._author_dir(author.slug) / "profile.json"
        await self._write_json(path, author.model_dump(mode="json"))

    async def load_surface_tells(self, author_id: AuthorID) -> list[str]:
        from copycake.domain.checks import DEFAULT_SURFACE_TELLS
        path = self._author_dir(str(author_id)) / "surface_tells.txt"
        if not path.exists():
            return DEFAULT_SURFACE_TELLS
        async with aiofiles.open(path, encoding="utf-8") as f:
            content = await f.read()
        tells = [l.strip() for l in content.splitlines() if l.strip() and not l.startswith("#")]
        return tells if tells else DEFAULT_SURFACE_TELLS

    async def save_cleaned_corpus(self, author_id: AuthorID, articles: list[CorpusArticle]) -> None:
        """Save cleaned corpus JSONL."""
        path = self.base_dir / "authors" / str(author_id) / "cleaned_corpus.jsonl"
        await self._write_jsonl(path, [a.model_dump(mode="json") for a in articles])

    async def save_corpus_hash(self, author_id: AuthorID, corpus_hash: str) -> None:
        """Persist SHA-256 of the source corpus file for cache-hit detection."""
        path = self.base_dir / "authors" / str(author_id) / "corpus_hash.txt"
        path.parent.mkdir(parents=True, exist_ok=True)
        async with aiofiles.open(path, "w", encoding="utf-8") as f:
            await f.write(corpus_hash)

    async def find_author_by_corpus_hash(self, corpus_hash: str) -> Author | None:
        """Return the first Author whose corpus_hash.txt matches, or None."""
        authors_dir = self.base_dir / "authors"
        if not authors_dir.exists():
            return None
        for entry in sorted(authors_dir.iterdir()):
            if not entry.is_dir():
                continue
            hash_file = entry / "corpus_hash.txt"
            if not hash_file.exists():
                continue
            async with aiofiles.open(hash_file, encoding="utf-8") as f:
                stored = (await f.read()).strip()
            if stored == corpus_hash:
                profile = entry / "profile.json"
                if profile.exists():
                    async with aiofiles.open(profile, encoding="utf-8") as f:
                        data = json.loads(await f.read())
                    return Author.model_validate(data)
        return None


class FileArticleRepository(ArticleRepository):
    """Filesystem implementation of ArticleRepository."""

    def __init__(self, base_dir: Path, slug: str) -> None:
        self.base_dir = base_dir
        self.slug = slug

    def _output_dir(self) -> Path:
        return self.base_dir / "outputs" / self.slug

    def _index_path(self) -> Path:
        return self._output_dir() / "index.jsonl"

    def _article_dirname(self, article: Article) -> str:
        ts = article.created_at.strftime("%Y%m%d%H%M%S")
        return f"{ts}-{article.slug}"

    def article_dir(self, author_slug: str, article_id: ArticleID) -> Path:
        return self.base_dir / "outputs" / author_slug / article_id

    async def save_article(self, article: Article) -> None:
        """Atomic write: write to tmp dir, then rename."""
        out_dir = self.base_dir / "outputs" / self.slug
        out_dir.mkdir(parents=True, exist_ok=True)

        dirname = self._article_dirname(article)
        tmp_dir = out_dir / f"{dirname}.tmp"
        final_dir = out_dir / dirname

        tmp_dir.mkdir(parents=True, exist_ok=True)

        # Write raw_input.txt
        async with aiofiles.open(tmp_dir / "raw_input.txt", "w", encoding="utf-8") as f:
            await f.write(article.raw_input)

        # Write spec.json if chosen_spec exists
        if article.chosen_spec:
            async with aiofiles.open(tmp_dir / "spec.json", "w", encoding="utf-8") as f:
                await f.write(json.dumps(article.chosen_spec.model_dump(mode="json"), indent=2, ensure_ascii=False))

        # Write candidates.json
        if article.candidates:
            async with aiofiles.open(tmp_dir / "candidates.json", "w", encoding="utf-8") as f:
                await f.write(
                    json.dumps([c.model_dump(mode="json") for c in article.candidates], indent=2, ensure_ascii=False)
                )

        # Write draft.md
        if article.draft_markdown:
            async with aiofiles.open(tmp_dir / "draft.md", "w", encoding="utf-8") as f:
                await f.write(article.draft_markdown)

        # Write mech_history.json
        if article.mech_history:
            async with aiofiles.open(tmp_dir / "mech_history.json", "w", encoding="utf-8") as f:
                await f.write(json.dumps(article.mech_history.model_dump(mode="json"), indent=2, ensure_ascii=False))

        # fsync + rename
        if hasattr(os, "sync"):
            os.sync()

        if final_dir.exists():
            shutil.rmtree(final_dir)
        tmp_dir.rename(final_dir)

    async def load_article(self, article_id: ArticleID) -> Article | None:

        art_dir = self.base_dir / "outputs" / self.slug / article_id
        if not art_dir.exists():
            return None

        # Read raw_input.txt
        raw_input = ""
        raw_path = art_dir / "raw_input.txt"
        if raw_path.exists():
            async with aiofiles.open(raw_path, encoding="utf-8") as f:
                raw_input = await f.read()

        # Read spec.json
        chosen_spec = None
        spec_path = art_dir / "spec.json"
        if spec_path.exists():
            async with aiofiles.open(spec_path, encoding="utf-8") as f:
                chosen_spec = __import__(
                    "copycake.domain.models", fromlist=["ArticleSpec"]
                ).ArticleSpec.model_validate(json.loads(await f.read()))

        # Read candidates.json
        candidates: list[TopicCandidate] = []
        cand_path = art_dir / "candidates.json"
        if cand_path.exists():
            async with aiofiles.open(cand_path, encoding="utf-8") as f:
                data = json.loads(await f.read())
                candidates = [TopicCandidate.model_validate(c) for c in data]

        # Read draft.md
        draft_markdown = None
        draft_path = art_dir / "draft.md"
        if draft_path.exists():
            async with aiofiles.open(draft_path, encoding="utf-8") as f:
                draft_markdown = await f.read()

        # Read mech_history.json
        mech_history = None
        mech_path = art_dir / "mech_history.json"
        if mech_path.exists():
            from copycake.domain.models import MechanicalCheckHistory

            async with aiofiles.open(mech_path, encoding="utf-8") as f:
                mech_history = MechanicalCheckHistory.model_validate(json.loads(await f.read()))

        return Article(
            id=article_id,
            slug=art_dir.name.split("-", 1)[1] if "-" in art_dir.name else art_dir.name,
            author_id=AuthorID(""),  # TODO: read from profile or metadata
            raw_input=raw_input,
            language="en",  # TODO: persist language in metadata
            status=ArticleStatus.OK if draft_markdown else ArticleStatus.CANCELLED,
            candidates=candidates,
            chosen_spec=chosen_spec,
            core_samples_used=[],
            mech_history=mech_history,
            draft_markdown=draft_markdown,
            draft_word_count=len(draft_markdown.split()) if draft_markdown else None,
            created_at=import_datetime_from_dir(art_dir),
            finished_at=None,
        )

    async def list_articles(self, author_id: AuthorID) -> list[Article]:
        out_dir = self.base_dir / "outputs" / self.slug
        if not out_dir.exists():
            return []

        index_path = self._index_path()
        if not index_path.exists():
            return []

        articles: list[Article] = []
        async with aiofiles.open(index_path, encoding="utf-8") as f:
            for line in (await f.read()).splitlines():
                line = line.strip()
                if line:
                    try:
                        data = json.loads(line)
                        articles.append(Article.model_validate(data))
                    except Exception:
                        continue
        return articles

    async def append_index(self, author_id: AuthorID, article: Article) -> None:
        index_path = self._index_path()
        index_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiofiles.open(index_path, "a", encoding="utf-8") as f:
            await f.write(json.dumps(article.model_dump(mode="json"), default=str, ensure_ascii=False) + "\n")

    async def save_llm_call(
        self, author_id: AuthorID, article_id: ArticleID, call: LLMCall
    ) -> None:
        art_dir = self.base_dir / "outputs" / self.slug / article_id
        art_dir.mkdir(parents=True, exist_ok=True)
        llm_path = art_dir / "llm_calls.jsonl"
        async with aiofiles.open(llm_path, "a", encoding="utf-8") as f:
            await f.write(json.dumps(call.model_dump(mode="json"), default=str, ensure_ascii=False) + "\n")

    async def save_candidates(
        self, author_id: AuthorID, article_id: ArticleID, candidates: list[TopicCandidate]
    ) -> None:
        art_dir = self.base_dir / "outputs" / self.slug / article_id
        art_dir.mkdir(parents=True, exist_ok=True)
        async with aiofiles.open(art_dir / "candidates.json", "w", encoding="utf-8") as f:
            await f.write(json.dumps([c.model_dump(mode="json") for c in candidates], indent=2, ensure_ascii=False))

    async def repair_orphans(self, author_slug: str) -> None:
        """Find article dirs not in index, add cancelled entries."""
        out_dir = self.base_dir / "outputs" / author_slug
        if not out_dir.exists():
            return

        index_path = out_dir / "index.jsonl"
        indexed_ids: set[str] = set()
        if index_path.exists():
            async with aiofiles.open(index_path, encoding="utf-8") as f:
                for line in (await f.read()).splitlines():
                    line = line.strip()
                    if line:
                        try:
                            data = json.loads(line)
                            indexed_ids.add(data.get("id", ""))
                        except Exception:
                            continue

        for entry in out_dir.iterdir():
            if entry.is_dir() and entry.name not in indexed_ids:
                # Orphan — add cancelled entry to index
                from copycake.infra.clock import now

                orphan = Article(
                    id=ArticleID(entry.name),
                    slug="orphan",
                    author_id=AuthorID(""),
                    raw_input="",
                    language="en",
                    status=ArticleStatus.CANCELLED,
                    candidates=[],
                    core_samples_used=[],
                    mech_history=None,
                    draft_markdown=None,
                    created_at=now(),
                    finished_at=now(),
                )
                await self.append_index(AuthorID(""), orphan)


def import_datetime_from_dir(d: Path):
    """Use directory mtime as a proxy for created_at."""
    import os

    from copycake.infra.clock import now

    try:
        from datetime import UTC, datetime

        mtime = os.path.getmtime(d)
        return datetime.fromtimestamp(mtime, tz=UTC)
    except Exception:
        return now()
