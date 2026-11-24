"""HTTP / WebSocket routes. Thin: parse the request, call the agent or a service, stream the result."""

from . import chat, command, health, speech, voice, fiches, coach

routers = [health.router, chat.router, command.router, speech.router, voice.router, fiches.router, coach.router]
