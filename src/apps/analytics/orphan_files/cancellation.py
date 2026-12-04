from time import monotonic

from django.utils import timezone

from analytics.models import OrphanFilesJob


class OrphanJobCancelled(Exception):
    """
    Raised when an orphan files job cancellation is detected.
    """


class OrphanJobCancellation:
    """
    Cooperative cancellation and persistent heartbeat.

    PostgreSQL remains the source of truth for job status.
    """

    def __init__(
        self,
        job_id,
        check_interval=1,
        heartbeat_interval=30,
    ):
        self.job_id = job_id
        self.check_interval = check_interval
        self.heartbeat_interval = heartbeat_interval

        self.last_check = float("-inf")
        self.last_heartbeat = monotonic()

    def check(self, force=False, update_heartbeat=True):

        now = monotonic()

        if (
            not force
            and now - self.last_check < self.check_interval
        ):
            return

        self.last_check = now

        status = OrphanFilesJob.objects.values_list(
            "status",
            flat=True,
        ).get(pk=self.job_id)

        if status in (
            OrphanFilesJob.Status.CANCELLING,
            OrphanFilesJob.Status.CANCELLED,
        ):
            raise OrphanJobCancelled(
                "Job cancellation requested"
            )

        if status not in (
            OrphanFilesJob.Status.STARTED,
            OrphanFilesJob.Status.PROGRESS,
        ):
            raise RuntimeError(
                f"Unexpected orphan job status: {status}"
            )

        if (
            update_heartbeat
            and now - self.last_heartbeat
            >= self.heartbeat_interval
        ):
            OrphanFilesJob.objects.filter(
                pk=self.job_id,
                status__in=[
                    OrphanFilesJob.Status.STARTED,
                    OrphanFilesJob.Status.PROGRESS,
                    OrphanFilesJob.Status.CANCELLING,
                ],
            ).update(
                heartbeat_at=timezone.now(),
            )

            self.last_heartbeat = now
