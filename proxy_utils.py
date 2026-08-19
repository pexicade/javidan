import winreg
import asyncio
import httpx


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
            if "=" in proxy_server and ";" in proxy_server:
                proxy_server = proxy_server.split(";")[0].split("=")[1]
            return True, proxy_server
    except Exception:
        pass
    return False, None


def normalize_proxy_url(proxy_url: str | None) -> str | None:
    """Add protocol prefix if missing (e.g., 'proxy:3128' → 'http://proxy:3128')."""
    if not proxy_url:
        return proxy_url
    if not proxy_url.lower().startswith(("http://", "https://", "socks5://", "socks4://")):
        return f"http://{proxy_url}"
    return proxy_url


async def test_proxy_connectivity(proxy_url: str | None, timeout: float = 2.0) -> bool:
    """Probe a proxy to see whether it responds within the timeout."""
    if not proxy_url:
        return False
    try:
        async with httpx.AsyncClient(
            proxy=proxy_url,
            timeout=timeout,
            follow_redirects=False,
        ) as client:
            await client.get("https://www.google.com")
            return True
    except Exception:
        return False
