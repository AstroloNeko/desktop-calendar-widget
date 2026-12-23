"""One clock and privacy boundary for time-aware brief previews and delivery."""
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
        snap['ledger'] = self.runtime.repo.record_briefs(batches,expected_revision=snap['revision'],
                                                        expected_ledger=snap['ledger'])
