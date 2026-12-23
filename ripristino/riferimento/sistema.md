# The bridge system as of 2026-11-19 (reference, not to be applied)

Raspberry Pi 3 Model B Rev 1.2, arm64
Raspberry Pi OS Lite 64 bit, Debian 13 (trixie), pi-gen image 'reference 2026-10-06', kernel 6.18.50+rpt-rpi-v8
Hostname ponte, time zone Europe/Rome, locale en_GB.UTF-8, keyboard it (pc105)
User pi (groups: adm dialout sudo audio video plugdev users input render netdev spi i2c gpio), passwordless sudo
SSH: PasswordAuthentication yes (cloud-init), key access

## Partitions (32 GB SD card)
p1 FAT32 512 MB  /boot/firmware (ro)
p2 ext4   8 GB    root (read only under overlayroot, mounted on /media/root-ro)
p3 ext4   ~21 GB  /srv/dati (rw, noatime, commit=60, nofail, errors=remount-ro): OctoPrint and state

## fstab (original, in /media/root-ro/etc/fstab; PARTUUID = SD card disk id + number)
proc            /proc           proc    defaults          0       0
PARTUUID=<ID>-01  /boot/firmware  vfat    defaults,ro          0       2
PARTUUID=<ID>-02  /               ext4    defaults,noatime  0       1
PARTUUID=<ID>-03  /srv/dati  ext4  defaults,noatime,nofail,commit=60,errors=remount-ro  0  2

## Enabled units (systemctl list-unit-files --state=enabled)
apparmor.service
avahi-daemon.service
cloud-config.service
cloud-final.service
cloud-init-local.service
cloud-init-main.service
cloud-init-network.service
console-setup.service
cron.service
e2scrub_reap.service
enjoybuds-vita.service
keyboard-setup.service
NetworkManager-dispatcher.service
NetworkManager-wait-online.service
NetworkManager.service
octoprint.service
ponte-ap.service
ponte-guardia.service
ponte-reti.service
ponte-schermo.service
regenerate_ssh_host_keys.service
rpi-eeprom-update.service
ssh.service
sshd-keygen.service
sshswitch.service
systemd-pstore.service
systemd-timesyncd.service
udisks2.service
wlap-powersave.service
wpa_supplicant.service
avahi-daemon.socket
cloud-init-hotplugd.socket
remote-fs.target
dpkg-db-backup.timer
e2scrub_all.timer
fstrim.timer
logrotate.timer
portale-login.timer

## Active timers
portale-login.timer (every 2 min), plus the standard ones (logrotate, fstrim, e2scrub_all, dpkg-db-backup)

## System changes beyond setup.sh
- modprobe: blacklist 8192cu (the TL-WN722N v2 dongle uses rtl8xxxu); options rfkill default_state=0
- sysctl: standard ones only (98-rpi.conf)
- no crontab, no custom udev rule
- hostapd.service MASKED (ponte-ap.service starts it)
