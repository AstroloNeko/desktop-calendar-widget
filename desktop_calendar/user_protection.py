"""Windows user-scoped DPAPI shared by the Runtime and dcal."""
import ctypes
from ctypes import wintypes as w
import os


class UserProtection:
    """DPAPI, current user scope; never fall back to plaintext on failure."""
    def __init__(self):
        if os.name != 'nt':
            raise OSError('AI凭据存储目前只支持Windows。')
        class Blob(ctypes.Structure):
            _fields_ = [('size', w.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]
        self.Blob = Blob
        self.crypt, self.kernel = ctypes.WinDLL('crypt32', use_last_error=True), ctypes.WinDLL('kernel32', use_last_error=True)
        common = [ctypes.POINTER(Blob), w.LPCWSTR, ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.POINTER(Blob)]
        self.crypt.CryptProtectData.argtypes = common
        self.crypt.CryptProtectData.restype = w.BOOL
        self.crypt.CryptUnprotectData.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p] + common[2:]
        self.crypt.CryptUnprotectData.restype = w.BOOL
        self.kernel.LocalFree.argtypes = [ctypes.c_void_p]
        self.kernel.LocalFree.restype = ctypes.c_void_p

    def transform(self, raw, encrypt):
        buffer = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        source, target = self.Blob(len(raw), buffer), self.Blob()
        function = self.crypt.CryptProtectData if encrypt else self.crypt.CryptUnprotectData
        if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
            raise OSError('无法保护或读取当前Windows用户的AI配置。')
        try:
            return ctypes.string_at(target.data, target.size)
        finally:
            self.kernel.LocalFree(target.data)

    def encrypt(self, raw):
        return self.transform(raw, True)

    def decrypt(self, raw):
        return self.transform(raw, False)
