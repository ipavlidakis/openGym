# openGym in a small VM on an Apple silicon Mac

One [Tart](https://github.com/openai/tart) VM runs the files from
[../compose-pinned](../compose-pinned/README.md): Alpine Linux (official cloud image, checksum
pinned), 1 CPU, 1 GB RAM, 4 GB sparse disk, Docker and nothing else added.

```
browser / phone -> your HTTPS -> 127.0.0.1:18080 on the Mac
                                   | SSH forward
                                 VM loopback :18080 -> web -> api -> /data
                                                                     | virtio-fs
                                                        ~/Services/opengym/data on the Mac
```

## Set up

```bash
brew install openai/tools/tart
# Homebrew asks you to trust the tap's formulae: brew trust --formula openai/tools/softnet

./opengym-vm create                         # downloads ~66 MB, builds the VM
cp ../compose-pinned/compose.yaml compose.override.yaml ~/Services/opengym/
cp ../compose-pinned/.env.example ~/Services/opengym/.env      # then edit RP_ID and ORIGIN
./opengym-vm install                        # two launch agents: the VM and the forward
opengym-vm deploy                           # copies the three files in, starts openGym
opengym-vm status
```

Then HTTPS and the checks in the Compose README.

## Everyday

| Command | |
|---|---|
| `opengym-vm status` | VM, containers, memory, disk, health |
| `opengym-vm stop` | shuts the VM down cleanly and unloads both agents; down until `start` or your next login. `tart stop` cuts the power, and the agent then starts the VM again |
| `opengym-vm start` | starts it again |
| `opengym-vm deploy` | after changing `compose.yaml` or `.env` in `~/Services/opengym` |
| `opengym-vm ssh [command]` | a shell in the VM |
| `tart list`, `tart get opengym` | Tart's own view |

Logs: `~/Services/opengym/vm/run.log` and `tunnel.log`.

## How it is protected

- **Data stays on the Mac.** Only `~/Services/opengym/data` is shared, with the tag
  `opengym-data`. The API's volume is that share, mounted by Docker. A VM started without it
  (plain `tart run opengym`) fails the mount and runs no API, so nothing is written inside the VM.
  `opengym-vm run` refuses to start if the folder is gone.
- **Shutdown.** `opengym-vm stop`, logging out and shutting down the Mac ask the VM to power off
  cleanly. A VM that has not done so after 60 seconds (hung, or still in its first seconds of boot)
  is killed.
- **Restart.** Whenever Tart exits for any other reason (a crash, a virtualization error even with
  exit code 0, `poweroff` inside the guest), launchd starts it again, at most once every 15 seconds,
  and the forward reconnects. Every boot runs `docker compose up -d`. A VM that hangs without
  exiting is not detected.
- **One writer.** Over virtio-fs, another process reading a file while it is replaced can briefly
  get "file not found" (never half a file). openGym's API is one process that reads and writes in
  turn, so it is not affected. Do not point another reader or writer, such as the MCP server's
  `DATA_DIR` mode, at the folder while the VM runs.
- **Network.** Tart's default NAT: the VM is not reachable from your LAN. SSH with a key
  (`~/Services/opengym/vm/id_ed25519`) is its only open port; openGym listens on loopback, on both
  sides.

To check the agents' stop and restart behaviour with a fake Tart, leaving your VM alone:
`./test.sh` (about two minutes).

## Limits

- Launch agents run in a logged-in session: after a restart, openGym is back once you log in.
- Anyone with your Mac account can reach the data folder and the VM's key.
- Updating the guest: `opengym-vm ssh 'apk upgrade'`, then `opengym-vm stop` and `start`.
- After an openGym image update, free the old images: `opengym-vm ssh docker image prune -a`.

## Moving to a cloud server

The VM is disposable: `~/Services/opengym/data` is the whole of your data. Follow "Move to
another server" in the Compose README. To stop the source for good, including at the next login:

```bash
opengym-vm stop
launchctl disable gui/$(id -u)/com.local.opengym-vm
```

Once the source has stopped, create the private migration archive on the Mac:

```bash
(umask 077; tar -C ~/Services/opengym -czf opengym-data.tgz data) && shasum -a 256 opengym-data.tgz
```

To roll back: `launchctl enable gui/$(id -u)/com.local.opengym-vm`, then `opengym-vm start`.
Do not copy `compose.override.yaml` to the Linux server; it uses `./data`.
