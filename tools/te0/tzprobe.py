"""Standalone PyInstaller resource check. No profile access or application startup."""
import tzdata

from desktop_calendar.time_contract import _names, _zone, decode_timing


def main():
    print(tzdata.__version__, tzdata.IANA_VERSION)
    names = _names()
    if len(names) != 598 or any(_zone(key).key != key for key in names):
        raise RuntimeError("unexpected zone inventory")
    print("598 keys loaded")
    value = decode_timing(dict(contract=2, anchor=None, estimateMinutes=None, blocks=[],
                               deadline=dict(local='2026-11-01T01:30', zone='America/New_York', fold=1)))
    if value.deadline.instant.isoformat() != '2026-11-01T06:30:00+00:00':
        raise RuntimeError("late fold not resolved")
    print("late fold OK")


if __name__ == "__main__":
    main()
