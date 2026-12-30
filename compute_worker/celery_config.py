import os
import ssl

broker_url = os.environ.get('COMPUTE_WORKER_RABBIT_URL')
COMPUTE_WORKER_USE_SSL = os.environ.get('COMPUTE_WORKER_USE_SSL', "false").lower()
if COMPUTE_WORKER_USE_SSL != 'false':
    broker_use_ssl = {
        "cert_reqs": ssl.CERT_NONE,
    }
worker_concurrency = 1
worker_prefetch_multiplier = 1
task_acks_late = True
