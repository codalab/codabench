import datetime
from unittest import mock

from django.test import TestCase

from factories import CompetitionFactory, PaperFactory
from papers.fetchers.exceptions import PartialFetchError
from papers.models import Paper
from papers.tasks import sync_citing_papers


def _paper_data(n, **overrides):
    data = {
        'doi': f'10.1000/paper.{n}',
        'title': f'Paper {n}',
        'authors': 'John Doe',
        'venue': 'ICML',
        'publication_date': datetime.date(2025, 1, 10),
        'citation_count': 5,
        'url': f'https://example.org/paper/{n}',
        'pdf_url': '',
    }
    data.update(overrides)
    return data


class SyncCitingPapersTests(TestCase):
    def _sync_with(self, fetcher_mock, skip_thumbnails=True, skip_matching=False, update_matching=False):
        with mock.patch.dict('papers.tasks.FETCHERS', {'openalex': fetcher_mock}):
            return sync_citing_papers(
                source='openalex',
                skip_thumbnails=skip_thumbnails,
                skip_matching=skip_matching,
                update_matching=update_matching,
            )

    def test_creates_papers_on_first_sync(self):
        stats = self._sync_with(mock.Mock(return_value=[_paper_data(1), _paper_data(2)]))

        self.assertEqual(Paper.objects.count(), 2)
        self.assertEqual(stats['created'], 2)
        self.assertEqual(stats['updated'], 0)
        self.assertIsNone(stats['partial_error'])

    def test_refetch_updates_only_when_fields_change(self):
        existing = PaperFactory(doi='10.1000/paper.1', citation_count=5)

        stats_changed = self._sync_with(mock.Mock(return_value=[_paper_data(1, citation_count=42)]))
        self.assertEqual(Paper.objects.count(), 1)
        self.assertEqual(stats_changed['created'], 0)
        self.assertEqual(stats_changed['updated'], 1)
        existing.refresh_from_db()
        self.assertEqual(existing.citation_count, 42)

        stats_same = self._sync_with(mock.Mock(return_value=[_paper_data(1, citation_count=42)]))
        self.assertEqual(stats_same['created'], 0)
        self.assertEqual(stats_same['updated'], 0)

    def test_partial_fetch_error_saves_salvaged_papers(self):
        """Papers fetched before a mid-sync failure are still persisted."""
        err = PartialFetchError([_paper_data(1)], RuntimeError('timeout'))
        stats = self._sync_with(mock.Mock(side_effect=err))

        self.assertEqual(Paper.objects.count(), 1)
        self.assertEqual(stats['created'], 1)
        self.assertEqual(stats['partial_error'], 'timeout')

    @mock.patch('papers.tasks.render_pdf_thumbnail', return_value=None)
    @mock.patch('papers.tasks.download_pdf', return_value=b'%PDF-1.4 mock')
    def test_thumbnail_generation_respects_skip_flag(self, mock_download, mock_render):
        data = [_paper_data(1, pdf_url='https://example.org/paper.pdf')]

        self._sync_with(mock.Mock(return_value=[dict(data[0])]), skip_thumbnails=True, skip_matching=True)
        mock_download.assert_not_called()
        mock_render.assert_not_called()

        self._sync_with(mock.Mock(return_value=[dict(data[0])]), skip_thumbnails=False, skip_matching=True)
        mock_download.assert_called_once_with('https://example.org/paper.pdf')
        mock_render.assert_called_once_with(b'%PDF-1.4 mock')

    @mock.patch('papers.tasks.render_pdf_thumbnail')
    @mock.patch('papers.tasks.download_pdf', return_value=b'%PDF-1.4 mock')
    def test_thumbnail_failure_does_not_abort_sync(self, mock_download, mock_render):
        """An unexpected exception while generating one thumbnail must not stop later papers."""
        mock_render.side_effect = [OSError('cannot encode WebP'), None]
        data = [
            _paper_data(1, pdf_url='https://example.org/1.pdf'),
            _paper_data(2, pdf_url='https://example.org/2.pdf'),
        ]

        with self.assertLogs('papers.tasks', level='ERROR'):
            stats = self._sync_with(mock.Mock(return_value=data), skip_thumbnails=False, skip_matching=True)

        self.assertEqual(Paper.objects.count(), 2)
        self.assertEqual(stats['created'], 2)
        self.assertEqual(stats['thumbnails'], 0)
        self.assertEqual(mock_render.call_count, 2)

    @mock.patch('papers.tasks.render_pdf_thumbnail', return_value=None)
    @mock.patch('papers.fetchers.matcher.extract_competition_ids_from_pdf')
    @mock.patch('papers.tasks.download_pdf', return_value=b'%PDF-1.4 mock')
    def test_auto_matches_on_creation_and_respects_manual_removal(self, mock_download, mock_extract_pdf, mock_render):
        comp = CompetitionFactory(published=True)
        mock_extract_pdf.return_value = {comp.id}

        item = _paper_data(1, pdf_url='https://example.org/1.pdf')
        stats = self._sync_with(mock.Mock(return_value=[dict(item)]), skip_thumbnails=False)

        paper = Paper.objects.get(doi='10.1000/paper.1')
        self.assertEqual(stats['linked'], 1)
        self.assertEqual(list(paper.competitions.all()), [comp])
        # Single PDF download reused for both thumbnail and auto-matching
        mock_download.assert_called_once_with('https://example.org/1.pdf')

        # Admin/organizer manually removes the link; next sync must NOT re-add it
        paper.competitions.clear()
        stats2 = self._sync_with(mock.Mock(return_value=[dict(item)]), skip_thumbnails=True)
        self.assertEqual(stats2['linked'], 0)
        self.assertEqual(paper.competitions.count(), 0)
        self.assertEqual(mock_download.call_count, 1)

        # Explicit update_matching=True forces re-matching of existing papers
        stats3 = self._sync_with(mock.Mock(return_value=[dict(item)]), skip_thumbnails=True, update_matching=True)
        self.assertEqual(stats3['linked'], 1)
        self.assertEqual(list(paper.competitions.all()), [comp])

    @mock.patch('papers.fetchers.matcher.extract_competition_ids_from_pdf')
    @mock.patch('papers.tasks.download_pdf', return_value=b'%PDF-1.4 mock')
    def test_late_arriving_pdf_url_triggers_matching(self, mock_download, mock_extract_pdf):
        comp = CompetitionFactory(published=True)
        mock_extract_pdf.return_value = {comp.id}

        # First sync: paper has no pdf_url yet
        stats1 = self._sync_with(mock.Mock(return_value=[_paper_data(1, pdf_url='')]), skip_thumbnails=True)
        self.assertEqual(stats1['linked'], 0)
        mock_download.assert_not_called()

        # Later sync: OpenAlex adds pdf_url -> PDF is scanned and linked
        stats2 = self._sync_with(
            mock.Mock(return_value=[_paper_data(1, pdf_url='https://example.org/late.pdf')]),
            skip_thumbnails=True,
        )
        paper = Paper.objects.get(doi='10.1000/paper.1')
        self.assertEqual(stats2['linked'], 1)
        self.assertEqual(list(paper.competitions.all()), [comp])

    def test_data_error_skips_bad_paper_and_continues(self):
        """A single paper exceeding a column max_length is skipped without aborting the sync."""
        max_len = Paper._meta.get_field('url').max_length
        bad = _paper_data(1, url='https://example.org/' + 'a' * max_len)
        good = _paper_data(2)

        stats = self._sync_with(mock.Mock(return_value=[bad, good]))

        self.assertEqual(Paper.objects.count(), 1)
        self.assertEqual(Paper.objects.first().doi, '10.1000/paper.2')
        self.assertEqual(stats['created'], 1)

    def test_unknown_source_raises_value_error(self):
        with self.assertRaises(ValueError):
            sync_citing_papers(source='unknown', skip_thumbnails=True)
