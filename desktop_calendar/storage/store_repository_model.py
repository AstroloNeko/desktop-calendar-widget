"""In-memory operations shared by repositories over a single loaded Store.

The Store owns the canonical objects. Public reads detach them, while prepared
changes can reuse unchanged objects by identity. Preparation must never publish
a candidate, advance a revision or perform I/O. Each adapter owns revision(),
conflict detection, durability and rollback.
"""
from collections.abc import Mapping
from copy import deepcopy

from desktop_calendar.storage.calendar_repository import RepositoryConflictError


class StoreRepositoryModel:
    def __init__(self, store):
        self.legacy_store = store

    def _get(self, collection, identifier):
        matches = [item for item in getattr(self.legacy_store, collection) if item.id == identifier]
        if len(matches) > 1:
            raise RepositoryConflictError('存在重复 ID，无法确定目标。')
        return deepcopy(matches[0]) if matches else None

    def get_event(self, identifier): return self._get('events', identifier)
    def get_routine(self, identifier): return self._get('routines', identifier)
    def get_category(self, identifier): return self._get('categories', identifier)
    def list_events(self): return deepcopy(self.legacy_store.events)
    def list_routines(self): return deepcopy(self.legacy_store.routines)
    def list_categories(self): return deepcopy(self.legacy_store.sorted_categories())
    def get_date_states(self): return dict(self.legacy_store.date_states)
    def read_preferences(self): return deepcopy(self.legacy_store.settings)

    def read_calendar_snapshot(self):
        return dict(revision=self.revision(), events=self.list_events(), routines=self.list_routines(),
                    categories=self.list_categories(), date_states=self.get_date_states())

    def _prepare_changes(self, changes):
        """Shared structural validation; domain candidates still come from A1/A3."""
        from calendar_core import Event, RoutineItem, EventCategory
        store = self.legacy_store
        if not isinstance(changes, Mapping) or set(changes) - {'events','routines','categories','date_states','notified'}:
            raise ValueError('Unsupported prepared change set')
        candidates = {}
        for key, value in changes.items():
            if key in ('events','routines','categories'):
                kind = {'events':Event,'routines':RoutineItem,'categories':EventCategory}[key]
                if not isinstance(value, (list,tuple)) or any(not isinstance(item,kind) for item in value):
                    raise ValueError('Invalid collection')
                identifiers = [item.id for item in value]
                if any(not isinstance(i,str) or not i.strip() for i in identifiers) or len(set(identifiers)) != len(identifiers):
                    raise RepositoryConflictError('变更集合存在空或重复 ID。')
                # Legacy prepared lists share unchanged canonical objects. Only changed
                # records are copied; public detached reads never expose those objects.
                originals = {id(item) for item in getattr(store,key)}
                candidates[key] = [item if id(item) in originals else deepcopy(item) for item in value]
            elif key == 'date_states':
                from datetime import date
                if not isinstance(value,dict): raise ValueError('Invalid date states')
                for day,status in value.items():
                    if not isinstance(day, str): raise ValueError('Invalid date key')
                    date.fromisoformat(day)
                    if status not in ('leave','holiday'): raise ValueError('Invalid date status')
                candidates[key] = dict(value)
            else:
                if not isinstance(value,(set,frozenset)) or any(not isinstance(item,str) for item in value):
                    raise ValueError('Invalid notification state')
                candidates[key] = set(value)
        return candidates
