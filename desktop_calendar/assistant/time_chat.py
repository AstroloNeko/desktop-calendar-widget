"""Opt-in, source-only chat and loopback adapters for an isolated time session."""
from contextlib import contextmanager

from .calendar_chat_http import LocalChatHTTP
from .calendar_chat_protocol import fingerprint
from .calendar_chat_service import CalendarChatService
from .calendar_chat_sessions import ChatJournal
from .time_gateway import TimeAgentGateway


class TimeChat:
    def __init__(self, provider, *, clock, http_token=None):
        self.provider, self.clock = provider, clock
        self.http_token = http_token
        self.http = None
        self.service = None

    @contextmanager
    def running(self, owner, protection, enabled):
        if owner.isolated_root is None or protection is None or self.service is not None or self.provider is None:
            raise ValueError('isolated_chat_required')
        token = owner.request('subscribe', {})['cursor']
        # Pending authorizations and their operation receipts belong to one epoch.
        folder = owner.isolated_root / 'ai-assistant'
        journal = ChatJournal(folder / ('time-' + fingerprint(token['epoch']) + '.sqlite3'), protection)
        gateway = TimeAgentGateway(owner, self.clock)
        self.service = CalendarChatService(gateway, journal, self.provider, auto_execute=False)
        self.service.inference_enabled = enabled
        try:
            if self.http_token is not None:
                self.http = LocalChatHTTP(self.service, self.http_token, port=0)
                self.http.start()
            yield self.service
        finally:
            self.service.stopped = True
            if self.http:
                self.http.stop(wait_requests=True, timeout=None)
