"""Replace every localized Explorer icon group in the Electron executable copy."""
import sys

import pefile
from PyInstaller.utils.win32.icon import IconFile, win32api


def replace_icon(executable, icon):
    with pefile.PE(executable, fast_load=True) as pe:
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_RESOURCE']])
        groups = [(group.id, language.id)
                  for kind in pe.DIRECTORY_ENTRY_RESOURCE.entries if kind.id == 14
                  for group in kind.directory.entries for language in group.directory.entries]
    if not groups:
        raise ValueError('Electron executable has no icon group')
    source = IconFile(icon)
    group_data = source.grp_icon_dir() + source.grp_icondir_entries(1)
    handle = win32api.BeginUpdateResource(executable, False)
    try:
        for group, language in groups:
            win32api.UpdateResource(handle, 14, group, group_data, language)
            for index, frame in enumerate(source.images, start=1):
                win32api.UpdateResource(handle, 3, index, frame, language)
    except Exception:
        win32api.EndUpdateResource(handle, True)
        raise
    win32api.EndUpdateResource(handle, False)


if __name__ == '__main__':
    replace_icon(*sys.argv[1:])
