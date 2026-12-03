import json

from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from analytics.models import StorageUsageHistory


def serialize_object(obj):

    return {
        "bucket": obj.bucket,
        "key": obj.key,
        "size": obj.size,
        "last_modified": obj.last_modified.isoformat(),
    }


def percentage(value, total):

    if not total:
        return 0.0

    return round(
        value / total * 100,
        2,
    )


def serialize_metrics(metrics):

    result = asdict(metrics)

    result["orphaned_count_ratio"] = percentage(
        metrics.orphaned_count,
        metrics.scanned_count,
    )

    result["orphaned_size_ratio"] = percentage(
        metrics.orphaned_size,
        metrics.scanned_size,
    )

    result["referenced_size_ratio"] = percentage(
        metrics.referenced_size,
        metrics.scanned_size,
    )

    result["recent_unreferenced_size_ratio"] = percentage(
        metrics.recent_unreferenced_size,
        metrics.scanned_size,
    )

    result["average_object_size"] = (
        metrics.scanned_size // metrics.scanned_count
        if metrics.scanned_count
        else 0
    )

    result["average_orphaned_size"] = (
        metrics.orphaned_size // metrics.orphaned_count
        if metrics.orphaned_count
        else 0
    )

    return result


def get_bucket_usage(bucket_names):
    """
    Retrieve the latest available Analytics measurement.

    StorageUsageHistory.total_usage is expressed in KiB.
    Returned sizes are expressed in bytes.
    """

    result = {}

    for bucket_name in bucket_names:

        measurement = (
            StorageUsageHistory.objects
            .filter(
                bucket_name=bucket_name,
                total_usage__isnull=False,
            )
            .order_by("-at_date", "-pk")
            .first()
        )

        result[bucket_name] = {
            "total_size": (
                int(measurement.total_usage * 1024)
                if measurement is not None
                else None
            ),
            "measured_at": (
                measurement.at_date.isoformat()
                if measurement is not None
                else None
            ),
            "source": "storage_usage_history",
        }

    return result


def build_report(result, grace_period_days):

    missing = [
        {
            "bucket": bucket,
            "key": key,
        }
        for bucket, keys in sorted(result.missing.items())
        for key in sorted(keys)
    ]

    return {
        "report_version": 2,

        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),

        "grace_period_days": grace_period_days,

        "summary": serialize_metrics(
            result.metrics
        ),

        "by_bucket": {
            bucket: serialize_metrics(metrics)
            for bucket, metrics in result.by_bucket.items()
        },

        "by_prefix": {
            prefix: serialize_metrics(metrics)
            for prefix, metrics in result.by_prefix.items()
        },

        "bucket_usage": get_bucket_usage(
            result.by_bucket.keys()
        ),

        "orphaned": [
            serialize_object(obj)
            for obj in result.orphaned
        ],

        "recent_unreferenced": [
            serialize_object(obj)
            for obj in result.recent_unreferenced
        ],

        "missing": missing,
    }


def save_json_report(report, output_path):

    path = Path(output_path)

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with path.open("x", encoding="utf-8") as file:

        json.dump(
            report,
            file,
            indent=2,
            ensure_ascii=False,
        )

    return path
