"""Background guard loop (GLib / asyncio), systemd --user service generator, and overlay IPC.

Coordinates ``schedule.evaluate_enforcement``, ``ProcessBlocker``,
``HostsBlocker``, and the full-screen GTK4 prayer overlay trigger hook.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Sequence

from momen_pro.blocker.adult_shield import KNOWN_BROWSER_APPS, KNOWN_VPN_APPS
from momen_pro.blocker.hosts_blocker import HostsBlocker, HostsUpdateResult, expand_websites
from momen_pro.blocker.process_blocker import BlockAction, BlockedProcessEvent, ProcessBlocker
from momen_pro.blocker.schedule import EnforcementStatus, evaluate_enforcement
from momen_pro.models import (
    BlockedApp,
    BlockerConfig,
    CalculationMethodName,
    CheckinDayState,
    Coordinates,
    Fiqh,
    OnboardingState,
    PrayerName,
)

SYSTEMD_SERVICE_NAME = "momen-pro-blocker.service"


@dataclass(frozen=True)
class OverlayTriggerPayload:
    """Message sent to trigger or update the full-screen prayer overlay."""

    action: str  # "show" or "dismiss"
    title: str = ""
    message: str = ""
    badge: str = "MOMEN PRO • PRAYER GUARD"
    prayer_name: str | None = None
    prayer_label: str | None = None
    remaining_minutes: int = 0
    is_missed_lock: bool = False
    day_key: str = ""

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, raw: str) -> OverlayTriggerPayload:
        data = json.loads(raw)
        return cls(
            action=str(data.get("action", "show")),
            title=str(data.get("title", "")),
            message=str(data.get("message", "")),
            badge=str(data.get("badge", "MOMEN PRO • PRAYER GUARD")),
            prayer_name=data.get("prayer_name"),
            prayer_label=data.get("prayer_label"),
            remaining_minutes=int(data.get("remaining_minutes", 0)),
            is_missed_lock=bool(data.get("is_missed_lock", False)),
            day_key=str(data.get("day_key", "")),
        )


def build_overlay_payload(status: EnforcementStatus) -> OverlayTriggerPayload:
    """Build the prayer-window or missed-prayer overlay payload from *status*."""
    if status.active_window is not None:
        label = status.active_window.prayer_label
        return OverlayTriggerPayload(
            action="show",
            title=f"It's {label} Time",
            message=(
                f"Distracting apps are paused during your {label} prayer window. "
                "Pray and check in on Momen Pro to resume."
            ),
            badge="PRAYER WINDOW ACTIVE",
            prayer_name=status.active_window.prayer_name.value,
            prayer_label=label,
            remaining_minutes=status.active_window.remaining_minutes,
            is_missed_lock=False,
            day_key=status.evaluation.day_key,
        )

    if status.is_locked_for_day:
        missed_label = status.missed_prayer_label or "Prayer"
        return OverlayTriggerPayload(
            action="show",
            title=f"{missed_label} Missed — Blocked for Today",
            message=(
                f"{missed_label} passed without a check-in. Blocked apps remain locked "
                "for today unless your Guardian approves an emergency bypass."
            ),
            badge="WHOLE-DAY GUARD ACTIVE",
            prayer_name=(
                status.missed_prayers[0].value if status.missed_prayers else None
            ),
            prayer_label=missed_label,
            remaining_minutes=0,
            is_missed_lock=True,
            day_key=status.evaluation.day_key,
        )

    if status.curfew_active:
        end_label = status.evaluation.curfew_end_label or "Fajr"
        return OverlayTriggerPayload(
            action="show",
            title="Night Curfew Active — Browsers Paused",
            message=(
                f"Your Night Curfew stays active until {end_label}. "
                "Rest well and resume after Fajr (or verify Guardian Emergency Bypass)."
            ),
            badge="NIGHT CURFEW • UNTIL FAJR",
            prayer_name=PrayerName.FAJR.value,
            prayer_label="Fajr",
            remaining_minutes=status.curfew_remaining_minutes,
            is_missed_lock=False,
            day_key=status.evaluation.day_key,
        )

    return OverlayTriggerPayload(action="dismiss", day_key=status.evaluation.day_key)


# ---------------------------------------------------------------------------
# Overlay IPC (Unix Domain Socket)
# ---------------------------------------------------------------------------


def default_overlay_socket_path() -> Path:
    """Return the XDG_RUNTIME_DIR Unix socket path for overlay IPC."""
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if runtime_dir:
        return Path(runtime_dir) / "momen-pro-overlay.sock"
    return Path("/tmp") / f"momen-pro-overlay-{os.getuid()}.sock"


def send_overlay_ipc(
    payload: OverlayTriggerPayload,
    *,
    socket_path: Path | str | None = None,
    timeout: float = 1.5,
) -> bool:
    """Send an ``OverlayTriggerPayload`` JSON line to a listening UI instance."""
    sock_file = Path(socket_path) if socket_path is not None else default_overlay_socket_path()
    if not sock_file.exists():
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.settimeout(timeout)
            client.connect(str(sock_file))
            client.sendall((payload.to_json() + "\n").encode("utf-8"))
        return True
    except OSError:
        return False


class OverlayIpcServer:
    """Lightweight Unix domain socket server receiving overlay show/dismiss messages."""

    def __init__(
        self,
        callback: Callable[[OverlayTriggerPayload], None],
        *,
        socket_path: Path | str | None = None,
    ) -> None:
        self.callback = callback
        self.socket_path = (
            Path(socket_path) if socket_path is not None else default_overlay_socket_path()
        )
        self._server: asyncio.AbstractServer | None = None

    async def start(self) -> Path:
        self.socket_path.parent.mkdir(parents=True, exist_ok=True)
        if self.socket_path.exists():
            self.socket_path.unlink()
        self._server = await asyncio.start_unix_server(
            self._handle_client,
            path=str(self.socket_path),
        )
        os.chmod(self.socket_path, 0o600)
        return self.socket_path

    async def _handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            raw = await reader.readline()
            if raw:
                payload = OverlayTriggerPayload.from_json(raw.decode("utf-8").strip())
                self.callback(payload)
        except Exception:
            pass
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None
        try:
            self.socket_path.unlink(missing_ok=True)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# systemd --user service generator
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SystemdInstallResult:
    """Result of generating/installing the systemd --user unit file."""

    service_path: Path
    unit_content: str
    enabled: bool = False
    started: bool = False
    systemctl_error: str | None = None


@dataclass(frozen=True)
class SystemdServiceStatus:
    """Status of the user's ``momen-pro-blocker.service`` unit."""

    installed: bool
    service_path: Path
    enabled: bool = False
    active: bool = False
    systemctl_available: bool = False


def default_systemd_service_path() -> Path:
    """Return ``~/.config/systemd/user/momen-pro-blocker.service``."""
    xdg_config = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg_config).expanduser() if xdg_config else Path.home() / ".config"
    return base / "systemd" / "user" / SYSTEMD_SERVICE_NAME


def resolve_daemon_exec_start() -> str:
    """Resolve the ExecStart command for the background blocker daemon."""
    cli_bin = shutil.which("momen-pro")
    if cli_bin:
        return f"{cli_bin} --daemon"
    return f"{sys.executable} -m momen_pro.blocker.daemon"


def render_systemd_unit(
    *,
    exec_start: str | None = None,
    working_dir: Path | str | None = None,
    description: str = "Momen Pro Prayer Blocker Guard Daemon",
) -> str:
    """Render a ``systemd --user`` unit file for ``momen-pro-blocker.service``."""
    cmd = exec_start or resolve_daemon_exec_start()
    lines = [
        "[Unit]",
        f"Description={description}",
        "After=graphical-session.target",
        "PartOf=graphical-session.target",
        "",
        "[Service]",
        "Type=simple",
        f"ExecStart={cmd}",
    ]
    if working_dir is not None:
        lines.append(f"WorkingDirectory={Path(working_dir)}")
    lines.extend(
        [
            "Restart=on-failure",
            "RestartSec=5",
            "Environment=PYTHONUNBUFFERED=1",
            "",
            "[Install]",
            "WantedBy=graphical-session.target",
            "",
        ]
    )
    return "\n".join(lines)


def _run_systemctl(
    args: Sequence[str],
    runner: Callable[[Sequence[str]], subprocess.CompletedProcess[str]] | None = None,
) -> subprocess.CompletedProcess[str]:
    cmd = ["systemctl", "--user", *args]
    if runner is not None:
        return runner(cmd)
    return subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=15)


def install_systemd_service(
    service_path: Path | str | None = None,
    *,
    exec_start: str | None = None,
    working_dir: Path | str | None = None,
    enable: bool = False,
    start: bool = False,
    runner: Callable[[Sequence[str]], subprocess.CompletedProcess[str]] | None = None,
) -> SystemdInstallResult:
    """Write ``momen-pro-blocker.service`` and optionally enable/start it via systemctl."""
    target = Path(service_path) if service_path is not None else default_systemd_service_path()
    unit_text = render_systemd_unit(exec_start=exec_start, working_dir=working_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(unit_text, encoding="utf-8")

    enabled = False
    started = False
    err_msg: str | None = None

    if enable or start:
        if runner is None and shutil.which("systemctl") is None:
            err_msg = "systemctl is not available on this system."
        else:
            try:
                _run_systemctl(["daemon-reload"], runner=runner)
                if enable:
                    action = "enable"
                    cmd_args = [action, "--now", target.name] if start else [action, target.name]
                    proc = _run_systemctl(cmd_args, runner=runner)
                    if proc.returncode == 0:
                        enabled = True
                        started = start
                    else:
                        err_msg = (proc.stderr or proc.stdout or "systemctl enable failed").strip()
                elif start:
                    proc = _run_systemctl(["start", target.name], runner=runner)
                    if proc.returncode == 0:
                        started = True
                    else:
                        err_msg = (proc.stderr or proc.stdout or "systemctl start failed").strip()
            except (OSError, subprocess.SubprocessError) as exc:
                err_msg = str(exc)

    return SystemdInstallResult(
        service_path=target,
        unit_content=unit_text,
        enabled=enabled,
        started=started,
        systemctl_error=err_msg,
    )


def uninstall_systemd_service(
    service_path: Path | str | None = None,
    *,
    disable: bool = True,
    runner: Callable[[Sequence[str]], subprocess.CompletedProcess[str]] | None = None,
) -> bool:
    """Stop/disable and remove ``momen-pro-blocker.service``."""
    target = Path(service_path) if service_path is not None else default_systemd_service_path()
    if disable and (runner is not None or shutil.which("systemctl") is not None):
        try:
            _run_systemctl(["disable", "--now", target.name], runner=runner)
            _run_systemctl(["daemon-reload"], runner=runner)
        except (OSError, subprocess.SubprocessError):
            pass

    if target.exists():
        target.unlink()
        return True
    return False


def get_systemd_service_status(
    service_path: Path | str | None = None,
    *,
    runner: Callable[[Sequence[str]], subprocess.CompletedProcess[str]] | None = None,
) -> SystemdServiceStatus:
    """Inspect whether ``momen-pro-blocker.service`` is installed, enabled, and active."""
    target = Path(service_path) if service_path is not None else default_systemd_service_path()
    installed = target.exists()
    has_systemctl = runner is not None or shutil.which("systemctl") is not None
    if not has_systemctl:
        return SystemdServiceStatus(
            installed=installed,
            service_path=target,
            systemctl_available=False,
        )

    enabled = False
    active = False
    try:
        en_proc = _run_systemctl(["is-enabled", target.name], runner=runner)
        enabled = en_proc.returncode == 0
        act_proc = _run_systemctl(["is-active", target.name], runner=runner)
        active = act_proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        pass

    return SystemdServiceStatus(
        installed=installed,
        service_path=target,
        enabled=enabled,
        active=active,
        systemctl_available=True,
    )


# ---------------------------------------------------------------------------
# Guard Daemon (GLib + asyncio)
# ---------------------------------------------------------------------------


@dataclass
class DaemonTickResult:
    """Snapshot produced by a single ``GuardDaemon.tick()`` cycle."""

    status: EnforcementStatus
    process_events: list[BlockedProcessEvent] = field(default_factory=list)
    hosts_result: HostsUpdateResult | None = None
    overlay_payload: OverlayTriggerPayload | None = None


def resolve_overlay_command() -> list[str]:
    """Resolve the command used to launch the full-screen prayer overlay."""
    cli_bin = shutil.which("momen-pro")
    if cli_bin:
        return [cli_bin, "--overlay"]
    return [sys.executable, "-m", "momen_pro.main", "--overlay"]


def _default_load_state() -> tuple[BlockerConfig, Sequence[PrayerName], Coordinates | None, Fiqh, CalculationMethodName]:
    try:
        from momen_pro.core.storage import get_storage

        storage = get_storage()
        cfg = storage.load_blocker_config()
        checkin = storage.load_checkins()
        onboarding = storage.load_onboarding()
        today_key = datetime.now().strftime("%Y-%m-%d")
        offered = checkin.prayers if (checkin and checkin.day == today_key) else []
        return (
            cfg,
            offered,
            onboarding.coordinates,
            onboarding.fiqh,
            onboarding.calculation_method,
        )
    except Exception:
        return (
            BlockerConfig(),
            [],
            None,
            Fiqh.HANAFI,
            CalculationMethodName.MWL,
        )


class GuardDaemon:
    """Background guard loop supporting GTK4/GLib timers and headless asyncio."""

    def __init__(
        self,
        *,
        config_loader: Callable[[], BlockerConfig] | None = None,
        offered_loader: Callable[[], Sequence[PrayerName | str]] | None = None,
        onboarding_loader: Callable[[], OnboardingState] | None = None,
        process_blocker: ProcessBlocker | None = None,
        hosts_blocker: HostsBlocker | None = None,
        on_overlay_trigger: Callable[[OverlayTriggerPayload], None] | None = None,
        on_overlay_dismiss: Callable[[OverlayTriggerPayload], None] | None = None,
        on_tick: Callable[[DaemonTickResult], None] | None = None,
        ipc_socket_path: Path | str | None = None,
        use_ipc: bool = True,
        spawn_overlay_fallback: bool = False,
        sync_guardian: bool = False,
    ) -> None:
        self.config_loader = config_loader
        self.offered_loader = offered_loader
        self.onboarding_loader = onboarding_loader
        self.process_blocker = process_blocker or ProcessBlocker()
        self.hosts_blocker = hosts_blocker or HostsBlocker()
        self.on_overlay_trigger = on_overlay_trigger
        self.on_overlay_dismiss = on_overlay_dismiss
        self.on_tick = on_tick
        self.ipc_socket_path = ipc_socket_path
        self.use_ipc = use_ipc
        self.spawn_overlay_fallback = spawn_overlay_fallback
        self.sync_guardian = sync_guardian

        self._running = False
        self._glib_source_id: int | None = None
        self._last_overlay_key: str | None = None
        self._last_hosts_domains: tuple[str, ...] | None = None
        self._tick_counter = 0
        self._guardian_inflight = False

    def _resolve_inputs(
        self,
    ) -> tuple[
        BlockerConfig,
        Sequence[PrayerName | str],
        Coordinates | None,
        Fiqh,
        CalculationMethodName,
    ]:
        if self.config_loader or self.offered_loader or self.onboarding_loader:
            cfg = self.config_loader() if self.config_loader else BlockerConfig()
            offered = self.offered_loader() if self.offered_loader else []
            ob = self.onboarding_loader() if self.onboarding_loader else OnboardingState()
            return (
                cfg,
                offered,
                ob.coordinates,
                ob.fiqh,
                ob.calculation_method,
            )
        return _default_load_state()

    def _emit_overlay(self, payload: OverlayTriggerPayload) -> None:
        key = f"{payload.action}|{payload.badge}|{payload.title}|{payload.prayer_name}"
        if payload.action == "show":
            if self.on_overlay_trigger is not None:
                self.on_overlay_trigger(payload)
            delivered = False
            if self.use_ipc and key != self._last_overlay_key:
                delivered = send_overlay_ipc(payload, socket_path=self.ipc_socket_path)
                if not delivered and self.spawn_overlay_fallback:
                    try:
                        subprocess.Popen(
                            resolve_overlay_command(),
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                    except OSError:
                        pass
            self._last_overlay_key = key
        else:
            if self._last_overlay_key is not None:
                if self.on_overlay_dismiss is not None:
                    self.on_overlay_dismiss(payload)
                if self.use_ipc:
                    send_overlay_ipc(payload, socket_path=self.ipc_socket_path)
            self._last_overlay_key = None

    def tick(self, now: datetime | None = None) -> DaemonTickResult:
        """Run a single synchronous evaluation & enforcement cycle."""
        cfg, offered, coords, fiqh, method = self._resolve_inputs()
        status = evaluate_enforcement(
            cfg,
            offered,
            coordinates=coords,
            fiqh=fiqh,
            calculation_method=method,
            now=now,
        )

        proc_events: list[BlockedProcessEvent] = []
        hosts_res: HostsUpdateResult | None = None
        overlay_payload: OverlayTriggerPayload | None = None

        if status.should_block:
            effective_apps: list[BlockedApp] = list(cfg.blocked_apps)
            if status.curfew_active and cfg.night_curfew.block_browsers:
                seen_ids = {app.app_id for app in effective_apps}
                for browser_app in KNOWN_BROWSER_APPS:
                    if browser_app.app_id not in seen_ids:
                        effective_apps.append(browser_app)
                        seen_ids.add(browser_app.app_id)

            if cfg.process_blocking_enabled and effective_apps:
                proc_events = self.process_blocker.enforce(effective_apps, active=True)

            if cfg.hosts_blocking_enabled and cfg.blocked_websites:
                desired_domains = tuple(expand_websites(cfg.blocked_websites))
                if desired_domains and desired_domains != self._last_hosts_domains:
                    hosts_res = self.hosts_blocker.apply_block(cfg.blocked_websites)
                    if hosts_res.success:
                        self._last_hosts_domains = hosts_res.domains
            elif self._last_hosts_domains:
                hosts_res = self.hosts_blocker.clear_block()
                if hosts_res.success:
                    self._last_hosts_domains = None

            if cfg.show_fullscreen_overlay:
                overlay_payload = build_overlay_payload(status)
                self._emit_overlay(overlay_payload)
            else:
                self._emit_overlay(
                    OverlayTriggerPayload(action="dismiss", day_key=status.evaluation.day_key)
                )
        else:
            proc_events = self.process_blocker.resume_paused()
            if self._last_hosts_domains or self.hosts_blocker.is_blocked():
                hosts_res = self.hosts_blocker.clear_block()
                if hosts_res.success:
                    self._last_hosts_domains = None
            dismiss_payload = OverlayTriggerPayload(
                action="dismiss", day_key=status.evaluation.day_key
            )
            self._emit_overlay(dismiss_payload)

        # 24/7 anti-VPN enforcement whenever the irreversible Adult Shield is locked
        if cfg.adult_shield.locked and cfg.adult_shield.block_vpn_apps:
            vpn_events = self.process_blocker.enforce(
                KNOWN_VPN_APPS, active=True, action=BlockAction.TERMINATE
            )
            if vpn_events:
                proc_events.extend(vpn_events)

        result = DaemonTickResult(
            status=status,
            process_events=proc_events,
            hosts_result=hosts_res,
            overlay_payload=overlay_payload,
        )
        self._tick_counter += 1
        if self.sync_guardian and cfg.guardian.profile_id and (self._tick_counter % 2 == 1):
            self._sync_guardian_async(cfg, status)
        if self.on_tick is not None:
            self.on_tick(result)
        return result

    def _sync_guardian_async(self, cfg: BlockerConfig, status: EnforcementStatus) -> None:
        if self._guardian_inflight:
            return
        self._guardian_inflight = True

        def _worker() -> None:
            try:
                from momen_pro.blocker.guardian_client import (
                    GuardianApiError,
                    poll_and_apply_approvals,
                    sync_guardian_status,
                )
                from momen_pro.core.storage import get_storage

                sync_guardian_status(cfg, status.evaluation)
                approvals, _reqs = poll_and_apply_approvals(cfg)
                if approvals:
                    get_storage().save_blocker_config(cfg)
            except (GuardianApiError, OSError):
                pass
            finally:
                self._guardian_inflight = False

        threading.Thread(target=_worker, name="momen-daemon-guardian", daemon=True).start()

    def start_glib(self, interval_seconds: int = 15) -> int:
        """Start periodic execution on the GLib main loop and return the source ID."""
        from gi.repository import GLib  # type: ignore

        self.stop()
        self._running = True
        safe_interval = max(1, int(interval_seconds))

        def _on_timeout() -> bool:
            if not self._running:
                self._glib_source_id = None
                return False
            self.tick()
            return True

        GLib.idle_add(lambda: (self.tick(), False)[1])
        self._glib_source_id = GLib.timeout_add_seconds(safe_interval, _on_timeout)
        return self._glib_source_id

    def stop(self) -> None:
        """Stop either the GLib timeout source or the asyncio loop."""
        self._running = False
        if self._glib_source_id is not None:
            try:
                from gi.repository import GLib  # type: ignore

                GLib.source_remove(self._glib_source_id)
            except Exception:
                pass
            self._glib_source_id = None

    async def run_asyncio(
        self,
        *,
        interval_seconds: float = 15.0,
        max_ticks: int | None = None,
    ) -> int:
        """Run the guard loop asynchronously until stopped or *max_ticks* reached."""
        self._running = True
        ticks = 0
        safe_interval = max(0.05, float(interval_seconds))
        while self._running:
            self.tick()
            ticks += 1
            if max_ticks is not None and ticks >= max_ticks:
                break
            await asyncio.sleep(safe_interval)
        self._running = False
        return ticks


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for running the standalone background blocker daemon."""
    import argparse

    parser = argparse.ArgumentParser(description="Momen Pro Prayer Blocker Guard Daemon")
    parser.add_argument("--interval", type=float, default=15.0, help="Tick interval in seconds")
    parser.add_argument("--once", action="store_true", help="Run a single tick and exit")
    args = parser.parse_args(argv)

    daemon = GuardDaemon(spawn_overlay_fallback=True, sync_guardian=True)
    if args.once:
        daemon.tick()
        return 0

    try:
        asyncio.run(daemon.run_asyncio(interval_seconds=args.interval))
    except KeyboardInterrupt:
        daemon.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
