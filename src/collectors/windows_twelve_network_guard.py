"""Windows local direct-network preflight, never decodes proxy values."""
import os


def require_no_configured_proxy():
    # Check names only. Even an empty configured proxy variable fails closed.
    if any(k.lower() in ("http_proxy","https_proxy","all_proxy") for k in os.environ):
        raise PermissionError("LOCAL_PROXY_CONFIGURED_STOP")
    if os.name!="nt":raise PermissionError("REAL_TRANSPORT_LOCAL_WINDOWS_CONSOLE_ONLY")
    try:
        import ctypes
        from ctypes import wintypes
        # Windows APIs allocate user/system strings. Examine pointer presence
        # only; never decode proxy URL/address or credentials. Free pointers.
        class Default(ctypes.Structure):
            _fields_=[("access",wintypes.DWORD),("proxy",ctypes.c_void_p),("bypass",ctypes.c_void_p)]
        class User(ctypes.Structure):
            _fields_=[("autodetect",wintypes.BOOL),("auto_url",ctypes.c_void_p),("proxy",ctypes.c_void_p),("bypass",ctypes.c_void_p)]
        api=ctypes.WinDLL("winhttp",use_last_error=True);kernel=ctypes.WinDLL("kernel32",use_last_error=True)
        free=kernel.GlobalFree;free.argtypes=[ctypes.c_void_p];free.restype=ctypes.c_void_p
        system=Default();f=api.WinHttpGetDefaultProxyConfiguration
        f.argtypes=[ctypes.POINTER(Default)];f.restype=wintypes.BOOL
        try:
            if not f(ctypes.byref(system)):raise PermissionError("LOCAL_PROXY_CONFIGURATION_UNVERIFIED")
            if system.access!=1 or system.proxy or system.bypass:
                raise PermissionError("LOCAL_PROXY_CONFIGURED_STOP")
        finally:
            for ptr in (system.proxy,system.bypass):
                if ptr:free(ptr)
        user=User();f=api.WinHttpGetIEProxyConfigForCurrentUser
        f.argtypes=[ctypes.POINTER(User)];f.restype=wintypes.BOOL
        try:
            if not f(ctypes.byref(user)):raise PermissionError("LOCAL_PROXY_CONFIGURATION_UNVERIFIED")
            if user.autodetect or user.auto_url or user.proxy or user.bypass:
                raise PermissionError("LOCAL_PROXY_CONFIGURED_STOP")
        finally:
            for ptr in (user.auto_url,user.proxy,user.bypass):
                if ptr:free(ptr)
    except PermissionError:raise
    except (ImportError,AttributeError,OSError,TypeError):
        raise PermissionError("LOCAL_PROXY_CONFIGURATION_UNVERIFIED") from None
