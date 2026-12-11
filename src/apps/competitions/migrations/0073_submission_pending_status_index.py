from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class Migration(migrations.Migration):

    atomic = False

    dependencies = [
        ('competitions', '0072_submission_active_created_index'),
    ]

    operations = [
        AddIndexConcurrently(
            model_name='submission',
            index=models.Index(
                fields=['status'],
                condition=models.Q(
                    is_soft_deleted=False,
                    status__in=[
                        'Submitting',
                        'Submitted',
                        'Preparing',
                        'Running',
                        'Scoring',
                    ],
                ),
                name='sub_pending_status_idx',
            ),
        ),
    ]
