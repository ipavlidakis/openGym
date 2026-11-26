# openGym, pinned and private

The official openGym 1.4.5 images, pinned by their multi-arch digests, with the web container on
loopback only. Runs the same on any Linux server with Docker Engine and the Compose plugin. For an
Apple silicon Mac, [../tart](../tart/README.md) runs these files in a small Linux VM.

Everything openGym keeps is in `./data`. Nothing here makes backups on a schedule.

## Start

```bash
mkdir -p ~/opengym && cp compose.yaml ~/opengym/ && cp .env.example ~/opengym/.env
cd ~/opengym          # edit .env: RP_ID and ORIGIN
docker compose up -d
```

Put HTTPS in front of `127.0.0.1:18080`. With Tailscale, reachable from your own tailnet only:

```bash
tailscale serve --bg --https=8443 http://127.0.0.1:18080
# .env: RP_ID=<machine>.<tailnet>.ts.net
#       ORIGIN=https://<machine>.<tailnet>.ts.net:8443
```

## Check

```bash
curl -fsS "$ORIGIN/api/health"          # "ok":true and "writable":true

# What the iPhone app's WebView sends first. Expect 204 and
# Access-Control-Allow-Origin: capacitor://localhost
curl -si -X OPTIONS "$ORIGIN/api/pair/redeem" -H 'Origin: capacitor://localhost' \
  -H 'Access-Control-Request-Method: POST' -H 'Access-Control-Request-Headers: content-type'
```

## First profile and phone

1. Open `ORIGIN` in a browser and create the profile with a passkey. Change a setting or log
   something, so the profile has synced once.
2. In the browser: **Settings → Account → Pair the mobile app**. On the iPhone: **Settings →
   Account → Connect to my server**, with the same address and the code.
3. If the phone asks whether to add this device's data and you want the server profile unchanged,
   choose **Keep profile as is**. What is only on the phone is then not added.
4. Optional: `INVITE_ONLY=1` in `.env`, then `docker compose up -d`.

## Update

Stop the stack with `docker compose stop` before taking a manual copy of `data/`.
Change both image lines to the new tag and index digest, then
`docker compose pull && docker compose up -d`.

## Move to another server

Only one server may take writes at any moment. openGym does not merge two servers.

1. On the phone, **Settings → Account → Server & sync**: no changes waiting.
2. Stop the source and leave it stopped: `docker compose stop`.
3. Copy the **whole** data folder (users, passkeys, profiles, `secret`, `vapid.json`, `uploads/`)
   over a private connection. The archive can sign anyone in: protect it and delete it afterwards.
   ```bash
   (umask 077; tar -C ~/opengym -czf opengym-data.tgz data) && shasum -a 256 opengym-data.tgz
   # destination: compare the checksum (sha256sum), then
   sudo tar -C ~/opengym -xzpf opengym-data.tgz
   ```
4. On the destination, add `compose.yaml` and `.env`, set up HTTPS, then `docker compose up -d`.
   `/api/health` must show the same number of users as the source.

**Same hostname** (the name moves with the server): passkeys, the phone and API tokens keep
working.

**New hostname**: passkeys are bound to the old one. With the new `RP_ID` and `ORIGIN` running, make
a one-time code on the destination:

```bash
docker compose exec api node recover.js "Profile name"      # or: --id <account id>
```

On the new address choose **Lost access? → I have a code**. That browser gets a new passkey for the
same profile. The code also **signs the profile out everywhere**: make a new Plans & routines API
token (and run the importer's `login` again, with the new address in
`~/.config/opengym-plan/url`), and pair the phone again.

5. Check it is the same profile: **Settings → Account → Account ID** matches the source, and the
   routines and recent workouts are there. Keep the stopped source until then.

## Roll back

Decide which copy holds the newest writes. That one, whole, becomes the only writer. Never merge
files of two data folders by hand.

- **Nothing was written on the destination**: stop it, start the source. Its data was never
  changed. Pair the phone with the source again if you had moved it.
- **The destination took writes**: stop it. Set the source's folder aside
  (`mv data data.before-rollback`), copy the destination's whole `data` back, start the source.
  If `recover.js` ran, sign in with the old passkey, then make a new token and pair again.
- **Both took writes**: keep the copy with the more important changes as above. Bring the rest
  over through openGym itself: a phone keeps unsynced changes and adds them when paired with the
  same account again, and importing a coach PDF again under the same label adds nothing twice.
  Re-enter anything else by hand.
