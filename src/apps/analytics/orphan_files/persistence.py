from itertools import islice

from analytics.models import OrphanFileCandidate
from django.db.models import Count, Sum
from .reports import serialize_object
from .storage import get_allowed_prefixes
from .cleanup import filter_candidates_by_prefix


def save_scan_candidates(scan_job, orphaned_objects, batch_size=5000, heartbeat=None):
    """
    Persist orphaned objects in PostgreSQL using batched inserts.
    """

    candidates = (
        OrphanFileCandidate(
            scan=scan_job,
            bucket=obj.bucket,
            key=obj.key,
            size=obj.size,
            last_modified=obj.last_modified,
            etag=obj.etag,
        )
        for obj in orphaned_objects
    )

    while True:

        if heartbeat is not None:
            heartbeat()

        batch = list(islice(candidates, batch_size))

        if not batch:
            break

        OrphanFileCandidate.objects.bulk_create(
            batch,
            batch_size=batch_size,
        )

    if heartbeat is not None:
        heartbeat()


def get_cleanup_metrics(candidates):
    """
    Aggregate persisted candidate outcomes.

    No S3 request is performed.
    """
    grouped = (
        candidates
        .order_by()
        .values("status")
        .annotate(
            count=Count("id"),
            size=Sum("size"),
        )
    )

    metrics = {
        "pending_count": 0,
        "pending_size": 0,
        "deleted_count": 0,
        "deleted_size": 0,
        "skipped_count": 0,
        "skipped_size": 0,
        "failed_count": 0,
        "failed_size": 0,
    }

    for row in grouped:
        candidate_status = row["status"].lower()
        metrics[f"{candidate_status}_count"] = (
            row["count"]
        )
        metrics[f"{candidate_status}_size"] = (
            row["size"] or 0
        )
    metrics["remaining_count"] = (
        metrics["pending_count"]
        + metrics["failed_count"]
    )
    metrics["remaining_size"] = (
        metrics["pending_size"]
        + metrics["failed_size"]
    )
    metrics["processed_count"] = (
        metrics["deleted_count"]
        + metrics["skipped_count"]
    )
    metrics["processed_size"] = (
        metrics["deleted_size"]
        + metrics["skipped_size"]
    )
    return metrics


def get_current_scan_result(scan_job):
    """
    Return the original scan report with current
    cleanup metrics and remaining candidates.

    No S3 request is performed.
    """
    if not scan_job.result:
        return None

    result = dict(scan_job.result)
    original_summary = dict(result["summary"])

    summary = dict(original_summary)

    all_candidates = filter_candidates_by_prefix(
        scan_job.candidates.all(),
        scan_job.prefix,
    )

    cleanup_summary = get_cleanup_metrics(
        all_candidates
    )

    candidates = all_candidates.filter(
        status__in=[
            OrphanFileCandidate.Status.PENDING,
            OrphanFileCandidate.Status.FAILED,
        ]
    )
    summary["orphaned_count"] = (
        cleanup_summary["remaining_count"]
    )
    summary["orphaned_size"] = (
        cleanup_summary["remaining_size"]
    )
    scanned_count = original_summary.get(
        "scanned_count",
        0,
    )
    scanned_size = original_summary.get(
        "scanned_size",
        0,
    )
    summary["orphaned_count_ratio"] = (
        round(
            summary["orphaned_count"]
            / scanned_count * 100,
            2,
        )
        if scanned_count
        else 0
    )
    summary["orphaned_size_ratio"] = (
        round(
            summary["orphaned_size"]
            / scanned_size * 100,
            2,
        )
        if scanned_size
        else 0
    )
    summary["average_orphaned_size"] = (
        summary["orphaned_size"]
        // summary["orphaned_count"]
        if summary["orphaned_count"]
        else 0
    )

    largest = (
        candidates
        .order_by("-size")
        .values_list("size", flat=True)
        .first()
    )

    summary["largest_orphaned_size"] = largest or 0

    prefixes = (
        [scan_job.prefix]
        if scan_job.prefix is not None
        else get_allowed_prefixes()
    )

    orphaned_by_prefix = {}
    cleanup_by_prefix = {}

    for prefix in prefixes:
        prefix_candidates = filter_candidates_by_prefix(
            all_candidates,
            prefix,
        )
        prefix_metrics = get_cleanup_metrics(
            prefix_candidates
        )
        cleanup_by_prefix[prefix] = prefix_metrics
        orphaned_by_prefix[prefix] = {
            "count": prefix_metrics["remaining_count"],
            "size": prefix_metrics["remaining_size"],
        }

    cleanup_by_bucket = {}

    buckets = (
        all_candidates
        .order_by()
        .values_list("bucket", flat=True)
        .distinct()
    )
    bucket_names = set(buckets)
    bucket_names.update(
        (result.get("by_bucket") or {}).keys()
    )

    for bucket in sorted(bucket_names):

        cleanup_by_bucket[bucket] = get_cleanup_metrics(
            all_candidates.filter(bucket=bucket)
        )

    preview_limit = result.get(
        "preview_limit",
        100,
    )

    result["prefix"] = scan_job.prefix
    result["original_summary"] = original_summary
    result["summary"] = summary
    result["cleanup_summary"] = cleanup_summary
    result["cleanup_by_prefix"] = cleanup_by_prefix
    result["cleanup_by_bucket"] = cleanup_by_bucket
    result["orphaned_by_prefix"] = orphaned_by_prefix
    result["orphaned_preview"] = [
        serialize_object(candidate)
        for candidate in candidates.order_by("id")[
            :preview_limit
        ]
    ]

    return result
