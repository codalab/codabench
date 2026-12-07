## Overview
This document focuses on how to deploy the current project to the local machine or server you are on.

## Preliminary steps

As for the [minimal local installation](Codabench-Installation.md), you first need to:

1. Install docker and docker-compose (see [instructions](Codabench-Installation.md#pre-requisites))

2. Clone Codabench repository:

```sh
git clone https://github.com/codalab/codabench
```


## Modify .env file configuration

Then you need to modify the `.env` file with the relevant settings. This step is critical to have a working and secure deployment.

- Go to the folder where codabench is located (`cd codabench`)
```bash
cp .env_sample .env
cp my-postgres_sample.conf my-postgres.conf
```


Then edit the variables inside the `.env` and the `my-postgres.conf` files. You can keep the default values of `my-postgres.conf` if you don't want to change anything

### Submissions endpoint
For an online deployment, you'll need to fill in the IP address or domain name in some environment variables.

#### Using an IP address

For an online deployment using an IP address:
!!! note 
    To get the IP address of the machine. You can use one of the following commands:

    - `ifconfig -a`
    - `ip addr`
    - `ip a`
    - `hostname -I | awk '{print $1}'`
    - `nmcli -p device show`

Replace the value of IP address in the following environment variables according to your infrastructure configuration:

```ini title=".env"
SUBMISSIONS_API_URL=https://<IP ADDRESS>/api
DOMAIN_NAME=<IP ADDRESS>:80
AWS_S3_ENDPOINT_URL=http://<IP ADDRESS>:9000/
```

#### Using a domain name (DNS)

```ini title=".env"
SUBMISSIONS_API_URL=https://yourdomain.com/api
DOMAIN_NAME=yourdomain.com
AWS_S3_ENDPOINT_URL=http://yourdomain.com:9000/
```

!!! note
    `AWS_S3_ENDPOINT_URL` must point to Garage, which listens on port `3900`. To use `https://yourdomain.com` without a port, see [Secure Garage](#securing-codabench-and-garage) or the [port 443 workaround](#workaround-garage-and-django-on-the-same-machine-with-only-the-port-443-opened-to-the-external-network).

!!! tip "If you are deploying on an azure machine, then AWS_S3_ENDPOINT_URL needs to be set to an IP address that is accessible on the external network"


### Change default usernames and passwords

Set up new usernames and passwords:

```
DB_USERNAME=postgres
DB_PASSWORD=postgres
[...]
RABBITMQ_DEFAULT_USER=rabbit-username
RABBITMQ_DEFAULT_PASS=rabbit-password-you-should-change
[...]
FLOWER_BASIC_AUTH=root:password-you-should-change
[...]
#EMAIL_HOST_USER=user
#EMAIL_HOST_PASSWORD=pass
[...]
GARAGE_DEFAULT_ACCESS_KEY=testkey
GARAGE_DEFAULT_SECRET_KEY=testsecret
[...]
AWS_ACCESS_KEY_ID=testkey
AWS_SECRET_ACCESS_KEY=testsecret
```

!!! note "RabbitMQ credentials are only applied the first time RabbitMQ starts. To change them later, see [Change RabbitMQ username or password](Administrative_Procedures/RabbitMQ-Management.md#change-rabbitmq-username-or-password)."

!!! note
    `GARAGE_DEFAULT_ACCESS_KEY` / `GARAGE_DEFAULT_SECRET_KEY` are the Garage credentials, and `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` are the credentials Codabench uses to access the storage. If you use the local Garage container, both pairs must have the same values. If you use an external storage provider (e.g. AWS S3), only `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` are used.

!!! warning "It is very important to set up an SSL certificate for Public deployment"

### Configure email

By default, Codabench does not send emails: they are only printed in the `django` container logs. To send real emails (account activation, password reset, competition notifications...), uncomment and fill in the email settings in `.env` with your SMTP server details:

```ini title=".env"
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.yourprovider.com
EMAIL_HOST_USER=user
EMAIL_HOST_PASSWORD=pass
EMAIL_PORT=587
EMAIL_USE_TLS=True
DEFAULT_FROM_EMAIL="Codabench <noreply@yourdomain.com>"
SERVER_EMAIL=noreply@yourdomain.com

CONTACT_EMAIL=info@yourdomain.com
```

- `DEFAULT_FROM_EMAIL`: sender address of all emails sent by Codabench
- `SERVER_EMAIL`: sender address of error emails sent by Django
- `CONTACT_EMAIL`: contact address displayed to users on the website

!!! note
    The sender addresses must be allowed by your SMTP provider, otherwise emails will be rejected.

Restart the services after editing `.env` (`docker compose up -d`). To check that emails are sent, open a Django shell with `docker compose exec django ./manage.py shell` and run:

```python
from django.conf import settings
from django.core.mail import send_mail

send_mail(
    subject="Codabench test email",
    message="This is a test email from Codabench.",
    from_email=settings.DEFAULT_FROM_EMAIL,
    recipient_list=["you@example.com"],
)
```

If the email is not received, check the error raised in the shell and the `django` container logs.

## Open Access Permissions for following port number

If you are deploying on a Linux server, which usually has a firewall, you need to open access permissions to the following port numbers

- `5672`: rabbit mq port
- `8000`: django port
- `3900`: garage port

## Modify django-related configuration

- In the `.env` file, set `DEBUG` to `True`:
    - `DEBUG=True`

!!! note "If DEBUG is not set to true, then you will not be able to load the static resource files"

## Start service

- Execute command `docker compose up -d`
- Check if the service is started properly `docker compose ps`

```bash
codabench_compute_worker_1   "bash -c 'watchmedo …"   running      
codabench_caddy_1            "/bin/parent caddy -…"   running      0.0.0.0:80->80/tcp, :::80->80/tcp, 0.0.0.0:443->443/tcp, :::443->443/tcp, 2015/tcp
codabench_site_worker_1      "bash -c 'watchmedo …"   running      
codabench_django_1           "bash -c 'cd /app/sr…"   running      0.0.0.0:8000->8000/tcp, :::8000->8000/tcp
codabench_flower_1           "flower"                 restarting   
codabench_rabbit_1           "docker-entrypoint.s…"   running      4369/tcp, 5671/tcp, 0.0.0.0:5672->5672/tcp, :::5672->5672/tcp, 15671/tcp, 25672/tcp, 0.0.0.0:15672->15672/tcp, :::15672->15672/tcp
codabench_garage_1           "/garage server --si…"   running      0.0.0.0:3900-3903->3900-3903/tcp, [::]:3900-3903->3900-3903/tcp
codabench_db_1               "docker-entrypoint.s…"   running      0.0.0.0:5432->5432/tcp, :::5432->5432/tcp
codabench_builder_1          "docker-entrypoint.s…"   running      
codabench_redis_1            "docker-entrypoint.s…"   running      0.0.0.0:6379->6379/tcp, :::6379->6379/tcp

```

- Create the required tables in the database: `docker compose exec django ./manage.py migrate`
- Generate the required static resource files: `docker compose exec django ./manage.py collectstatic --noinput`
  
!!! tip
    You can generate mock data with `docker compose exec django ./manage.py generate_data` if you want to test the website. However, it is not recommended to do that on an installation that you intend to use for Production

## Checkout the log of the specified container

!!! tip "The following commands can help you debug"
    - `docker compose logs -f django` : checkout django container logs in the docker-compose service
    - `docker compose logs -f site_worker` :  checkout site-worker container logs in the docker-compose service
    - `docker compose logs -f compute_worker` : checkout compute-worker container logs in the docker-compose service
    - `docker compose logs -f garage` : checkout garage container logs in the docker-compose service
    
    You can also use `docker compose logs -f` to get the logs of all the containers.

## Stop service

- Execute command `docker compose down --volumes`

## Disabling docker containers on production

To override settings on your production server, create a `docker-compose.override.yml` in the `codabench` root directory.
If on your production server, you are using remote Garage or another cloud storage provider then you don't need the **garage** container.
If you have already buckets available for your s3 storage, you don't need **createbuckets** container.
Therefore, you should disable garage and createbuckets and set_cors containers. You may also want to disable the compute worker that is contained in the main server compute, to keep only remote compute workers.

Add this to your `docker-compose.override.yml`:

```yaml title="docker-compose.override.yml"
services:
  compute_worker:
    command: "/bin/true"
  garage:
    restart: "no"
    command: "/bin/true"
  createbuckets:
    entrypoint: "/bin/true"
    restart: "no"
    depends_on:
      garage:
        condition: service_started
```

!!! warning
    This will force the following containers to exit on start:

      - Compute Worker
      - Garage
      - CreateBuckets
  
    If you need one of these then remove the corresponding lines from the file before launching



## Link compute workers to default queue

The default queue of the platform runs all jobs, except when a custom queue is specified by the competition or benchmark.
By default, the compute worker of the default queue is a docker container run by the main VM. If your server is used by many users and receives several submissions per day, it is recommended to use separate compute workers and to link them to the default queue.

To set up a compute worker, follow this [guide](../Organizers/Running_a_benchmark/Compute-Worker-Management---Setup.md)

In the `.env` file of the compute worker, the `BROKER_URL` should reflect settings of the `.env` file of the platform:

```bash title=".env"
BROKER_URL=pyamqp://<RABBITMQ_DEFAULT_USER>:<RABBITMQ_DEFAULT_PASS>@<DOMAIN_NAME>:<RABBITMQ_PORT>/
HOST_DIRECTORY=/codabench
BROKER_USE_SSL=True
```


## Personalize Main Banner
The main banner on the Codabench home page shows 3 organization logos

- [LISN](https://www.lisn.upsaclay.fr/)
- [Université Paris-Saclay](https://www.universite-paris-saclay.fr/)
- [CNRS](https://www.cnrs.fr/)

![](_attachments/home_page_logos.png)

You can update these by:

1. Replacing the logos in `src/static/img/` folder
2. Updating the code in `src/templates/components/supported_by_banner.html` to point to the right websites of your organizations

!!! tip
    Now that your instance is up and running, consider registering it with `codabench.org` as an [External Competitions](External-Competitions.md) platform. Once registered, your instance's public competitions are also listed on `codabench.org`'s own External Competitions page, giving them more visibility. See the [registration instructions](External-Competitions.md#registering-your-platform) for details.

## Frequently asked questions (FAQs)

### Invalid HTTP method

Exception detail (by using `docker logs -f django`)

```java
Traceback (most recent call last):
  File "/usr/local/lib/python3.8/site-packages/uvicorn/protocols/http/httptools_impl.py", line 165, in data_received
    self.parser.feed_data(data)
  File "httptools/parser/parser.pyx", line 193, in httptools.parser.parser.HttpParser.feed_data
httptools.parser.errors.HttpParserInvalidMethodError: invalid HTTP method
[2021-02-09 06:58:58 +0000] [14] [WARNING] Invalid HTTP request received.
Traceback (most recent call last):
  File "/usr/local/lib/python3.8/site-packages/uvicorn/protocols/http/httptools_impl.py", line 165, in data_received
    self.parser.feed_data(data)
  File "httptools/parser/parser.pyx", line 193, in httptools.parser.parser.HttpParser.feed_data
httptools.parser.errors.HttpParserInvalidMethodError: invalid HTTP method
```

![image](../_attachments/113236785-28cc4900-92d8-11eb-8b2d-bbec05090788_17528513112217138.png)

Solution

- First, modify the `.env` file and set `DJANGO_SETTINGS_MODULE=settings.develop`

- Then, restart services by using following docker-compose command

```bash
docker compose down --volumes
docker compose up -d
```

### Missing static resources (css/js)

Solution: Set `DEBUG=True` in the `.env` file, then restart the services with `docker compose up -d`.

### CORS Error (could not upload bundle)

Exception detail (by checking Google Chrome developer tools)

```java
botocore.exceptions.EndpointConnectionError: Could not connect to the endpoint URL: "http://docker.for.mac.localhost:9000/private/dataset/2021-02-18-1613624215/24533cfc523e/competition.zip"
```

Solution: Set AWS_S3_ENDPOINT_URL to an address that is accessible to the external network

- `nano codabench/.env`

![image](../_attachments/113236903-66c96d00-92d8-11eb-9186-2fac1b0a6918_17528513113931694.png)

Make sure the IP address and port number are accessible from the external network. You can check this by:

- `telnet {ip-address-filling-in AWS_S3_ENDPOINT_URL} {port-filling-in AWS_S3_ENDPOINT_URL}`
- Make sure the firewall is open on port 3900


### Compute worker execution with insufficient privileges

This issue may be encountered when starting a docker container in a compute worker, the problem is caused by the installation of snap docker (if you are using Ubuntu).

Solution

- Uninstall snap docker
- Install the official version of docker

## Securing Codabench and Garage
Codabench uses [Caddy](https://caddyserver.com/) to manage HTTPS and to secure Codabench. What you need is a valid DNS pointed towards the IP address of your instance.

Here is the Garage documentation to set up a reverse proxy : [https://garagehq.deuxfleurs.fr/documentation/cookbook/reverse-proxy/](https://garagehq.deuxfleurs.fr/documentation/cookbook/reverse-proxy/)

## Workaround: Garage and Django on the same machine with only the port 443 opened to the external network.

The S3 API signature calculation algorithm does not support proxy schemes where you host the Garage Server API such as example.net/s3/.

However, we can set the same URL for garage and django site and configure a proxy for each bucket in the Caddyfile :
```ini
DOMAIN_NAME=https://mysite.com
AWS_S3_ENDPOINT_URL=https://mysite.com
```

Caddyfile : 
```
    @dynamic {
        not path /static/* /media/* /{$AWS_STORAGE_BUCKET_NAME}* /{$AWS_STORAGE_PRIVATE_BUCKET_NAME}* /ui*
    }
    reverse_proxy @dynamic django:8000 

    @min_bucket {
      path /{$AWS_STORAGE_BUCKET_NAME}* /{$AWS_STORAGE_PRIVATE_BUCKET_NAME}*
    }
    reverse_proxy @min_bucket garage:3900
```

## Codabench Instance behind a reverse proxy
If you put your instance behind a reverse proxy and want that proxy to contact the instance via http or https, your `DOMAIN_NAME` might not be reachable from the outside. In this case, you can set `DOMAIN_NAME` as your internal domain name, used by the reverse proxy, and `EXTERNAL_DOMAIN_NAME` as the domain name that is known on external networks (like the internet).
