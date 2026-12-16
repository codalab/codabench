import re

import pypdfium2 as pdfium

from competitions.models import Competition

COMPETITION_URL = re.compile(r'\bcodabench\.org/competitions/(\d+)\b', re.IGNORECASE)


def extract_competition_ids_from_text(text):
    """Extract Codabench competition IDs referenced by URL in text."""
    return {int(i) for i in COMPETITION_URL.findall(text)}


def extract_competition_ids_from_pdf(pdf_bytes):
    """Extract Codabench competition IDs from PDF page text and uncompressed /URI links."""
    pdf = pdfium.PdfDocument(pdf_bytes)
    try:
        text = '\n'.join(page.get_textpage().get_text_range() for page in pdf)
    finally:
        pdf.close()
    raw = pdf_bytes.decode('latin-1', errors='ignore')
    return extract_competition_ids_from_text(text) | extract_competition_ids_from_text(raw)


def match_paper_competitions(paper, pdf_bytes):
    """Link published competitions whose URL appears in the PDF. Returns count added."""
    ids = extract_competition_ids_from_pdf(pdf_bytes)
    new = list(Competition.objects.filter(id__in=ids, published=True).exclude(papers=paper))
    paper.competitions.add(*new)
    return len(new)
