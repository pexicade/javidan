import winreg


def get_windows_proxy() -> tuple[bool, str | None]:
    """Return (enabled, proxy_url) for the current user's Internet Settings."""
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
        )
        proxy_enable, _ = winreg.QueryValueEx(key, "ProxyEnable")
        proxy_server, _ = winreg.QueryValueEx(key, "ProxyServer")
        winreg.CloseKey(key)
        if proxy_enable and proxy_server:
            # proxy_server can be "http=proxy:8080;https=proxy:8080"
            # simplify: take first entry
            if "http=" in proxy_server:
                proxy_server = proxy_server.split(";")[0].split("=")[1]
            return True, proxy_server
    except Exception:
        pass
    return False, None
