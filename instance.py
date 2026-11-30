"""One BankDesk per Windows login, including copies in different folders."""
import ctypes
import getpass
import hashlib
import os
from PySide6.QtNetwork import QLocalServer,QLocalSocket


class SingleInstance:
    def __init__(self,name=None):
        suffix=hashlib.sha256(getpass.getuser().encode()).hexdigest()[:16]
        self.name=name or 'BankDesk-session-'+suffix
        self.handle=None;self.server=None
        if os.name=='nt':
            self.kernel=ctypes.WinDLL('kernel32',use_last_error=True)
            self.kernel.CreateMutexW.argtypes=[ctypes.c_void_p,ctypes.c_bool,ctypes.c_wchar_p]
            self.kernel.CreateMutexW.restype=ctypes.c_void_p
            self.kernel.CloseHandle.argtypes=[ctypes.c_void_p]
            self.handle=self.kernel.CreateMutexW(None,False,'Local\\'+self.name)
            if not self.handle:raise ctypes.WinError(ctypes.get_last_error())
            self.primary=ctypes.get_last_error()!=183
        else:self.primary=True

    def start(self,activate):
        if self.primary:return True
        if os.name=='nt':
            from ctypes import wintypes
            user=ctypes.WinDLL('user32',use_last_error=True)
            user.FindWindowW.argtypes=[wintypes.LPCWSTR,wintypes.LPCWSTR]
            user.FindWindowW.restype=wintypes.HWND
            user.ShowWindow.argtypes=[wintypes.HWND,ctypes.c_int]
            user.SetForegroundWindow.argtypes=[wintypes.HWND]
            window=user.FindWindowW(None,'BankDesk — Банк')
            if window:
                user.ShowWindow(window,9);user.SetForegroundWindow(window)
        return False

    def close(self):
        if self.server:self.server.close();self.server=None
        if self.handle:self.kernel.CloseHandle(self.handle);self.handle=None
