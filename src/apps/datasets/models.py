import uuid
import botocore

import botocore.exceptions
from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils.timezone import now
from decimal import Decimal

from utils.data import PathWrapper
from utils.storage import BundleStorage
from competitions.models import Competition


import logging
logger = logging.getLogger(__name__)


class Data(models.Model):
    """Data models are unqiue based on name + created_by. If no name is given, then there is no uniqueness to enforce"""

    # It's useful to have these defaults map to the YAML names for these, like `scoring_program`
    INGESTION_PROGRAM = 'ingestion_program'
    INPUT_DATA = 'input_data'
    PUBLIC_DATA = 'public_data'
    REFERENCE_DATA = 'reference_data'
    SCORING_PROGRAM = 'scoring_program'
    STARTING_KIT = 'starting_kit'
    COMPETITION_BUNDLE = 'competition_bundle'
    SUBMISSION = 'submission'
    SOLUTION = 'solution'

    TYPES = (
        (INGESTION_PROGRAM, 'Ingestion Program',),
        (INPUT_DATA, 'Input Data',),
        (PUBLIC_DATA, 'Public Data',),
        (REFERENCE_DATA, 'Reference Data',),
        (SCORING_PROGRAM, 'Scoring Program',),
        (STARTING_KIT, 'Starting Kit',),
        (COMPETITION_BUNDLE, 'Competition Bundle',),
        (SUBMISSION, 'Submission',),
        (SOLUTION, 'Solution',),
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    created_when = models.DateTimeField(default=now)
    name = models.CharField(max_length=255, null=True, blank=True)
    type = models.CharField(max_length=64, choices=TYPES)
    description = models.TextField(null=True, blank=True)
    data_file = models.FileField(
        upload_to=PathWrapper('dataset'),
        storage=BundleStorage,
        null=True,
        blank=True
    )
    key = models.UUIDField(default=uuid.uuid4, blank=True, unique=True)
    is_public = models.BooleanField(default=False)
    upload_completed_successfully = models.BooleanField(default=False)
    file_size = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True, help_text="Size in Bytes")  # in Bytes

    # This is true if the Data model was created as part of unpacking a competition. Competition bundles themselves
    # are NOT marked True, since they are not created by unpacking!
    was_created_by_competition = models.BooleanField(default=False)

    competition = models.ForeignKey(Competition, on_delete=models.CASCADE, null=True, related_name='submission')
    file_name = models.CharField(max_length=64, default="")

    is_verified = models.BooleanField(default=False)
    downloads = models.PositiveIntegerField(default=0)
    license = models.CharField(max_length=128, null=True, blank=True)

    def get_download_url(self):
        return reverse('datasets:download', kwargs={'key': self.key})

    def save(self, *args, **kwargs):
        if self.data_file and (not self.file_size or self.file_size == -1):
            try:
                # save file size in bytes
                # self.data_file.size returns bytes
                self.file_size = self.data_file.size
            except TypeError:
                # -1 indicates an error
                self.file_size = Decimal(-1)
            except botocore.exceptions.ClientError:
                # file might not exist in the storage
                logger.warning(f"The data_file of Data id={self.id} does not exist in the storage. data_file and file_size has been cleared")
                self.file_size = Decimal(0)
                self.data_file = None

        if not self.name:
            self.name = f"{self.created_by.username} - {self.type}"
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        """
        Deletes this dataset and its file with DatasetDeleter.
        Why: so a single delete and a bulk delete work the same way.
        """
        # Imported here, not at the top.
        # Because dataset_deletion imports Data, so an import at the top would be circular.
        from datasets.dataset_deletion import DatasetDeleter
        DatasetDeleter(Data.objects.filter(pk=self.pk)).delete()

    @property
    def in_use(self):
        qs = Competition.objects.order_by()

        competition_ids = qs.filter(
            phases__tasks__ingestion_program=self
        ).values_list('pk', flat=True).union(
            qs.filter(
                phases__tasks__input_data=self
            ).values_list('pk', flat=True),
            qs.filter(
                phases__tasks__reference_data=self
            ).values_list('pk', flat=True),
            qs.filter(
                phases__tasks__scoring_program=self
            ).values_list('pk', flat=True),
            qs.filter(
                phases__starting_kit=self
            ).values_list('pk', flat=True),
            qs.filter(
                phases__public_data=self
            ).values_list('pk', flat=True),
        )

        return Competition.objects.filter(
            pk__in=competition_ids
        ).values('pk', 'title').distinct()

    def __str__(self):
        return f'{self.name}({self.id})'
