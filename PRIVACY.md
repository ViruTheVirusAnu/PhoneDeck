# PhoneDeck Privacy Policy

Effective date: 2026-12-18

PhoneDeck is a local-network control panel. The Android app and the laptop service are designed to keep your data
on your own devices.

## What is collected

**Nothing is sent to the PhoneDeck project, and there is no analytics, advertising, account, or cloud service.**

On your phone, the Android app stores:

- laptop addresses you have entered, so you can reconnect;
- the pairing token for each laptop, encrypted with a key held in the Android Keystore;
- ordinary app preferences, such as the last selected laptop.

On your laptop, the PhoneDeck service stores:

- paired-device records, including a one-way hash of each pairing token, the device name, and the last seen
  address;
- your deck layout, apps, commands, sounds, scenes and settings in `~/.config/phonedeck/config.json`;
- rotating configuration backups in the same folder.

## Network traffic

The phone talks directly to the laptop address you enter over your local network. It does not use a relay, a
third-party server, or the public internet. PhoneDeck intentionally refuses non-private addresses.

For LAN discovery, the Android app sends a small UDP broadcast probe and the laptop replies only to local peers
with its display name, HTTP port, protocol and version. Discovery traffic never contains pairing codes, tokens,
device lists or configuration.

## Permissions

The Android app requests network access and an optional `CAMERA` permission. The camera is used only when you tap
**Scan QR** to decode a pairing QR code on-device; no photo or video is saved, streamed or uploaded. The app does
not request microphone, location, contacts or storage access. Optional laptop features (clipboard, fan control,
app management) are separately permissioned on the laptop and are off by default.

## Removing your data

- Unpair a phone from the laptop: `phonedeck revoke <device-id>` or use the phone's Unpair button.
- Uninstall the Android app to remove its local addresses and tokens.
- Run `uninstall.sh --purge` on the laptop to remove the service and its settings.

## Contact

Report privacy questions or security issues through the repository's issue tracker. Do not include pairing
tokens, private addresses, or other sensitive details in a public issue.
