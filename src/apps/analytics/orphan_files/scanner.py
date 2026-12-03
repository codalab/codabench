from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta

from django.utils import timezone

from .references import collect_file_references
from .storage import (
    get_scan_prefixes_by_bucket,
    iter_managed_objects,
    StorageObject,
)


@dataclass
class StorageMetrics:
    scanned_count: int = 0
    scanned_size: int = 0

    referenced_count: int = 0
    referenced_size: int = 0

    orphaned_count: int = 0
    orphaned_size: int = 0

    recent_unreferenced_count: int = 0
    recent_unreferenced_size: int = 0

    missing_count: int = 0

    largest_orphaned_size: int = 0

    def add_object(self, obj, category):

        self.scanned_count += 1
        self.scanned_size += obj.size

        count_field = f"{category}_count"
        size_field = f"{category}_size"

        setattr(
            self,
            count_field,
            getattr(self, count_field) + 1,
        )

        setattr(
            self,
            size_field,
            getattr(self, size_field) + obj.size,
        )

        if category == "orphaned":
            self.largest_orphaned_size = max(
                self.largest_orphaned_size,
                obj.size,
            )


@dataclass
class ScanResult:
    referenced_count: int = 0
    referenced_size: int = 0

    orphaned: list[StorageObject] = field(
        default_factory=list
    )

    recent_unreferenced: list[StorageObject] = field(
        default_factory=list
    )

    missing: dict[str, set[str]] = field(
        default_factory=lambda: defaultdict(set)
    )

    scanned_count: int = 0
    scanned_size: int = 0

    metrics: StorageMetrics = field(
        default_factory=StorageMetrics
    )

    by_bucket: dict[str, StorageMetrics] = field(
        default_factory=dict
    )

    by_prefix: dict[str, StorageMetrics] = field(
        default_factory=dict
    )


def resolve_object_prefix(key, prefixes):

    return next(
        (
            prefix
            for prefix in prefixes
            if key.startswith(prefix)
        ),
        None,
    )


def scan_orphan_files(
    grace_period_days=7,
    page_size=1000,
    heartbeat=None,
    prefix=None,
):
    """
    Compare PostgreSQL FileField references with S3 objects.

    Collect storage metrics globally, per bucket and per prefix.

    Read-only scan:
      - No database modifications
      - No S3 modifications
      - No file downloads
    """

    if grace_period_days < 0:
        raise ValueError(
            "grace_period_days must be >= 0"
        )

    if heartbeat is not None:
        heartbeat()

    allowed_prefixes = get_scan_prefixes_by_bucket(
        prefix
    )

    references = collect_file_references(
        prefix=prefix,
        heartbeat=heartbeat,
    )

    remaining = {}

    for bucket, keys in references.items():

        if bucket not in allowed_prefixes:
            continue

        remaining[bucket] = set()

        for key in keys:

            if heartbeat is not None:
                heartbeat()

            if any(
                key.startswith(allowed_prefix)
                for allowed_prefix in allowed_prefixes[bucket]
            ):
                remaining[bucket].add(key)

    cutoff = timezone.now() - timedelta(
        days=grace_period_days
    )

    result = ScanResult()

    # Initialize empty buckets and prefixes as well.
    for bucket, prefixes in allowed_prefixes.items():

        result.by_bucket[bucket] = StorageMetrics()

        for managed_prefix in prefixes:

            result.by_prefix.setdefault(
                managed_prefix,
                StorageMetrics(),
            )

    for obj in iter_managed_objects(
        page_size=page_size,
        prefix=prefix,
    ):

        if heartbeat is not None:
            heartbeat()

        object_prefix = resolve_object_prefix(
            obj.key,
            allowed_prefixes[obj.bucket],
        )

        if object_prefix is None:
            raise ValueError(
                f"Unexpected object outside scan scope: "
                f"{obj.bucket}/{obj.key}"
            )

        bucket_references = remaining.get(obj.bucket)

        if (
            bucket_references is not None
            and obj.key in bucket_references
        ):

            category = "referenced"

            bucket_references.remove(obj.key)

        elif obj.last_modified > cutoff:

            category = "recent_unreferenced"

            result.recent_unreferenced.append(obj)

        else:

            category = "orphaned"

            result.orphaned.append(obj)

        result.metrics.add_object(
            obj,
            category,
        )

        result.by_bucket[obj.bucket].add_object(
            obj,
            category,
        )

        result.by_prefix[object_prefix].add_object(
            obj,
            category,
        )

    for bucket, keys in remaining.items():

        for key in keys:

            if heartbeat is not None:
                heartbeat()

            result.missing[bucket].add(key)

            result.metrics.missing_count += 1

            result.by_bucket[bucket].missing_count += 1

            object_prefix = resolve_object_prefix(
                key,
                allowed_prefixes[bucket],
            )

            if object_prefix is not None:

                result.by_prefix[
                    object_prefix
                ].missing_count += 1

    # Preserve compatibility with existing consumers.
    result.scanned_count = result.metrics.scanned_count
    result.scanned_size = result.metrics.scanned_size

    result.referenced_count = (
        result.metrics.referenced_count
    )

    result.referenced_size = (
        result.metrics.referenced_size
    )

    if heartbeat is not None:
        heartbeat()

    return result
