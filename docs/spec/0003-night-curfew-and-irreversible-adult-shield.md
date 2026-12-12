# Spec 0003: Night Curfew (11 PM → Fajr) & Irreversible Adult / VPN Shield

> Cross-platform specification and step-by-step implementation guide shared between **Momen Pro (Linux GTK4)** and **Momen Pro (Android / Expo)**.

---

## 1. Goals & Behavioral Guarantees

1. **Night Curfew (11:00 PM → Fajr)**:
   - Every night starting at a configurable bedtime (default **23:00 / 11:00 PM**) and ending when **local Fajr begins**, all web browsers (plus any user-selected blocked apps) are automatically blocked and an overlay/curfew screen is shown.
   - Uses the user's real astronomical Fajr schedule (from coordinates, Fiqh, and calculation method).
   - Handles midnight wraparound cleanly:
     - `23:00`–`23:59` → active until **tomorrow's Fajr**.
     - `00:00`–`(Fajr - 1m)` → active until **today's Fajr**.
     - `Fajr`–`22:59` → inactive.
   - Cannot be disabled during an active curfew when Guardian Lock is armed without Guardian verification (`emergency_bypass` or Friend Secret Key).

2. **Irreversible Adult Content & Anti-VPN Shield**:
   - **Irreversible state**: Once the user confirms and enables `adultShield.locked = true`, **no action in the app UI, config loader, or Guardian unlock flow can set `adultShield.locked` back to `false`**.
   - **Multi-layer enforcement** (defense against browser DoH, `/etc/hosts` tampering, and VPN bypasses):
     1. **Family-Safe DNS**: Force CleanBrowsing Adult Filter (`185.228.168.10`, `185.228.169.11`) and Cloudflare Family (`1.1.1.3`, `1.0.0.3`).
     2. **Disable DNS-over-HTTPS (DoH)**: Prevent browsers from bypassing system DNS/hosts via built-in DoH endpoints.
     3. **Permanent Domain Blocklist**: Block known adult domains and major DoH resolver domains (`dns.google`, `cloudflare-dns.com`, `mozilla.cloudflare-dns.com`, `dns.quad9.net`, `dns.adguard-dns.com`, etc.) permanently (never cleared when prayer windows end).
     4. **Anti-VPN Enforcement**: Block VPN client apps in the foreground/background and block VPN tunnel interfaces/ports at the OS firewall/VPN layer.

3. **Threat Model & Honest Security Boundary**:
   - Software on a user-owned device can stop accidental/impulsive bypasses, incognito/DoH tricks, and standard VPN apps.
   - True hardware/root permanence requires either a **non-root daily user account** (Linux: trusted Guardian holds `sudo`; Android: Device Owner / Parental Control or Guardian-held PIN on Private DNS + System Settings lock).

---

## 2. Shared Data Model (Copy Directly Into TypeScript & Python)

### 2.1 `NightCurfewConfig`

```ts
export interface NightCurfewConfig {
  enabled: boolean;          // default: false
  startHour: number;         // 0..23, default: 23 (11:00 PM)
  startMinute: number;       // 0..59, default: 0
  blockBrowsers: boolean;    // default: true
  blockWebsites: boolean;    // default: true
}
```

### 2.2 `AdultShieldConfig`

```ts
export interface AdultShieldConfig {
  /** Once true, MUST remain true forever across saves, reloads, and rotations. */
  locked: boolean;           // default: false
  lockedAtMs: number | null; // epoch ms when permanently locked
  blockVpnApps: boolean;     // default: true
  disableBrowserDoh: boolean;// default: true
  enforceFamilyDns: boolean; // default: true
}
```

### 2.3 Extensions to `BlockerConfig` & `ScheduleEvaluation`

- Add `nightCurfew: NightCurfewConfig` and `adultShield: AdultShieldConfig` to `BlockerConfig`.
- **Irreversibility invariant in storage/state layer**:
  - Whenever saving or merging `BlockerConfig`, if the previously persisted config already had `adultShield.locked === true`, force `next.adultShield.locked = true` and preserve the original `lockedAtMs`.
  - Never expose a toggle-off or reset method for `adultShield.locked`.
- Add to `ScheduleEvaluation`:
  - `curfewActive: boolean`
  - `curfewRemainingMinutes: number`
  - `curfewEndLabel: string` (e.g. `"Fajr (5:15 AM)"`)
- Add `"night_curfew"` to `EnforcementStatus.reason` (`"disabled" | "bypass" | "active_window" | "missed_prayer" | "night_curfew" | "clear"`).

---

## 3. Night Curfew Evaluation Algorithm (Platform-Agnostic)

Given local `now` (`dt`), `startMinutes = startHour * 60 + startMinute`, `currentMinutes = dt.hour * 60 + dt.minute`:

1. Compute today's prayer schedule → get `todayFajrStartMinutes`.
2. Compute tomorrow's prayer schedule (`dt + 1 day`) → get `tomorrowFajrStartMinutes`.
3. Check two cases (normal overnight curfew where `startMinutes > todayFajrStartMinutes`, e.g. `23:00 > 05:15`):
   - **Pre-midnight** (`currentMinutes >= startMinutes`):
     - `curfewActive = true`
     - `curfewRemainingMinutes = (1440 - currentMinutes) + tomorrowFajrStartMinutes`
   - **Post-midnight before Fajr** (`currentMinutes < todayFajrStartMinutes`):
     - `curfewActive = true`
     - `curfewRemainingMinutes = todayFajrStartMinutes - currentMinutes`
   - **Otherwise** (`todayFajrStartMinutes <= currentMinutes < startMinutes`):
     - `curfewActive = false`
     - `curfewRemainingMinutes = 0`
4. Edge case (same-day window if user ever configures `startMinutes < todayFajrStartMinutes`, e.g. `01:00` → Fajr):
   - Active iff `startMinutes <= currentMinutes < todayFajrStartMinutes`.
5. In `evaluateEnforcement(...)`:
   - If `config.enabled && !bypassActive`:
     - Block if `activeWindow != null` (`"active_window"`), OR `isLockedForDay` (`"missed_prayer"`), OR `curfewActive` (`"night_curfew"`).
   - When `curfewActive` and `nightCurfew.blockBrowsers === true`, merge the platform's browser package/process list into the enforced blocked-app set.

---

## 4. UX Flow (Identical Across Linux & Android)

### Step A — Night Curfew Card (in Guard Tab)
1. Header: `NIGHT CURFEW (11 PM → FAJR)`.
2. Master switch: **Enable Night Curfew**.
3. Bedtime selector pills: `22:00` (10:00 PM), `22:30`, `23:00` (11:00 PM, default), `23:30`, `00:00`, plus read-only pill showing `Ends at Fajr (HH:MM AM)`.
4. Switch: **Block all web browsers during curfew** (default ON).
5. When active:
   - Status banner displays `NIGHT CURFEW` badge and remaining time until Fajr.
   - Full-screen overlay shows `"Night Curfew Active — Browsers paused until Fajr"`.

### Step B — Irreversible Adult & VPN Shield Card (in Guard Tab)
1. Header: `ADULT CONTENT & ANTI-VPN SHIELD` + badge `OFF` or `PERMANENTLY ARMED`.
2. Clear warning copy explaining:
   - Blocks adult websites permanently (independent of prayer windows).
   - Forces Family-Safe DNS & disables browser DNS-over-HTTPS.
   - Blocks VPN apps & VPN tunnels so the shield cannot be bypassed.
   - **This action is irreversible once confirmed.**
3. Action button: **Enable Adult Shield Permanently**.
4. **Confirmation Modal** (required before arming):
   - Title: `"Enable Irreversible Adult Shield?"`
   - Body: `"Once activated, Adult Content & VPN Shield cannot be turned off inside Momen Pro. Are you sure you want to lock this permanently?"`
   - Primary destructive/gold button: `"Yes, Lock Permanently"` / `"Cancel"`.
5. After confirmation:
   - Persist `adultShield.locked = true`, `lockedAtMs = Date.now()` immediately.
   - Trigger OS enforcement setup (Linux: `pkexec` system installer; Android: VPN + Private DNS + Accessibility/Device Admin wizard).
   - Replace enable button with locked immutable status + `"Re-apply System Shield"` (re-applies enforcement if OS settings changed; never removes it).

---

## 5. Linux Implementation Series (`momen-pro-linux`)

1. **Models & Storage** (`momen_pro/models.py`, `momen_pro/core/storage.py`):
   - Add `NightCurfewConfig` and `AdultShieldConfig` to `BlockerConfig`.
   - Enforce irreversibility in `Storage.save_blocker_config`: never allow `adult_shield.locked` to revert from `True` to `False`.
2. **Schedule** (`momen_pro/blocker/schedule.py`):
   - Evaluate `night_curfew` (`23:00` → next Fajr) in `evaluate_blocker_schedule` and `evaluate_enforcement`.
3. **Browser + VPN Process Lists** (`momen_pro/blocker/adult_shield.py`, `daemon.py`):
   - `KNOWN_BROWSER_TARGETS`: `firefox`, `google-chrome`, `chrome`, `chromium`, `chromium-browser`, `brave`, `brave-browser`, `microsoft-edge`, `msedge`, `vivaldi`, `opera`, `librewolf`, `epiphany`, `falkon`, `tor`, `tor-browser`.
   - `KNOWN_VPN_TARGETS`: `openvpn`, `wg-quick`, `wireguard`, `protonvpn`, `protonvpn-app`, `nordvpn`, `mullvad-vpn`, `mullvad-gui`, `windscribe`, `expressvpn`, `surfshark`, `tailscale`, `tor`, `tor-browser`.
   - `GuardDaemon.tick()` kills `KNOWN_VPN_TARGETS` 24/7 whenever `adult_shield.locked` is `True`, and blocks `KNOWN_BROWSER_TARGETS` whenever `status.curfew_active` is `True`.
4. **System-Level Privileged Enforcer (`pkexec`)**:
   - `/etc/hosts` section `# BEGIN MOMEN-PRO-ADULT-SHIELD` .. `# END MOMEN-PRO-ADULT-SHIELD` (adult domains + DoH endpoints like `dns.google`, `cloudflare-dns.com`, `mozilla.cloudflare-dns.com`, `dns.quad9.net`, `dns.adguard-dns.com`).
   - Browser managed policies disabling DoH:
     - `/etc/firefox/policies/policies.json`
     - `/etc/opt/chrome/policies/managed/momen-pro-shield.json`
     - `/etc/chromium/policies/managed/momen-pro-shield.json`
     - `/etc/brave/policies/managed/momen-pro-shield.json`
   - `systemd-resolved` drop-in `/etc/systemd/resolved.conf.d/99-momen-pro-adult-shield.conf` → `DNS=185.228.168.10 1.1.1.3`, `FallbackDNS=185.228.169.11 1.0.0.3`.
   - `nftables` firewall `/etc/nftables.d/momen-pro-adult-shield.nft` + root systemd unit `/etc/systemd/system/momen-pro-adult-shield.service`:
     - Drops outbound port `53`/`853` to any IP not in `{127.0.0.1, 127.0.0.53, 185.228.168.10, 185.228.169.11, 1.1.1.3, 1.0.0.3}`.
     - Drops outbound traffic on VPN tunnel interfaces (`tun*`, `wg*`, `ppp*`) and VPN ports (`1194`, `51820`, `1701`, `500`, `4500`).

---

## 6. Android / Expo Implementation Series (`momen-pro`)

Copy the exact same flow into `momen-pro` (`src/blocker/` + native Kotlin module under `android/`):

1. **JS/TS Models & Schedule (`src/blocker/types.ts`, `src/blocker/scheduleEvaluator.ts`, `src/blocker/BlockerContext.tsx`)**:
   - Add `NightCurfewConfig` and `AdultShieldConfig` (`locked: boolean`, `lockedAtMs: number | null`).
   - In `BlockerPrefs` (and AsyncStorage/MMKV persistence): enforce `if (prev.adultShield.locked) next.adultShield.locked = true` so no UI action or state update can clear it.
   - Add Night Curfew check (`23:00` → tomorrow's Fajr / today's Fajr) to `evaluateEnforcement`.
   - Sync `adultShieldLocked` and `nightCurfewEnabled` to the Guardian server (`POST /api/guardian/status`).

2. **Browser Package List & VPN Package List (Android Native Kotlin)**:
   - `BROWSER_PACKAGES`:
     `com.android.chrome`, `org.mozilla.firefox`, `com.brave.browser`, `com.microsoft.emmx`, `com.opera.browser`, `com.opera.mini.native`, `com.duckduckgo.mobile.android`, `com.sec.android.app.sbrowser`, `com.kiwibrowser.browser`, `com.vivaldi.browser`, `org.torproject.torbrowser`.
   - `VPN_PACKAGES`:
     `com.protonvpn.android`, `com.nordvpn.android`, `net.mullvad.mullvadvpn`, `com.windscribe.vpn`, `com.expressvpn.vpn`, `com.surfshark.vpnclient.android`, `com.wireguard.android`, `de.blinkt.openvpn`, `net.openvpn.openvpn`, `com.cloudflare.onedotonedotonedotone`, `org.torproject.android`, `com.tailscale.ipn`.

3. **Android Local `VpnService` (Always-On Adult DNS + Anti-VPN Lock)**:
   - Implement `MomenShieldVpnService : VpnService`:
     - Establish a local TUN interface (`Builder().addAddress("10.120.0.1", 32).addDnsServer("185.228.168.10").addRoute("185.228.168.10", 32)` and intercept UDP/TCP port `53` & `853` / DoH IPs).
     - **Important Android behavior**: Android allows **only ONE active VPN at a time**. When `MomenShieldVpnService` is active with **Always-On VPN + Block connections without VPN** enabled in Android Settings:
       - No third-party VPN app can take over without disconnecting Always-On VPN.
       - Forward DNS queries only to CleanBrowsing Adult Filter (`185.228.168.10`) or drop adult + DoH hostnames (`dns.google`, `cloudflare-dns.com`, `mozilla.cloudflare-dns.com`, `dns.quad9.net`) directly in the TUN DNS forwarder with `NXDOMAIN` / `0.0.0.0`.
   - Also guide the user to set Android **Private DNS** (`Settings → Network & internet → Private DNS`) to `adult-filter-dns.cleanbrowsing.org`.

4. **Android `AccessibilityService` + `DeviceAdminReceiver` Anti-Tamper**:
   - In `MomenBlockerAccessibilityService`:
     - Whenever `curfewActive` is true, immediately intercept & show the full-screen Curfew Lock Activity if the foreground package is in `BROWSER_PACKAGES` or `blockedApps`.
     - Whenever `adultShield.locked` is true:
       - Block launching any app in `VPN_PACKAGES`.
       - Block navigating to Settings pages for **Private DNS**, **VPN**, **Apps → Momen Pro → Uninstall/Force Stop**, or **Chrome/Firefox DoH flags (`chrome://flags`)** unless temporarily authorized by a valid Guardian approval code (`uninstall_app`) — and **never** allow turning off `adultShield.locked`.
   - Use `DeviceAdminReceiver` (`antiUninstallLocked = true`) so Momen Pro cannot be uninstalled cleanly without Guardian approval.

5. **Guardian Server Sync Compatibility**:
   - `POST /api/guardian/status` accepts optional `nightCurfewEnabled` and `adultShieldLocked` booleans and surfaces them on the Guardian Friend Portal (`/guardian/:profileId`).
