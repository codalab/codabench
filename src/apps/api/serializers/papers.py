from rest_framework import serializers

from papers.models import Paper


class PaperSummarySerializer(serializers.ModelSerializer):
    authors_summary = serializers.CharField(read_only=True)

    class Meta:
        model = Paper
        fields = (
            'id',
            'doi',
            'title',
            'authors_summary',
            'venue',
            'publication_date',
            'url',
            'pdf_url',
        )
