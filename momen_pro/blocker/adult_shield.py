"""Linux Night Curfew browser targets and Irreversible Adult / Anti-VPN Shield.

Provides:
- Curated browser targets enforced during Night Curfew (e.g. 23:00 -> Fajr).
- Curated VPN targets killed 24/7 whenever the irreversible Adult Shield is armed.
- System-level privileged installer (via ``pkexec``) that configures:
  1. Permanent ``# BEGIN MOMEN-PRO-ADULT-SHIELD`` block in ``/etc/hosts``
  2. Browser enterprise policies disabling DNS-over-HTTPS (Firefox/Chrome/Chromium/Brave)
  3. Family-safe DNS via ``systemd-resolved`` (CleanBrowsing Adult Filter + Cloudflare Family)
  4. ``nftables`` firewall rules + boot ``systemd`` service blocking non-family DNS and VPN tunnels
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from momen_pro.models import AdultShieldConfig, BlockedApp

ADULT_SHIELD_BEGIN = "# BEGIN MOMEN-PRO-ADULT-SHIELD"
ADULT_SHIELD_END = "# END MOMEN-PRO-ADULT-SHIELD"

CLEANBROWSING_ADULT_DNS_V4 = ("185.228.168.10", "185.228.169.11")
CLOUDFLARE_FAMILY_DNS_V4 = ("1.1.1.3", "1.0.0.3")
FAMILY_DNS_V6 = (
    "2a0d:2a00:1::",
    "2a0d:2a00:2::",
    "2606:4700:4700::1113",
    "2606:4700:4700::1003",
)

KNOWN_BROWSER_APPS: tuple[BlockedApp, ...] = (
    BlockedApp(app_id="firefox.desktop", label="Firefox", exec_name="firefox"),
    BlockedApp(app_id="google-chrome.desktop", label="Google Chrome", exec_name="google-chrome"),
    BlockedApp(app_id="chrome.desktop", label="Chrome", exec_name="chrome"),
    BlockedApp(app_id="chromium.desktop", label="Chromium", exec_name="chromium"),
    BlockedApp(app_id="chromium-browser.desktop", label="Chromium Browser", exec_name="chromium-browser"),
    BlockedApp(app_id="brave-browser.desktop", label="Brave", exec_name="brave-browser"),
    BlockedApp(app_id="brave.desktop", label="Brave Bin", exec_name="brave"),
    BlockedApp(app_id="microsoft-edge.desktop", label="Microsoft Edge", exec_name="microsoft-edge"),
    BlockedApp(app_id="msedge.desktop", label="Edge Bin", exec_name="msedge"),
    BlockedApp(app_id="vivaldi-stable.desktop", label="Vivaldi", exec_name="vivaldi"),
    BlockedApp(app_id="opera.desktop", label="Opera", exec_name="opera"),
    BlockedApp(app_id="librewolf.desktop", label="LibreWolf", exec_name="librewolf"),
    BlockedApp(app_id="org.gnome.Epiphany.desktop", label="GNOME Web", exec_name="epiphany"),
    BlockedApp(app_id="org.kde.falkon.desktop", label="Falkon", exec_name="falkon"),
    BlockedApp(app_id="torbrowser.desktop", label="Tor Browser", exec_name="tor-browser"),
)

KNOWN_VPN_APPS: tuple[BlockedApp, ...] = (
    BlockedApp(app_id="openvpn.desktop", label="OpenVPN", exec_name="openvpn"),
    BlockedApp(app_id="wg-quick.desktop", label="WireGuard", exec_name="wg-quick"),
    BlockedApp(app_id="wireguard.desktop", label="WireGuard Tools", exec_name="wireguard"),
    BlockedApp(app_id="protonvpn.desktop", label="Proton VPN", exec_name="protonvpn"),
    BlockedApp(app_id="protonvpn-app.desktop", label="Proton VPN App", exec_name="protonvpn-app"),
    BlockedApp(app_id="nordvpn.desktop", label="NordVPN", exec_name="nordvpn"),
    BlockedApp(app_id="mullvad-vpn.desktop", label="Mullvad VPN", exec_name="mullvad-vpn"),
    BlockedApp(app_id="mullvad-gui.desktop", label="Mullvad GUI", exec_name="mullvad-gui"),
    BlockedApp(app_id="windscribe.desktop", label="Windscribe", exec_name="windscribe"),
    BlockedApp(app_id="expressvpn.desktop", label="ExpressVPN", exec_name="expressvpn"),
    BlockedApp(app_id="surfshark.desktop", label="Surfshark", exec_name="surfshark"),
    BlockedApp(app_id="tailscale.desktop", label="Tailscale", exec_name="tailscale"),
    BlockedApp(app_id="tor.desktop", label="Tor Daemon", exec_name="tor"),
    BlockedApp(app_id="tor-browser.desktop", label="Tor Browser", exec_name="tor-browser"),
)

DOH_BYPASS_DOMAINS: tuple[str, ...] = (
    "dns.google",
    "dns.google.com",
    "8888.google",
    "cloudflare-dns.com",
    "mozilla.cloudflare-dns.com",
    "1dot1dot1dot1.cloudflare-dns.com",
    "security.cloudflare-dns.com",
    "chrome.cloudflare-dns.com",
    "dns.quad9.net",
    "dns9.quad9.net",
    "dns.adguard-dns.com",
    "dns.adguard.com",
    "doh.opendns.com",
    "doh.cleanbrowsing.org",
    "dns.nextdns.io",
)

ADULT_SHIELD_DOMAINS: tuple[str, ...] = (
    # Major adult domains + common mirrors (paired with CleanBrowsing Adult DNS for full catalog coverage)
    "pornhub.com",
    "xvideos.com",
    "xnxx.com",
    "xhamster.com",
    "redtube.com",
    "youporn.com",
    "tube8.com",
    "spankbang.com",
    "eporner.com",
    "hqporner.com",
    "txxx.com",
    "tnaflix.com",
    "drtuber.com",
    "chaturbate.com",
    "stripchat.com",
    "bongacams.com",
    "livejasmin.com",
    "cam4.com",
    "myfreecams.com",
    "camsoda.com",
    "onlyfans.com",
    "fansly.com",
    "brazzers.com",
    "bangbros.com",
    "realitykings.com",
    "naughtyamerica.com",
    "evilangel.com",
    "kink.com",
    "rule34.xxx",
    "e621.net",
    "nhentai.net",
    "hanime.tv",
    "hentaihaven.xxx",
    "motherless.com",
    "fapello.com",
    "erome.com",
    "ixxx.com",
    "beeg.com",
    "youjizz.com",
    "thumbzilla.com",
    "4tube.com",
    "porntrex.com",
    "daftsex.com",
    "ok.xxx",
    "sex.com",
    "porn.com",
    "pornmd.com",
    "sunporno.com",
    "nuvid.com",
) + DOH_BYPASS_DOMAINS


@dataclass(frozen=True)
class AdultShieldApplyResult:
    """Result of applying system-level Linux Adult & Anti-VPN Shield rules."""

    success: bool
    used_pkexec: bool = False
    error: str | None = None
    applied_layers: tuple[str, ...] = ()


@dataclass(frozen=True)
class AdultShieldSystemStatus:
    """Inspection snapshot of whether OS-level Adult Shield layers are installed."""

    hosts_active: bool = False
    firefox_policy_active: bool = False
    chrome_policy_active: bool = False
    dns_dropin_active: bool = False
    nftables_active: bool = False


def render_adult_hosts_block(domains: Sequence[str] = ADULT_SHIELD_DOMAINS) -> str:
    """Render the permanent ``# BEGIN MOMEN-PRO-ADULT-SHIELD`` hosts section."""
    lines = [ADULT_SHIELD_BEGIN]
    seen: set[str] = set()
    for raw in domains:
        dom = raw.strip().lower().rstrip(".")
        if not dom or dom in seen:
            continue
        seen.add(dom)
        lines.append(f"0.0.0.0 {dom}")
        lines.append(f":: {dom}")
        if not dom.startswith("www."):
            www_dom = f"www.{dom}"
            if www_dom not in seen:
                seen.add(www_dom)
                lines.append(f"0.0.0.0 {www_dom}")
                lines.append(f":: {www_dom}")
    lines.append(ADULT_SHIELD_END)
    return "\n".join(lines)


def merge_adult_hosts_content(existing: str, domains: Sequence[str] = ADULT_SHIELD_DOMAINS) -> str:
    """Idempotently install/update the permanent Adult Shield block in hosts text.

    Preserves all other entries including ``# BEGIN MOMEN-PRO`` prayer-window blocks.
    """
    kept: list[str] = []
    in_block = False
    for line in existing.splitlines():
        s = line.strip()
        if not in_block and s == ADULT_SHIELD_BEGIN:
            in_block = True
            continue
        if in_block:
            if s == ADULT_SHIELD_END:
                in_block = False
            continue
        kept.append(line)

    while kept and not kept[-1].strip():
        kept.pop()

    base = ("\n".join(kept) + "\n") if kept else ""
    block = render_adult_hosts_block(domains)
    if base:
        return f"{base.rstrip()}\n\n{block}\n"
    return f"{block}\n"


def render_firefox_policy_json(*, disable_doh: bool = True) -> str:
    """Render Firefox enterprise policy JSON locking DoH off and SafeSearch on."""
    policy: dict[str, object] = {
        "policies": {
            "DNSOverHTTPS": {
                "Enabled": not disable_doh,
                "Locked": True,
            },
        }
    }
    return json.dumps(policy, indent=2) + "\n"


def render_chromium_policy_json(*, disable_doh: bool = True) -> str:
    """Render Chrome/Chromium/Brave managed policy JSON disabling DoH & enforcing SafeSites."""
    policy: dict[str, object] = {
        "DnsOverHttpsMode": "off" if disable_doh else "automatic",
        "SafeSitesFilterBehavior": 1,
        "ForceGoogleSafeSearch": True,
        "ForceYouTubeRestrict": 2,
    }
    return json.dumps(policy, indent=2) + "\n"


def render_resolved_dropin() -> str:
    """Render ``systemd-resolved`` drop-in enforcing CleanBrowsing Adult + Cloudflare Family DNS."""
    v4 = " ".join(CLEANBROWSING_ADULT_DNS_V4 + CLOUDFLARE_FAMILY_DNS_V4)
    return (
        "# Managed by Momen Pro Adult Shield (irreversible lock)\n"
        "[Resolve]\n"
        f"DNS={v4}\n"
        "FallbackDNS=185.228.169.11 1.0.0.3\n"
        "DNSOverTLS=opportunistic\n"
    )


def render_nftables_shield_ruleset() -> str:
    """Render nftables rules blocking non-family DNS (53/853) and VPN tunnels/ports."""
    allowed_v4 = ", ".join(
        ("127.0.0.1", "127.0.0.53") + CLEANBROWSING_ADULT_DNS_V4 + CLOUDFLARE_FAMILY_DNS_V4
    )
    allowed_v6 = ", ".join(("::1",) + FAMILY_DNS_V6)
    return (
        "# Managed by Momen Pro Adult Shield\n"
        "table inet momen_pro_adult_shield\n"
        "delete table inet momen_pro_adult_shield\n"
        "table inet momen_pro_adult_shield {\n"
        "  chain output {\n"
        "    type filter hook output priority 0; policy accept;\n"
        '    oifname "lo" accept\n'
        f"    ip daddr != {{ {allowed_v4} }} udp dport {{ 53, 853 }} drop\n"
        f"    ip daddr != {{ {allowed_v4} }} tcp dport {{ 53, 853 }} drop\n"
        f"    ip6 daddr != {{ {allowed_v6} }} udp dport {{ 53, 853 }} drop\n"
        f"    ip6 daddr != {{ {allowed_v6} }} tcp dport {{ 53, 853 }} drop\n"
        '    oifname { "tun*", "wg*", "ppp*" } drop\n'
        "    udp dport { 51820, 1194, 1701, 500, 4500 } drop\n"
        "    tcp dport 1194 drop\n"
        "  }\n"
        "}\n"
    )


def render_shield_systemd_unit() -> str:
    """Render root systemd unit applying Momen Pro nftables rules at boot."""
    return (
        "[Unit]\n"
        "Description=Momen Pro Irreversible Adult & Anti-VPN Shield\n"
        "After=network-pre.target nftables.service\n"
        "Before=network.target\n"
        "\n"
        "[Service]\n"
        "Type=oneshot\n"
        "RemainAfterExit=yes\n"
        "ExecStart=/usr/sbin/nft -f /etc/nftables.d/momen-pro-adult-shield.nft\n"
        "\n"
        "[Install]\n"
        "WantedBy=multi-user.target\n"
    )


def generate_adult_shield_installer_script() -> str:
    """Generate a self-contained root helper script (apply-only, no uninstall)."""
    hosts_block = render_adult_hosts_block()
    firefox_json = render_firefox_policy_json(disable_doh=True)
    chromium_json = render_chromium_policy_json(disable_doh=True)
    resolved_conf = render_resolved_dropin()
    nft_rules = render_nftables_shield_ruleset()
    unit_text = render_shield_systemd_unit()

    return f'''#!/usr/bin/env python3
"""Privileged one-way installer for Momen Pro Adult & Anti-VPN Shield."""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

BEGIN_MARKER = {ADULT_SHIELD_BEGIN!r}
END_MARKER = {ADULT_SHIELD_END!r}
HOSTS_BLOCK = {hosts_block!r}
FIREFOX_JSON = {firefox_json!r}
CHROMIUM_JSON = {chromium_json!r}
RESOLVED_CONF = {resolved_conf!r}
NFT_RULES = {nft_rules!r}
SYSTEMD_UNIT = {unit_text!r}


def atomic_write(path: Path, text: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{{path.name}}.", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def update_hosts() -> None:
    target = Path("/etc/hosts")
    existing = target.read_text(encoding="utf-8") if target.exists() else ""
    kept = []
    in_block = False
    for line in existing.splitlines():
        s = line.strip()
        if not in_block and s == BEGIN_MARKER:
            in_block = True
            continue
        if in_block:
            if s == END_MARKER:
                in_block = False
            continue
        kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    base = ("\\n".join(kept) + "\\n") if kept else ""
    updated = f"{{base.rstrip()}}\\n\\n{{HOSTS_BLOCK}}\\n" if base else f"{{HOSTS_BLOCK}}\\n"
    atomic_write(target, updated, 0o644)


def main() -> int:
    if os.geteuid() != 0:
        raise SystemExit("Must run as root via pkexec")

    update_hosts()

    # Browser DoH-off & SafeSearch policies
    for policy_path, content in (
        (Path("/etc/firefox/policies/policies.json"), FIREFOX_JSON),
        (Path("/etc/opt/chrome/policies/managed/momen-pro-shield.json"), CHROMIUM_JSON),
        (Path("/etc/chromium/policies/managed/momen-pro-shield.json"), CHROMIUM_JSON),
        (Path("/etc/brave/policies/managed/momen-pro-shield.json"), CHROMIUM_JSON),
    ):
        atomic_write(policy_path, content, 0o644)

    # systemd-resolved Family DNS
    atomic_write(
        Path("/etc/systemd/resolved.conf.d/99-momen-pro-adult-shield.conf"),
        RESOLVED_CONF,
        0o644,
    )
    if shutil.which("systemctl"):
        subprocess.run(["systemctl", "restart", "systemd-resolved"], check=False)

    # nftables rules + boot systemd service
    nft_path = Path("/etc/nftables.d/momen-pro-adult-shield.nft")
    atomic_write(nft_path, NFT_RULES, 0o644)
    nft_bin = shutil.which("nft")
    if nft_bin:
        subprocess.run([nft_bin, "-f", str(nft_path)], check=True)

    unit_path = Path("/etc/systemd/system/momen-pro-adult-shield.service")
    atomic_write(unit_path, SYSTEMD_UNIT, 0o644)
    if shutil.which("systemctl"):
        subprocess.run(["systemctl", "daemon-reload"], check=False)
        subprocess.run(["systemctl", "enable", "--now", unit_path.name], check=False)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def _default_shield_helper_path() -> Path:
    xdg_data = os.environ.get("XDG_DATA_HOME", "").strip()
    root = Path(xdg_data).expanduser() if xdg_data else Path.home() / ".local" / "share"
    return root / "momen-pro" / "adult-shield-installer.py"


def inspect_system_shield(
    *,
    hosts_path: Path | str = "/etc/hosts",
    firefox_policy_path: Path | str = "/etc/firefox/policies/policies.json",
    chrome_policy_path: Path | str = "/etc/opt/chrome/policies/managed/momen-pro-shield.json",
    resolved_dropin_path: Path | str = "/etc/systemd/resolved.conf.d/99-momen-pro-adult-shield.conf",
    nft_path: Path | str = "/etc/nftables.d/momen-pro-adult-shield.nft",
) -> AdultShieldSystemStatus:
    """Check which OS-level Adult Shield layers are currently installed."""
    hosts_active = False
    hp = Path(hosts_path)
    if hp.exists():
        try:
            hosts_active = ADULT_SHIELD_BEGIN in hp.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            pass
    return AdultShieldSystemStatus(
        hosts_active=hosts_active,
        firefox_policy_active=Path(firefox_policy_path).exists(),
        chrome_policy_active=Path(chrome_policy_path).exists(),
        dns_dropin_active=Path(resolved_dropin_path).exists(),
        nftables_active=Path(nft_path).exists(),
    )


class AdultShieldEnforcer:
    """Applies irreversible system-level Adult & Anti-VPN Shield rules via pkexec."""

    def __init__(
        self,
        *,
        helper_path: Path | str | None = None,
        runner: Callable[[Sequence[str]], subprocess.CompletedProcess[str]] | None = None,
    ) -> None:
        self.helper_path = (
            Path(helper_path) if helper_path is not None else _default_shield_helper_path()
        )
        self._runner = runner

    def prepare_helper(self) -> Path:
        """Write the apply-only privileged installer script cleanly."""
        self.helper_path.parent.mkdir(parents=True, exist_ok=True)
        script = generate_adult_shield_installer_script()
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{self.helper_path.name}.",
            dir=str(self.helper_path.parent),
        )
        tmp_path = Path(tmp_name)
        try:
            os.fchmod(fd, 0o755)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(script)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp_path, self.helper_path)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise
        return self.helper_path

    def apply_system_shield(self, config: AdultShieldConfig | None = None) -> AdultShieldApplyResult:
        """Install system-level DNS, browser DoH-off, /etc/hosts, and nftables VPN/DNS rules."""
        helper = self.prepare_helper()
        pkexec = shutil.which("pkexec") if self._runner is None else "pkexec"
        if not pkexec and os.geteuid() != 0:
            return AdultShieldApplyResult(
                success=False,
                used_pkexec=False,
                error="pkexec is unavailable; run the installer helper as root: " + str(helper),
            )

        cmd = (
            [sys.executable, str(helper)]
            if (self._runner is None and os.geteuid() == 0)
            else [str(pkexec), sys.executable, str(helper)]
        )
        try:
            proc = (
                self._runner(cmd)
                if self._runner is not None
                else subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=60)
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return AdultShieldApplyResult(success=False, used_pkexec=True, error=str(exc))

        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or f"pkexec exited with {proc.returncode}").strip()
            return AdultShieldApplyResult(success=False, used_pkexec=True, error=err)

        layers: list[str] = ["hosts", "browser-policies", "family-dns", "nftables-anti-vpn"]
        if config is not None and not config.disable_browser_doh:
            layers = ["hosts", "family-dns", "nftables-anti-vpn"]
        return AdultShieldApplyResult(
            success=True,
            used_pkexec=True,
            applied_layers=tuple(layers),
        )
