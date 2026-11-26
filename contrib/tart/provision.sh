# Runs once, as root, on the VM's first boot (tiny-cloud user-data). `opengym-vm create` puts
# `#!/bin/sh` and PUBKEY="..." above it.
set -eu
exec >/var/log/opengym-provision.log 2>&1
set -x

# SSH first, so a later failure can be looked at. Keys only: it is the one thing listening on the
# VM's network. openGym binds the VM's loopback and reaches the Mac through an SSH forward.
mkdir -p /root/.ssh
echo "$PUBKEY" > /root/.ssh/authorized_keys
chmod 700 /root/.ssh
chmod 600 /root/.ssh/authorized_keys
sed -i 's/^root:!/root:*/' /etc/shadow    # a "!" password makes sshd refuse the key too
cat > /etc/ssh/sshd_config.opengym <<'EOF'
PermitRootLogin prohibit-password
PasswordAuthentication no
KbdInteractiveAuthentication no
AllowTcpForwarding local
AllowAgentForwarding no
X11Forwarding no
EOF
# First match wins in sshd_config, so these go on top.
cat /etc/ssh/sshd_config.opengym /etc/ssh/sshd_config > /etc/ssh/sshd_config.new
mv /etc/ssh/sshd_config.new /etc/ssh/sshd_config
rm /etc/ssh/sshd_config.opengym
sshd -t
rc-service sshd restart

# Tart finds the VM's address by its network card, so DHCP must identify itself by that.
if [ -f /etc/dhcpcd.conf ]; then
    sed -i 's/^duid.*/clientid/' /etc/dhcpcd.conf
fi

# Docker lives in Alpine's community repository, next to main.
grep -q '^[^#].*/community$' /etc/apk/repositories ||
    sed -n 's|^\([^#].*\)/main$|\1/community|p' /etc/apk/repositories >> /etc/apk/repositories
# On a first boot HTTPS can fail until the clock has synced, so retry.
tries=0
until apk add --no-cache docker docker-cli-compose; do
    tries=$((tries + 1))
    [ "$tries" -lt 24 ] || exit 1
    sleep 5
done

mkdir -p /etc/docker /opt/opengym
# Capped container logs: the disk is small.
printf '{ "log-driver": "local", "log-opts": { "max-size": "5m", "max-file": "3" } }\n' > /etc/docker/daemon.json
# The host share the data volume mounts (compose.override.yaml).
echo virtiofs >> /etc/modules
modprobe virtiofs

rc-update add docker default    # starts from the next boot; OpenRC cannot start it during this one

# Bring openGym up on every boot. After a power cut Docker can remember a container as stopped.
cat > /etc/local.d/opengym.start <<'EOF'
#!/bin/sh
cd /opt/opengym && [ -f compose.yaml ] || exit 0
tries=0
until docker info >/dev/null 2>&1; do
    tries=$((tries + 1))
    [ "$tries" -lt 60 ] || exit 1
    sleep 2
done
docker compose up -d >/var/log/opengym-up.log 2>&1
EOF
chmod +x /etc/local.d/opengym.start
rc-update add local default
touch /etc/opengym-provisioned
