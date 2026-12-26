# Try and install AURA

You need a 64-bit PC with at least 4 GB of memory, 30 GB of free space, an internet connection, and a USB stick of 8 GB or more. **Everything on the stick will be erased.**

## 1. Get the image

Open the latest successful run of the **AURA operating system** workflow on GitHub and download `aura-live-image`. You need to be signed in to GitHub. Unzip it; the image ends in `.iso`.

To check the download, compare this with the value in `SHA256SUMS`:

```powershell
Get-FileHash .\aura-*.iso
```

## 2. Put it on a USB stick

Use [Rufus](https://rufus.ie) on Windows: choose the stick, choose the image, press Start, and pick **DD image** if it asks.

## 3. Before you touch Windows

Skip this if you only want to try AURA from the stick.

1. **Back up your files** to another drive. Changing partitions can go wrong with any system.
2. **Save your BitLocker key.** If Windows encrypts your drive, it may ask for the recovery key afterwards. Find it at <https://account.microsoft.com/devices/recoverykey>.
3. **Turn off Fast Startup**, or AURA can't safely open your Windows drive: Control Panel, Power Options, *Choose what the power buttons do*, untick *Turn on fast startup*.
4. **Make room from inside Windows:** open *Disk Management*, right-click C:, choose *Shrink Volume*, and free at least 30 GB (60 GB is comfortable). If BitLocker is on, this is the only safe way to shrink the drive.

## 4. Start from the stick

Restart and open the boot menu. The key is usually F12 (Dell, Lenovo), F9 (HP), F8 (Asus) or Esc. Turn **Secure Boot** off in the firmware settings if the stick doesn't start.

AURA starts to a full desktop. Nothing on your computer has changed. Check that Wi-Fi, sound and the touchpad work before you go further.

## 5. Install

The installer opens by itself. At the disk step:

- **Keep Windows:** choose *Replace a partition* and pick the free space you made, or *Install alongside*.
- **Use only AURA:** choose *Erase disk*. This deletes Windows and everything else on that disk.

It downloads several gigabytes, so allow anything from twenty minutes to a couple of hours. Then restart and remove the stick.

If both systems are installed, a menu at startup lets you choose. If it starts Windows directly, choose AURA in the firmware's boot order. If Windows is missing from the menu, start AURA and run:

```bash
aura repair-boot
```

## 6. Afterwards

- Set up backups with **Vorta**. AURA's version history protects the system, not your files.
- Run `aura doctor` if something seems off.
- If an update misbehaves, choose an older version in the startup menu, then run `aura rollback`.

## Remove AURA

Start Windows, delete AURA's partition in *Disk Management* and extend C: into the space. Then choose *Windows Boot Manager* first in the firmware's boot order.
