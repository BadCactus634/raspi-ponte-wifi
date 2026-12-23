# Rebuilding the bridge from scratch (dead or rewritten SD card)

Rebuild recipe, written on 2026-11-19 looking at the running bridge. It starts from a clean Raspberry Pi OS image
and ends with the bridge in service. No secrets in this folder: the real values are in files the repository does not
contain (listed in step 0).

The main part (network, access point, portal, VPN, screen, guard, watchdog) is done by `setup.sh`, already in the
repository (see `README.md`, "Installation"). This folder adds what `setup.sh` does not cover: the data partition,
OctoPrint, the Kuma heartbeat and a couple of systemd units.

| What | Where |
|---|---|
| `ricrea.sh` | applies the part not covered by `setup.sh` (idempotent) |
| `file/` | copies of the real files of the bridge (systemd units, `vita.sh`, OctoPrint config with placeholders) |
| `riferimento/` | what is on the live bridge: packages, enabled units, nft rules, cleaned NetworkManager profiles, OctoPrint `pip freeze`, cmdline/config.txt |

## Hardware and versions

- Raspberry Pi 3 Model B Rev 1.2 (arm64), 32 GB SD card (16 is enough).
- Raspberry Pi OS **Lite 64 bit**, Debian 13 *trixie* (pi-gen image 2026-10-06, kernel 6.18.50+rpt-rpi-v8). A newer Trixie release is fine.
- TP-Link TL-WN722N v2 USB WiFi dongle (RTL8188EUS, driver `rtl8xxxu`): client of the WiFi network. The internal chip is the access point.
- 3.5" screen (ILI9486 + XPT2046) on the GPIO header, `tft35a` overlay.
- Prusa MK3S+ on USB (`/dev/ttyACM0`), for OctoPrint.
- LAN switch on eth0.

## 0. What you need before starting (not in the repository)

| File | Content | Where it is |
|---|---|---|
| `ponte.conf` | WiFi SSID and password, cloned MAC, dongle MAC, AP SSID/PSK, portal user and password, VPN address, WireGuard keys, MACs not to count | repository root on the PC (in `.gitignore`); copy in the encrypted vault: `-- CIFRATE/ponte-wifi/ponte.conf` |
| `primo-avvio/user-data` | user `pi`, password hash, authorised SSH key | on the PC (in `.gitignore`); copy: `-- CIFRATE/ponte-wifi/primo-avvio/user-data`; can be redone from `user-data.example` |
| `credenziali/` | SSH key, OctoPrint user, password and API key, notes | on the PC (in `.gitignore`); copy: `-- CIFRATE/ponte-wifi/credenziali/` |
| `tft35a.dtbo` | screen overlay | download it (command in `README.md`) |
| Kuma push URL of the bridge | for the heartbeat | vault: `-- CIFRATE/ponte-wifi/kuma_push.env` (copy of the Pi's file), or Kuma (the bridge monitor) |
| WireGuard peer | the bridge is a peer of the single VPN on the VPS; its key is in `ponte.conf` (`VPN_*`) | if `ponte.conf` is lost, generate a new peer on the VPS (`-- CIFRATE/vpn-aruba/LEGGIMI.txt`) |

The folder `-- CIFRATE/ponte-wifi/` has the same structure as the repository: just copy it into the repository folder. If `ponte.conf` is lost there too: redo it from `ponte.conf.example`; the portal and AP passwords must be found again or changed.

## 1. Image and SD card

1. Download Raspberry Pi OS Lite 64 bit (`.img`).
2. Prepare the first boot folder and put it inside the image: `README.md`, "2a. SD card prepared on the PC" (`strumenti/prepara-img.py`), then write with `strumenti/scrivi-sd.ps1` (administrator PowerShell, SHA-256 check). Check that the files are still on the card before removing it.
3. For the data partition (step 3) it is better if the image does **not** expand to the whole card: see below.

## 2. First boot (cloud-init runs `setup.sh` and reboots)

**On site, or with the network cable unplugged**: from here the Pi is a DHCP server on eth0 and, plugged into a home router, would hand out addresses on your LAN.

Place the Pi with dongle, screen and switch, power on, wait 2-3 minutes (there is a reboot). Log in `/var/log/ponte-setup.log`.
The WiFi portal recognises the bridge by its MAC (the internal chip's, which never changes: it is the same Pi): no new login needed, and if it is, `portale-login` tries it by itself.

Minimum check: `nmcli con show --active` (ponte-wifi, ponte-lan, wg-ponte) and `systemctl is-active ponte-ap ponte-guardia ponte-reti ponte-schermo`.

## 3. Data partition `/srv/dati` (NOT tested from scratch in this form)

Layout of the working bridge: `p1` FAT32 512 MB (`/boot/firmware`), `p2` ext4 8 GB (root), `p3` ext4 the rest (`/srv/dati`).
`/srv/dati` holds OctoPrint (venv of about 250 MB and data) and the heartbeat state: it is the only writable part when root is read only.

Two ways:

- **Before writing the SD card** (recommended): from Linux, shrink the root partition of the image (`e2fsck -f`, `resize2fs`, rewrite the table with `sfdisk` keeping the same label-id) so that free space is left at the end; then create `p3` on it.
- **After** the first boot: root must be shrunk from another system (a mounted root cannot be shrunk).

Then, on the Pi:

```bash
sudo mkfs.ext4 /dev/mmcblk0p3
sudo mkdir -p /srv/dati
ID=$(sudo blkid -s PTUUID -o value /dev/mmcblk0)        # disk id: the PARTUUIDs are <ID>-01, -02, -03
echo "PARTUUID=${ID}-03  /srv/dati  ext4  defaults,noatime,nofail,commit=60,errors=remount-ro  0  2" | sudo tee -a /etc/fstab
sudo mount /srv/dati && findmnt /srv/dati
```

(The original `fstab` already has `PARTUUID=<ID>-01` and `-02` written by pi-gen: your `<ID>` is the new card's, not the old bridge's.)

## 4. Part not covered by `setup.sh`

```bash
git clone https://github.com/BadCactus634/raspi-ponte-wifi.git && cd raspi-ponte-wifi/ripristino
sudo bash ricrea.sh
```

It does: packages (`python3-venv`, `hostapd`, `iw`, `curl`, `ustreamer`), `webcam` unit (USB, port 8080; the device path is that of this webcam), `hostapd` masked, `octoprint`, `enjoybuds-vita`, `wlap-powersave` units, `systemd-remount-fs` override (with root in overlay the remount always exits with status 1: not a fault), `vita.sh`, OctoPrint 1.11.8 venv with the versions of the live bridge, `config.yaml` and printer profile from a template.

By hand, because they are secrets:

1. `/srv/dati/stato/kuma_push.env`: put the real push URL (`KUMA_PUSH_URL=...`).
2. `/srv/dati/octoprint/base/config.yaml`: replace `api.key` with the one in `credenziali/octoprint-apikey.txt`.
3. OctoPrint user (name and password in `credenziali/octoprint.txt`):
   `sudo -u pi /srv/dati/octoprint/venv/bin/octoprint --basedir /srv/dati/octoprint/base user add <user> --password '<password>' --admin`
4. Reboot: `sudo reboot`.

## 5. Connecting the printer

`autoconnect` is off on purpose (connecting resets the printer). With the Prusa on and on USB:

```bash
curl -s -X POST http://10.42.0.1:5000/api/connection -H "X-Api-Key: <API key>" -H "Content-Type: application/json" \
  -d '{"command":"connect","port":"/dev/ttyACM0","baudrate":115200}'
```

OctoPrint listens on port 5000 on LAN (10.42.0.1), AP (10.42.1.1) and VPN; the unit adds an nft rule that blocks it from `wlwan` (the upstream network). If the printer shows "Offline" after a reboot, that is normal: connect it again as above.

Webcam in OctoPrint (Settings > Classic Webcam): stream `http://10.77.0.3:8080/stream`, snapshot `http://127.0.0.1:8080/snapshot`, 4:3.

Print notifications and power off at the end of a print (`stampante-guardia`): write `/srv/dati/stato/telegram.env` (600, user `pi`) with
`TELEGRAM_TOKEN`, `TELEGRAM_CHAT_ID` and `PRESA` (`http://...local` address of the printer's Shelly plug), then
`python -B /srv/dati/stato/stampante-guardia.py --prova` with the python of the OctoPrint venv.

Commands from the home bot (`stampante-cmd.py`): in `authorized_keys` of `pi` one line for the bot key,
`restrict,command="/srv/dati/octoprint/venv/bin/python -B /srv/dati/stato/stampante-cmd.py" <public key>` (with root in
overlay write it in `/media/root-ro` too). The key can only run that program, which checks the state again before acting.

Failed print detection (Obico plugin, installed by `ricrea.sh`): in OctoPrint, Obico settings, point to your own Obico
server, turn video streaming off (the Pi 3 sends pictures only) and link the printer with the code given by the server.

## 6. Backup networks (optional)

The phone hotspot (priority 50) is a profile added by hand with `strumenti/aggiungi-rete.sh` (see `README.md`, "Adding a network"); it is not in `ponte.conf`.

## 7. Read only SD card (with the service working)

```bash
sudo raspi-config nonint do_overlayfs 0 && sudo reboot      # enable
grep -o 'overlayroot=[^ ]*' /boot/firmware/cmdline.txt     # must be  overlayroot=tmpfs:recurse=0
```

**Pitfall**: `cmdline.txt` needs `overlayroot=tmpfs:recurse=0`. Without `recurse=0` the overlay covers `/srv/dati` and OctoPrint starts with no data. If it is missing, edit it (with `/boot/firmware` remounted read write: `sudo mount -o remount,rw /boot/firmware`) and reboot.
To change something later: `do_overlayfs 1`, reboot, change, `do_overlayfs 0`, reboot; or `strumenti/installa-a-caldo.sh` (see `README.md`). The bridge's `cmdline.txt` is in `riferimento/boot-cmdline-config.txt`.

## 8. Final check

```bash
findmnt /                 # overlay on overlayroot
findmnt /srv/dati         # /dev/mmcblk0p3, rw
cat /proc/cmdline         # contains overlayroot=tmpfs:recurse=0
nmcli con show --active   # ponte-wifi (on wlwan), ponte-lan (eth0), wg-ponte
ip -br a                  # eth0 10.42.0.1, wlap 10.42.1.1, wlwan with the network's DHCP, wg-ponte
systemctl is-active ponte-ap ponte-guardia ponte-reti ponte-schermo octoprint enjoybuds-vita
journalctl -t portale-login -n 5 --no-pager      # result of the last login
sudo nft list ruleset | grep -E "ponte-ap|octoprint|nm-shared-eth0"    # compare with riferimento/nft-ruleset-vivo.txt
curl -s http://10.42.0.1:5000/api/version -H "X-Api-Key: <API key>"    # OctoPrint 1.11.8
ping -c1 <an address inside the VPN>             # the VPN is up
```

From the PC: from the `ponte` WiFi and from the switch you reach the internet; from the switch and the WiFi you do **not** reach the VPN (intended rule). The screen shows the status page and turns off from 23:00 to 7:30.

## What does NOT come back after a rebuild

- G-code files uploaded to OctoPrint, history, users and sessions (the user is created again at step 4).
- The Pi's SSH host keys: new ones; on the PC `ssh-keygen -R 10.42.0.1` (and the alias) and confirm the new fingerprint.
- WiFi profiles added with `aggiungi-rete.sh` (step 6).
- The bridge log (volatile by choice).

## Not tested

`ricrea.sh` is only checked with `bash -n` and `shellcheck`: it has not been run on a clean Pi. Step 3 (creating the data partition) is described, not tested from scratch in this form.
