from unittest import mock

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from factories import CompetitionFactory, PaperFactory, UserFactory
from papers.fetchers.matcher import (
    extract_competition_ids_from_pdf,
    extract_competition_ids_from_text,
    match_paper_competitions,
)


def _mock_pdf_doc(page_text=''):
    page = mock.MagicMock()
    page.get_textpage.return_value.get_text_range.return_value = page_text
    doc = mock.MagicMock()
    doc.__iter__.return_value = [page]
    return doc


class PaperBenchmarkMatcherTests(TestCase):
    def test_extract_competition_ids_from_text_variants(self):
        text = (
            'Hosted at https://www.codabench.org/competitions/123/ and '
            'http://codabench.org/competitions/456?tab=results, also '
            'codabench.org/competitions/789. '
            'Ignored: https://notcodabench.org/competitions/999/ '
            'and https://www.codabench.org/competitions/public/ '
            'and https://www.codabench.org/competitions/555abc/'
        )
        self.assertEqual(
            extract_competition_ids_from_text(text),
            {123, 456, 789},
        )

    @mock.patch('papers.fetchers.matcher.pdfium.PdfDocument')
    def test_extract_competition_ids_from_pdf_text_and_uri_annotations(self, mock_pdf_cls):
        mock_pdf_cls.return_value = _mock_pdf_doc('Benchmark at https://www.codabench.org/competitions/101/')
        pdf_bytes = b'%PDF-1.4 /URI (https://www.codabench.org/competitions/202/)'

        self.assertEqual(extract_competition_ids_from_pdf(pdf_bytes), {101, 202})
        mock_pdf_cls.return_value.close.assert_called_once()

    @mock.patch('papers.fetchers.matcher.pdfium.PdfDocument')
    def test_match_paper_competitions_links_only_published_existing_benchmarks(self, mock_pdf_cls):
        pub = CompetitionFactory(published=True)
        priv = CompetitionFactory(published=False)
        paper = PaperFactory()

        mock_pdf_cls.return_value = _mock_pdf_doc(
            f'https://www.codabench.org/competitions/{pub.id}/ '
            f'https://www.codabench.org/competitions/{priv.id}/ '
            f'https://www.codabench.org/competitions/999999/'
        )
        added = match_paper_competitions(paper, b'%PDF-1.4 mock')

        self.assertEqual(added, 1)
        self.assertEqual(list(paper.competitions.all()), [pub])


class PaperBenchmarkViewsPrivacyTests(TestCase):
    def setUp(self):
        self.pub1 = CompetitionFactory(title='Public Vision Track 1', published=True)
        self.pub2 = CompetitionFactory(title='Public Vision Track 2', published=True)
        self.priv = CompetitionFactory(title='Secret Internal Benchmark', published=False)

    def test_hall_of_papers_prefetches_only_published_competitions(self):
        paper = PaperFactory(title='Linked Paper')
        paper.competitions.add(self.pub1, self.priv)

        resp = self.client.get(reverse('papers:list'))
        self.assertEqual(resp.status_code, 200)
        papers = list(resp.context['papers'])
        self.assertEqual([c.id for c in papers[0].public_competitions], [self.pub1.id])

    def test_home_page_prefetches_only_published_competitions(self):
        paper = PaperFactory(title='Home Paper')
        paper.competitions.add(self.pub1, self.priv)

        resp = self.client.get(reverse('pages:home'))
        self.assertEqual(resp.status_code, 200)
        latest = list(resp.context['latest_papers'])
        self.assertEqual([c.id for c in latest[0].public_competitions], [self.pub1.id])

    def test_hall_of_papers_has_competition_filter(self):
        linked_pub = PaperFactory(title='Linked Public Paper')
        linked_pub.competitions.add(self.pub1, self.pub2)
        linked_priv_only = PaperFactory(title='Linked Private Only Paper')
        linked_priv_only.competitions.add(self.priv)
        PaperFactory(title='Unlinked Paper')

        resp = self.client.get(reverse('papers:list'), {'has_competition': 'true'})
        self.assertEqual(resp.status_code, 200)
        papers = list(resp.context['papers'])
        self.assertEqual([p.id for p in papers], [linked_pub.id])
        self.assertEqual(resp.context['active_filter_count'], 1)


class PaperBenchmarkApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.organizer = UserFactory()
        self.other_user = UserFactory()
        self.comp = CompetitionFactory(created_by=self.organizer, published=True)
        self.p1 = PaperFactory(title='Alpha Benchmark Paper', venue='NeurIPS', is_visible=True)
        self.p2 = PaperFactory(title='Beta Followup Paper', venue='ICML', is_visible=True)
        self.hidden = PaperFactory(title='Hidden Staff Paper', is_visible=False)

    def test_papers_api_lists_and_searches_only_visible_papers(self):
        resp = self.client.get('/api/papers/', {'search': 'Alpha'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([item['id'] for item in resp.data['results']], [self.p1.id])

        resp_hidden = self.client.get('/api/papers/', {'search': 'Hidden'})
        self.assertEqual(resp_hidden.status_code, 200)
        self.assertEqual(resp_hidden.data['results'], [])

    def test_competition_detail_exposes_only_visible_papers(self):
        self.p1.competitions.add(self.comp)
        self.hidden.competitions.add(self.comp)

        resp = self.client.get(f'/api/competitions/{self.comp.id}/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([p['id'] for p in resp.data['papers']], [self.p1.id])

    def test_organizer_can_update_papers_preserving_hidden_links_without_leaking_them(self):
        self.p1.competitions.add(self.comp)
        self.hidden.competitions.add(self.comp)

        self.client.force_authenticate(user=self.organizer)
        resp = self.client.patch(
            f'/api/competitions/{self.comp.id}/',
            {'papers': [self.p2.id], 'whitelist_emails': []},
            format='json',
        )
        self.assertEqual(resp.status_code, 200)
        # PATCH response must NOT leak hidden paper IDs
        self.assertEqual(resp.data['papers'], [self.p2.id])
        linked_ids = set(self.comp.papers.values_list('id', flat=True))
        self.assertEqual(linked_ids, {self.p2.id, self.hidden.id})

        # Clearing visible papers must still preserve hidden staff links
        resp_clear = self.client.patch(
            f'/api/competitions/{self.comp.id}/',
            {'papers': [], 'whitelist_emails': []},
            format='json',
        )
        self.assertEqual(resp_clear.status_code, 200)
        self.assertEqual(resp_clear.data['papers'], [])
        self.assertEqual(set(self.comp.papers.values_list('id', flat=True)), {self.hidden.id})

        # Explicitly trying to link a hidden paper must be rejected
        resp_hidden = self.client.patch(
            f'/api/competitions/{self.comp.id}/',
            {'papers': [self.hidden.id], 'whitelist_emails': []},
            format='json',
        )
        self.assertEqual(resp_hidden.status_code, 400)

    def test_non_organizer_cannot_update_competition_papers(self):
        self.client.force_authenticate(user=self.other_user)
        resp = self.client.patch(
            f'/api/competitions/{self.comp.id}/',
            {'papers': [self.p1.id], 'whitelist_emails': []},
            format='json',
        )
        self.assertEqual(resp.status_code, 403)
