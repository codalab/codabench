import os

import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'settings.develop')
django.setup()

# Django components must be imported after django.setup() - ignore flake8 import order
from channels.auth import AuthMiddlewareStack
from channels.routing import ProtocolTypeRouter, URLRouter
from django.core.asgi import get_asgi_application

import routing

application = ProtocolTypeRouter(
	{
		'http': get_asgi_application(),
		'websocket': AuthMiddlewareStack(URLRouter(routing.websocket_urlpatterns)),
	}
)
