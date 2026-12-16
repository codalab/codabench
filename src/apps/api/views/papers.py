from rest_framework.filters import SearchFilter
from rest_framework.permissions import AllowAny
from rest_framework.viewsets import ReadOnlyModelViewSet

from api.pagination import BasicPagination
from api.serializers.papers import PaperSummarySerializer
from papers.models import Paper


class PaperViewSet(ReadOnlyModelViewSet):
    queryset = Paper.objects.filter(is_visible=True)
    serializer_class = PaperSummarySerializer
    permission_classes = (AllowAny,)
    pagination_class = BasicPagination
    filter_backends = (SearchFilter,)
    search_fields = ('title', 'authors', 'venue', 'doi')
