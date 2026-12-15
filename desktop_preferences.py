"""Persisted desktop identifiers only; no renderer, widgets or theme tokens."""

ACTIVE_THEME_NAMES = ('modern', 'slate')
DEFAULT_THEME_NAME = 'modern'
INITIAL_THEME_NAME = 'slate'
APPEARANCE_MODES = ('light', 'dark', 'system')
DEFAULT_APPEARANCE_MODE = 'light'
COMPACT_DENSITIES = ('compact', 'standard', 'spacious')
DEFAULT_COMPACT_DENSITY = 'compact'
LEGACY_COMPACT_DENSITY = 'compact'
MATERIALS = ('solid', 'frosted')
DEFAULT_MATERIAL = 'frosted'
LEGACY_MATERIAL = 'solid'
INITIAL_DESKTOP_PREFERENCES = {
    'theme': INITIAL_THEME_NAME,
    'appearance_mode': DEFAULT_APPEARANCE_MODE,
    'compact_density': DEFAULT_COMPACT_DENSITY,
    'material': DEFAULT_MATERIAL,
}
LEGACY_THEME_ALIASES = {'win7_aero': 'aero', 'gemini_reviewing': 'slate'}
# Glass, Paper and Frutiger Aero all have light content surfaces.
ARCHIVED_THEME_FALLBACKS = dict.fromkeys(('aero', 'paper', 'frutiger'), DEFAULT_THEME_NAME)
SQLITE_UPGRADE_DECLINED = '.sqlite-upgrade-declined'


def normalize_material(value: object, *, default: str = LEGACY_MATERIAL) -> str:
    """Return a valid window material without mutating stored data."""
    if isinstance(value, str) and value in MATERIALS:
        return value
    return default


def normalize_appearance_mode(value: object) -> str:
    """Return a valid appearance mode without mutating stored data."""
    if isinstance(value, str) and value in APPEARANCE_MODES:
        return value
    return DEFAULT_APPEARANCE_MODE


def normalize_compact_density(value: object, *, default: str = LEGACY_COMPACT_DENSITY) -> str:
    """Return a valid Compact layout density without mutating stored data."""
    if isinstance(value, str) and value in COMPACT_DENSITIES:
        return value
    return default


def normalize_stored_theme_name(value: object) -> str:
    """Keep recognized historical IDs in the storage and backup contract."""
    if not isinstance(value, str):
        return DEFAULT_THEME_NAME
    normalized = LEGACY_THEME_ALIASES.get(value, value)
    if normalized in ACTIVE_THEME_NAMES or normalized in ARCHIVED_THEME_FALLBACKS:
        return normalized
    return DEFAULT_THEME_NAME


def normalize_theme_name(value: object) -> str:
    """Resolve the active theme to display without rewriting saved data."""
    stored_name = normalize_stored_theme_name(value)
    return ARCHIVED_THEME_FALLBACKS.get(stored_name, stored_name)
