"""One clock and privacy boundary for time-aware brief previews and delivery."""
from contextlib import contextmanager, nullcontext
from datetime import time
from types import SimpleNamespace

from ..time_contract import TimeContractError, _check, _day
from .reminder_engine import ReminderEngine, CONFIG_KEY, STATE_KEY
from .notification_dispatch import InvalidBriefClock
from .notification_model import BRIEF_CLOCKS, brief_settings
from .time_brief import build_time_brief, to_preview_dict
from .time_plans import _wall


def scheduled(source, day, slot, zone, prefs, private, *, delivery=False):
    _check(isinstance(slot,str) and slot in BRIEF_CLOCKS, 'invalid_brief_slot')
    config = brief_settings(prefs)
    clock = time.fromisoformat(config[BRIEF_CLOCKS[slot]])
    try:
        moment = _wall(_day(day),clock,zone)
    except TimeContractError as error:
        reason = {"nonexistent_time": "不存在", "ambiguous_time": "重复"}.get(str(error))
        if not delivery or reason is None:
            raise
        raise InvalidBriefClock(f"时区切换导致简报时刻{reason}，请核对简报时间") from error
    return build_time_brief(source,moment.instant,zone,config,slot=slot,private=private)


def preview(source, day, slot, zone, prefs, private):
    brief = scheduled(source,day,slot,zone,prefs,private)
    data = to_preview_dict(brief,section_limit=5)
    if brief.stats.incomplete:
        data['progress'] = ('数据可能不完整，请核对。' + (data['progress'] or ''))
    return {key:data[key] for key in ('slot','date','at','private','titles','count','progress')}


def desktop_summary(store, at, slot, zone, prefs, private):
    # A running desktop may change zones. Keep legacy local-clock semantics
    # when the startup zone cannot represent the current OS wall clock.
    try:
        moment = _wall(at.date(), at.time(), zone)
    except ValueError:
        return None
    if moment.instant.astimezone().replace(tzinfo=None) != at:
        return None
    return build_time_brief(store, moment.instant, zone, prefs, slot=slot, private=private)


class BriefOwner(ReminderEngine):
    """Only the serial time owner drives this queue. No event dispatch or second Store."""
    def __init__(self, runtime, backend, qq):
        super().__init__(SimpleNamespace(),backend,qq)
        self.runtime = runtime
        self.dirty = False
        self.delivery.brief_only = True
        self.delivery.time_brief = self.build

    def save_preferences(self, cursor, params):
        worker = self.runtime._core.remote if self.runtime._core is not None else None
        with self.preference_guard(worker):
            return self.runtime.desktop.presentation(self.runtime, cursor, 'saveReminders', params)

    @contextmanager
    def preference_guard(self, worker):
        # The executor owns the snapshot. Hold the same dispatch guards as the
        # legacy settings path until both queues have seen the committed policy.
        queue = self.delivery
        before = self.config()
        with queue.configuration_guard(), worker.condition if worker else nullcontext():
            try:
                yield
            except Exception:
                # The repository may have committed but lost its return value.
                # Re-read without repeating the write or trusting a stale cursor.
                try:
                    self.runtime._ensure()
                except Exception:
                    self.runtime.snapshot = None
                raise
            finally:
                if self.runtime.snapshot is None:
                    # A commit may have succeeded before a failed readback.
                    # Never release unredacted work while the policy is unknown.
                    if queue.qq is not None:
                        queue.qq.set_privacy(True)
                        for task in queue.qq_notices:
                            queue.qq.cancel(*task)
                    for tag in queue.current_notices:
                        self.backend.remove(tag)
                else:
                    after = self.config()
                    if queue.qq is not None:
                        queue.qq.set_privacy(after['private'])
                    if before != after:
                        queue.remove_stale(self._state_view(), refresh_brief=before['brief'] != after['brief'])

    def build(self, at, prefs, slot, private):
        return scheduled(self.runtime.snapshot,at.date().isoformat(),slot,self.runtime.zone_id,prefs,private,
                         delivery=True)

    def _state_raw(self):
        snap = self.runtime.snapshot
        self.store.settings = {STATE_KEY:snap['ledger'], CONFIG_KEY:snap['config']}
        return super()._state_raw()

    def _config_view(self):
        self._state_raw()
        return super()._config_view()

    def _save(self, key, value):
        _check(key==STATE_KEY, 'wrong_ledger')
        self._check_links(value)
        snap = self.runtime.snapshot
        batches = {k:v for k,v in value['batches'].items()
                   if v!=snap['ledger'].get('batches',{}).get(k)}
        if batches and all(b.get('timeQQ') is True for b in batches.values()):
            snap['ledger'] = self.runtime.repo.record_qq_events(batches, cutover=None,
                expected_revision=snap['revision'], expected_ledger=snap['ledger'])
            return
        snap['ledger'] = self.runtime.repo.record_briefs(batches,expected_revision=snap['revision'],
                                                        expected_ledger=snap['ledger'])
