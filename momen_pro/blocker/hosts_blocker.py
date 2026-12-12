"""Website/domain blocker managing ``# BEGIN MOMEN-PRO`` / ``# END MOMEN-PRO`` in ``/etc/hosts``.

Supports direct non-root writes to an injectable ``hosts_path`` for unit tests
and safe ``pkexec`` privilege elevation via a self-contained helper script when
updating the system ``/etc/hosts`` file as an unprivileged desktop user.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from momen_pro.models import BlockedWebsite

BEGIN_MARKER = "# BEGIN MOMEN-PRO"
END_MARKER = "# END MOMEN-PRO"
DEFAULT_HOSTS_PATH = Path("/etc/hosts")

_DOMAIN_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)


@dataclass(frozen=True)
class HostsUpdateResult:
    """Outcome of applying or clearing the managed ``/etc/hosts`` section."""

    success: bool
    domains: tuple[str, ...] = ()
    changed: bool = False
    used_pkexec: bool = False
    needs_elevation: bool = False
    error: str | None = None


def normalize_domain(raw: str) -> str:
    """Normalize a URL or host string to a lowercase domain name."""
    cleaned = (raw or "").strip().lower()
    if cleaned.startswith("http://"):
        cleaned = cleaned[7:]
    elif cleaned.startswith("https://"):
        cleaned = cleaned[8:]
    cleaned = cleaned.split("/", 1)[0]
    cleaned = cleaned.split("?", 1)[0]
    cleaned = cleaned.split("#", 1)[0]
    cleaned = cleaned.split(":", 1)[0]
    cleaned = cleaned.rstrip(".").strip()
    return cleaned


def is_valid_domain(domain: str) -> bool:
    """Return True if *domain* is a syntactically safe DNS hostname."""
    if not domain or len(domain) > 253:
        return False
    if domain in {"localhost", "localhost.localdomain"}:
        return False
    return bool(_DOMAIN_RE.match(domain))


def expand_websites(websites: Sequence[BlockedWebsite | str]) -> list[str]:
    """Normalize, validate, and expand enabled websites (including ``www.``) cleanly."""
    domains: list[str] = []
    seen: set[str] = set()

    def _add(dom: str) -> None:
        if dom not in seen and is_valid_domain(dom):
            seen.add(dom)
            domains.append(dom)

    for item in websites:
        if isinstance(item, BlockedWebsite):
            if not item.enabled:
                continue
            base = normalize_domain(item.domain)
            include_sub = item.include_subdomains
        else:
            base = normalize_domain(str(item))
            include_sub = True

        if not is_valid_domain(base):
            continue
        _add(base)
        if include_sub and not base.startswith("www."):
            _add(f"www.{base}")

    return domains


def render_hosts_block(domains: Sequence[str]) -> str:
    """Render the labeled ``# BEGIN MOMEN-PRO`` .. ``# END MOMEN-PRO`` block."""
    valid_domains = [d for d in (normalize_domain(x) for x in domains) if is_valid_domain(d)]
    if not valid_domains:
        return ""
    lines = [BEGIN_MARKER]
    for dom in valid_domains:
        lines.append(f"127.0.0.1 {dom}")
        lines.append(f"::1 {dom}")
    lines.append(END_MARKER)
    return "\n".join(lines)


def strip_managed_block(hosts_text: str) -> tuple[str, bool]:
    """Remove any existing ``# BEGIN MOMEN-PRO`` .. ``# END MOMEN-PRO`` section."""
    lines = hosts_text.splitlines()
    kept: list[str] = []
    in_block = False
    removed = False

    for line in lines:
        stripped = line.strip()
        if not in_block and stripped == BEGIN_MARKER:
            in_block = True
            removed = True
            continue
        if in_block:
            if stripped == END_MARKER:
                in_block = False
            continue
        kept.append(line)

    # Trim trailing blank lines introduced around the removed block
    while kept and not kept[-1].strip():
        kept.pop()

    result = "\n".join(kept)
    if result:
        result += "\n"
    return result, removed


def update_hosts_content(existing: str, domains: Sequence[str]) -> str:
    """Idempotently replace or remove the managed block in *existing* hosts text."""
    base_text, _ = strip_managed_block(existing)
    block = render_hosts_block(domains)
    if not block:
        return base_text

    if base_text:
        return f"{base_text.rstrip()}\n\n{block}\n"
    return f"{block}\n"


def parse_managed_domains(hosts_text: str) -> list[str]:
    """Extract unique domains currently inside the ``# BEGIN MOMEN-PRO`` block."""
    domains: list[str] = []
    seen: set[str] = set()
    in_block = False

    for line in hosts_text.splitlines():
        stripped = line.strip()
        if stripped == BEGIN_MARKER:
            in_block = True
            continue
        if stripped == END_MARKER:
            in_block = False
            continue
        if not in_block or not stripped or stripped.startswith("#"):
            continue
        parts = stripped.split()
        if len(parts) >= 2 and parts[0] in {"127.0.0.1", "::1", "0.0.0.0"}:
            dom = normalize_domain(parts[1])
            if is_valid_domain(dom) and dom not in seen:
                seen.add(dom)
                domains.append(dom)

    return domains


def _default_helper_script_path() -> Path:
    xdg_data = os.environ.get("XDG_DATA_HOME", "").strip()
    root = Path(xdg_data).expanduser() if xdg_data else Path.home() / ".local" / "share"
    return root / "momen-pro" / "hosts-helper.py"


def generate_pkexec_helper_script() -> str:
    """Return a self-contained stdlib-only Python helper suitable for ``pkexec``."""
    return '''#!/usr/bin/env python3
"""Privileged helper for updating the MOMEN-PRO block in /etc/hosts."""
import argparse
import os
import re
import sys
import tempfile
from pathlib import Path

BEGIN_MARKER = "# BEGIN MOMEN-PRO"
END_MARKER = "# END MOMEN-PRO"
DOMAIN_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$"
)


def clean_domains(values):
    out = []
    seen = set()
    for raw in values:
        dom = raw.strip().lower().rstrip(".")
        if dom in {"localhost", "localhost.localdomain"} or not DOMAIN_RE.match(dom):
            raise ValueError(f"Invalid domain: {raw}")
        if dom not in seen:
            seen.add(dom)
            out.append(dom)
    return out


def strip_block(text):
    kept = []
    in_block = False
    for line in text.splitlines():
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
    return ("\\n".join(kept) + "\\n") if kept else ""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--hosts-path", default="/etc/hosts")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="*", default=None)
    group.add_argument("--clear", action="store_true")
    args = parser.parse_args()

    target = Path(args.hosts_path).resolve()
    if target != Path("/etc/hosts") and os.geteuid() == 0:
        raise SystemExit("Refusing to modify non-/etc/hosts path as root")

    existing = target.read_text(encoding="utf-8") if target.exists() else ""
    base = strip_block(existing)
    if args.clear or not args.apply:
        updated = base
    else:
        domains = clean_domains(args.apply)
        lines = [BEGIN_MARKER]
        for dom in domains:
            lines.append(f"127.0.0.1 {dom}")
            lines.append(f"::1 {dom}")
        lines.append(END_MARKER)
        block = "\\n".join(lines)
        updated = f"{base.rstrip()}\\n\\n{block}\\n" if base else f"{block}\\n"

    fd, tmp_name = tempfile.mkstemp(prefix=".hosts.momen.", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(updated)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_path, path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


class HostsBlocker:
    """Manages Momen Pro's labeled website blocking section in a hosts file."""

    def __init__(
        self,
        hosts_path: Path | str = DEFAULT_HOSTS_PATH,
        *,
        use_pkexec: bool = True,
        helper_script_path: Path | str | None = None,
        runner: Callable[[Sequence[str]], subprocess.CompletedProcess[str]] | None = None,
    ) -> None:
        self.hosts_path = Path(hosts_path)
        self.use_pkexec = use_pkexec
        self.helper_script_path = (
            Path(helper_script_path)
            if helper_script_path is not None
            else _default_helper_script_path()
        )
        self._runner = runner

    def read_current(self) -> str:
        """Read the current hosts file contents, or empty string if missing."""
        if not self.hosts_path.exists():
            return ""
        return self.hosts_path.read_text(encoding="utf-8", errors="replace")

    def get_blocked_domains(self) -> list[str]:
        """Return domains currently listed in the managed ``# BEGIN MOMEN-PRO`` block."""
        try:
            return parse_managed_domains(self.read_current())
        except OSError:
            return []

    def is_blocked(self) -> bool:
        """Return True if at least one domain is currently blocked in the hosts file."""
        return len(self.get_blocked_domains()) > 0

    def needs_root_for_write(self) -> bool:
        """Return True if writing directly to ``hosts_path`` requires elevation."""
        target = self.hosts_path
        if target.exists():
            return not os.access(target, os.W_OK)
        parent = target.parent
        return not os.access(parent, os.W_OK)

    def ensure_helper_script(self) -> Path:
        """Write/update the standalone ``pkexec`` hosts helper script and return its path."""
        script = generate_pkexec_helper_script()
        self.helper_script_path.parent.mkdir(parents=True, exist_ok=True)
        self.helper_script_path.write_text(script, encoding="utf-8")
        os.chmod(self.helper_script_path, 0o755)
        return self.helper_script_path

    def build_pkexec_command(self, domains: Sequence[str] | None) -> list[str]:
        """Build the ``pkexec`` command to apply *domains* or clear when None/empty."""
        helper = self.ensure_helper_script()
        cmd = ["pkexec", sys.executable, str(helper), "--hosts-path", str(self.hosts_path)]
        if domains:
            cmd.append("--apply")
            cmd.extend(domains)
        else:
            cmd.append("--clear")
        return cmd

    def _run_pkexec(self, domains: Sequence[str] | None) -> HostsUpdateResult:
        if not self.use_pkexec:
            return HostsUpdateResult(
                success=False,
                domains=tuple(domains or ()),
                needs_elevation=True,
                error="Permission denied writing hosts file and pkexec is disabled.",
            )

        if self._runner is None and shutil.which("pkexec") is None:
            return HostsUpdateResult(
                success=False,
                domains=tuple(domains or ()),
                needs_elevation=True,
                error="pkexec is not installed on this system.",
            )

        cmd = self.build_pkexec_command(domains)
        try:
            if self._runner is not None:
                proc = self._runner(cmd)
            else:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=60,
                )
        except (OSError, subprocess.SubprocessError) as exc:
            return HostsUpdateResult(
                success=False,
                domains=tuple(domains or ()),
                used_pkexec=True,
                needs_elevation=True,
                error=str(exc),
            )

        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or f"pkexec exited with {proc.returncode}").strip()
            return HostsUpdateResult(
                success=False,
                domains=tuple(domains or ()),
                used_pkexec=True,
                needs_elevation=True,
                error=err,
            )

        return HostsUpdateResult(
            success=True,
            domains=tuple(domains or ()),
            changed=True,
            used_pkexec=True,
        )

    def apply_block(self, websites: Sequence[BlockedWebsite | str]) -> HostsUpdateResult:
        """Write or update the ``# BEGIN MOMEN-PRO`` section for *websites*."""
        domains = expand_websites(websites)
        if not domains:
            return self.clear_block()

        try:
            existing = self.read_current()
        except OSError as exc:
            return HostsUpdateResult(success=False, error=str(exc))

        updated = update_hosts_content(existing, domains)
        if updated == existing:
            return HostsUpdateResult(success=True, domains=tuple(domains), changed=False)

        try:
            _atomic_write_text(self.hosts_path, updated)
            return HostsUpdateResult(success=True, domains=tuple(domains), changed=True)
        except PermissionError:
            return self._run_pkexec(domains)
        except OSError as exc:
            return HostsUpdateResult(success=False, domains=tuple(domains), error=str(exc))

    def clear_block(self) -> HostsUpdateResult:
        """Remove the ``# BEGIN MOMEN-PRO`` .. ``# END MOMEN-PRO`` section."""
        try:
            existing = self.read_current()
        except OSError as exc:
            return HostsUpdateResult(success=False, error=str(exc))

        updated, removed = strip_managed_block(existing)
        if not removed or updated == existing:
            return HostsUpdateResult(success=True, domains=(), changed=False)

        try:
            _atomic_write_text(self.hosts_path, updated)
            return HostsUpdateResult(success=True, domains=(), changed=True)
        except PermissionError:
            return self._run_pkexec(None)
        except OSError as exc:
            return HostsUpdateResult(success=False, domains=(), error=str(exc))


def _cli(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage Momen Pro /etc/hosts entries.")
    parser.add_argument("--hosts-path", default=str(DEFAULT_HOSTS_PATH))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply", nargs="*", default=None)
    group.add_argument("--clear", action="store_true")
    args = parser.parse_args(argv)

    blocker = HostsBlocker(hosts_path=args.hosts_path, use_pkexec=False)
    if args.clear:
        res = blocker.clear_block()
    else:
        res = blocker.apply_block(args.apply or [])
    if not res.success:
        print(res.error or "Failed to update hosts file", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli())
