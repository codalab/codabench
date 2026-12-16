# Named tasks.py on purpose so Celery's autodiscover_tasks() registers @app.task
import logging

import requests
from django.db import DataError, IntegrityError, transaction

from celery_config import app
from papers.fetchers import FETCHERS
from papers.fetchers.exceptions import PartialFetchError
from papers.fetchers.matcher import match_paper_competitions
from papers.fetchers.thumbnails import download_pdf, render_pdf_thumbnail
from papers.models import Paper

logger = logging.getLogger(__name__)

CODABENCH_PAPER_DOI = '10.1016/j.patter.2022.100543'


@app.task(queue="site-worker")
def sync_citing_papers(source='openalex', skip_thumbnails=False, skip_matching=False, update_matching=False):
    doi = CODABENCH_PAPER_DOI
    fetcher = FETCHERS.get(source)
    if fetcher is None:
        raise ValueError(f"No fetcher implemented for paper source '{source}'")

    logger.info(f"Hall of Papers sync started (source={source}, doi={doi})")

    partial_error = None
    try:
        fetched = fetcher(doi)
    except PartialFetchError as e:
        fetched = e.papers
        partial_error = str(e.original_exception)
        logger.warning(f"Partial fetch from '{source}' ({len(fetched)} papers salvaged): {partial_error}")
    except requests.RequestException as e:
        # Source unreachable (network down, API error): nothing fetched, so existing
        # papers are left untouched and the next scheduled run will retry
        logger.error(f"Hall of Papers sync failed: could not fetch from '{source}': {e}")
        return {
            'total': 0,
            'created': 0,
            'updated': 0,
            'thumbnails': 0,
            'linked': 0,
            'partial_error': None,
            'error': str(e),
        }

    created_count = 0
    updated_count = 0
    thumb_count = 0
    linked_count = 0

    for item in fetched:
        # Match on normalized DOI so future sources deduplicate into the same row
        doi = item.pop('doi').strip().lower()
        is_created = False
        pdf_url_changed = False
        try:
            # Savepoint ensures a Postgres DataError/IntegrityError does not poison an outer transaction
            with transaction.atomic():
                paper = Paper.objects.filter(doi=doi).first()
                if paper is None:
                    paper = Paper.objects.create(doi=doi, **item)
                    created_count += 1
                    is_created = True
                else:
                    changed = [k for k, v in item.items() if getattr(paper, k) != v]
                    if changed:
                        pdf_url_changed = 'pdf_url' in changed and bool(item.get('pdf_url'))
                        for k in changed:
                            setattr(paper, k, item[k])
                        paper.save(update_fields=changed)
                        updated_count += 1
        except (DataError, IntegrityError) as exc:
            logger.warning(f"Skipping paper {doi}: {exc}")
            continue

        needs_thumbnail = not skip_thumbnails and not paper.thumbnail and bool(paper.pdf_url)
        # Only auto-match newly created papers (or when a pdf_url newly arrives) so manual edits are never overwritten
        needs_matching = not skip_matching and bool(paper.pdf_url) and (update_matching or is_created or pdf_url_changed)

        pdf_bytes = download_pdf(paper.pdf_url) if (needs_thumbnail or needs_matching) else None

        # Generated once per paper and saved in Django's default storage
        if needs_thumbnail and pdf_bytes is not None:
            # Thumbnails are best-effort: an unexpected failure (odd PDF, PIL/WebP
            # encoding, storage backend) must not abort the sync of remaining papers
            try:
                thumb = render_pdf_thumbnail(pdf_bytes)
                if thumb is not None:
                    paper.thumbnail.save(f"{paper.id}.webp", thumb, save=True)
                    thumb_count += 1
            except Exception:
                logger.exception(f"Failed to generate thumbnail for paper {doi} ({paper.pdf_url})")

        if needs_matching and pdf_bytes is not None:
            try:
                linked_count += match_paper_competitions(paper, pdf_bytes)
            except Exception:
                logger.exception(f"Failed to auto-match competitions for paper {doi}")

    logger.info(
        f"Hall of Papers sync finished: {len(fetched)} fetched "
        f"({created_count} new, {updated_count} updated, {thumb_count} thumbnails generated, "
        f"{linked_count} competition links added)"
        + (" (partial success)" if partial_error else "")
    )
    return {
        'total': len(fetched),
        'created': created_count,
        'updated': updated_count,
        'thumbnails': thumb_count,
        'linked': linked_count,
        'partial_error': partial_error,
        'error': None,
    }
