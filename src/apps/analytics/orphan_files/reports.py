import json

from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from itertools import islice


def serialize_object(obj):

    return {
        "bucket": obj.bucket,
        "key": obj.key,
        "size": obj.size,
        "last_modified": obj.last_modified.isoformat(),
    }


def serialize_metrics(metrics):
    return asdict(metrics)


def build_report(result, grace_period_days, preview_limit=None):
    missing = list(islice(
        (
            {
                "bucket": bucket,
                "key": key,
            }
            for bucket, keys in sorted(result.missing.items())
            for key in sorted(keys)
        ),
        preview_limit,
    ))

    return {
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
        "orphaned": [
            serialize_object(obj)
            for obj in result.orphaned[:preview_limit]
        ],
        "recent_unreferenced": [
            serialize_object(obj)
            for obj in result.recent_unreferenced[:preview_limit]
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
