"""Shared epoch-scoped desktop chat and an opt-in isolated loopback fixture."""
from contextlib import contextmanager
import re

from .calendar_chat_http import LocalChatHTTP
from .calendar_chat_service import CalendarChatService
from .calendar_chat_sessions import ChatJournal
from .time_gateway import TimeAgentGateway


def desktop_service(owner, protection, provider, clock, enabled):
    """Keep chat decisions in an epoch-specific journal, including after restore."""
    if owner.profile_root is None or protection is None or provider is None:
        raise ValueError('active_chat_profile_required')
    epoch = owner.request('subscribe', {})['cursor']['epoch']
    if not isinstance(epoch, str) or not re.fullmatch(r'[0-9a-f]{32}', epoch):
        raise ValueError('invalid_journal_epoch')
    # Use the same layout as the snapshot inventory and restore retirement pass.
    folder = owner.profile_root / 'ai-assistant' / ('epoch-' + epoch)
    journal = ChatJournal(folder / 'sessions.sqlite3', protection)
    service = CalendarChatService(TimeAgentGateway(owner, clock), journal, provider, auto_execute=False)
    service.inference_enabled = enabled
    return service


class TimeChat:
    def __init__(self, provider, *, clock, http_token=None):
        self.provider, self.clock = provider, clock
        self.http_token = http_token
        self.http = None
        self.service = None

    @contextmanager
    def running(self, owner, protection, enabled):
        if self.service is not None:
            raise ValueError('isolated_chat_required')
        self.service = desktop_service(owner, protection, self.provider, self.clock, enabled)
        try:
            if self.http_token is not None:
                self.http = LocalChatHTTP(self.service, self.http_token, port=0)
                self.http.start()
            yield self.service
        finally:
            self.service.stopped = True
            if self.http:
                self.http.stop(wait_requests=True, timeout=None)
