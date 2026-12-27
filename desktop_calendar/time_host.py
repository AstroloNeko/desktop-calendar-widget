"""Desktop service composition on one admitted time owner. No profile selection here."""
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from calendar_runtime import DesktopServices
from .assistant.llm_provider import AIConfiguration
from .assistant.time_chat import desktop_service
from .reminders.qq_reminders import QQReminderBackend
from .reminders.time_delivery import TimeDelivery
from .remote_cloud import NOTIFICATION_CONTRACT
from .remote_presentation import RemoteTrayConfig
from .remote_service import RemoteWorker


@dataclass(frozen=True)
class DesktopChannels:
    """Explicit adapters. An offline caller must supply every external boundary."""
    protection: object
    windows: object
    provider: Callable
    client: Callable
    notifications: Callable
    weather: Callable
    check_update: Callable
    bind: Callable
    remote_health: Callable
    clock: Callable = lambda: datetime.now(timezone.utc)


class TimeDesktopServices(DesktopServices):
    """Share desktop configuration and remote ownership, never the old Store."""

    def __init__(self, owner, channels, enabled, on_remote_status_change):
        if owner.isolated_root is None or owner._core is not None:
            raise ValueError('isolated_copy_required')
        self.state = 'starting'
        self.channels = channels
        self.http = self.remote = None
        self.remote_contract = NOTIFICATION_CONTRACT
        self.remote_tray_config = RemoteTrayConfig()
        self.on_remote_status_change = on_remote_status_change
        self.dispatch = owner.executor
        self.configuration = AIConfiguration(owner.isolated_root / 'ai-assistant', channels.protection)
        self.service = desktop_service(owner, channels.protection,
                                       channels.provider(self.configuration), channels.clock, enabled)
        self.journal = self.service.journal
        self.delivery = TimeDelivery(channels.windows, clock=channels.clock,
            qq=QQReminderBackend(lambda: self.remote, client_factory=channels.client))
        self.state = 'running'
        owner._core = self

    def _remote_worker(self, ledger):
        return RemoteWorker(self.service, ledger, contract=self.remote_contract,
                            client_factory=self.channels.client, notification_factory=self.channels.notifications,
                            on_status_change=self.on_remote_status_change, pin_account=self._pin_remote_account)

    def request_remote_binding(self, url, code):
        if self.state != 'running':
            raise ValueError('service_stopped')
        return self.channels.bind(url, code)
