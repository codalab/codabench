from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class Migration(migrations.Migration):

    atomic = False

    dependencies = [
        ('competitions', '0071_merge_20261113_1233'),
    ]

    operations = [
        AddIndexConcurrently(
            model_name='submission',
            index=models.Index(
                fields=['-created_when', '-id'],
                condition=models.Q(is_soft_deleted=False),
                name='sub_active_created_idx',
            ),
        ),
    ]
