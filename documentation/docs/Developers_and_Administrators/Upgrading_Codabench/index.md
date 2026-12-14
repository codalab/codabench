## Upgrade Codabench

Run these commands for every upgrade. They put the site in maintenance mode, back up the database (optional, but recommended), pull the new version, rebuild and restart the containers, apply the Django migrations and collect the static files:

```sh
cd codabench
touch maintenance_mode/maintenance.on
./bin/pg_dump.py  # Optional: back up the database
git pull
docker compose pull && docker compose up -d
rm maintenance_mode/maintenance.on
```

Then check the manual interventions below for every version between yours and the new one, and apply them in order.

## Upgrade compute workers

Some versions also change the compute worker. In that case, upgrade every compute worker connected to your instance, for the default queue and for custom queues.

Before upgrading a worker, check that no submission is running on it:

```sh
docker ps
```

**Docker** (worker started with `docker compose`, as described in [Compute Worker Management & Setup](../../Organizers/Running_a_benchmark/Compute-Worker-Management---Setup.md)). In the folder containing the worker's `docker-compose.yml`:

```sh
docker compose down
docker compose pull
docker compose up -d
```

If your `docker-compose.yml` pins an image tag instead of `latest`, change it to the new version first.

**Podman** (worker started with `run_podman.sh`, as described in [Compute Worker Management with Podman](../../Organizers/Running_a_benchmark/Compute-Worker-Management---Setup.md#requirements-podman)):

```sh
podman stop compute_worker && podman rm compute_worker
podman pull codalab/codabench-compute-worker:latest
./run_podman.sh
```

!!! note
    Old workers started with `docker run`, or using the old `codalab/competitions-v2-compute-worker` image, should be replaced by a worker set up as described in [Compute Worker Management & Setup](../../Organizers/Running_a_benchmark/Compute-Worker-Management---Setup.md).

## Manual interventions

Manual interventions needed depending on which version you are upgrading from:

- [Upgrade RabbitMQ](Upgrade-RabbitMQ.md) (version < 1.0.0)
- [Upgrade compute workers](#upgrade-compute-workers) (version < 1.3.1)
- [Create new logos for each competition](Create-new-logos-for-each-competition.md) (version < 1.4.1)
- [Add line into `.env` for default queue worker duration](Add-line-into-.env-for-default-queue-worker-duration.md) (version < 1.7.0)
- [Uncomment a line in your `.env` file](Uncomment-a-line-in-your-.env-file.md) (version < 1.8.0)
- [Move the last storage_inconsistency files from logs folder to var logs folder](Move-the-last-storage_inconsistency-files-from--logs-folder-to--var-logs--folder.md) (version < 1.12.0)
- [Submissions and Participants Counts](Submissions-and-Participants-Counts.md) (version < 1.14.0)
- [Homepage counters](Homepage-counters.md) (version < 1.15.0)
- [Database size Fix](Database-size-fixes.md) (version < 1.18.0)
- [Upgrade compute workers](#upgrade-compute-workers) for Django 3.0 (version < 1.20.0)
- [Minio image](Minio-image.md) and [upgrade compute workers](#upgrade-compute-workers) (version < 1.21.1)
- [Docker-py](Docker-py.md) and [upgrade compute workers](#upgrade-compute-workers) (version < 1.22.0)
- [Django 4.2](Django-4.md) (version < 1.23.0)
- [Postgres 18](Postgres-18.md) (version < 1.24.0)
- [Add `DEFAULT_FROM_EMAIL` in your `.env` file](Add-DEFAULT_FROM_EMAIL-in-your-.env-file.md) (version < 1.26.0)
- [RabbitMQ feature flags](RabbitMQ-feature-flags.md) (version < 1.28.0, recommended)
- [Users queue limit](Users-queue-limit.md) (version < 1.31.0)
- [Default tags](Default-tags.md) (version < 1.37.0)
- [Lowercase emails](Lowercase-emails.md) and [upgrade compute workers](#upgrade-compute-workers) (version < 1.38.0)
- [Updated default tags](Updated-default-tags.md) (version < 1.39.0)
