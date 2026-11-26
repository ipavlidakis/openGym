#!/bin/sh
# Checks opengym-vm's launch agents against real launchd and a fake Tart, under a throwaway name
# and HOME. It never touches a real VM or your agents. About two minutes.
set -eu

src=$(cd "$(dirname "$0")" && pwd)
tmp=$(cd "$(mktemp -d)" && pwd -P)
export HOME="$tmp/home" TART="$tmp/tart" OPENGYM_VM="selftest-$$" OPENGYM_ROOT="$tmp/root" OPENGYM_PORT=18099
export EVENTS="$tmp/events"
domain=gui/$(id -u)
agent=com.local.$OPENGYM_VM-vm
tunnel=com.local.$OPENGYM_VM-tunnel
vm="$OPENGYM_ROOT/vm/opengym-vm"
mkdir -p "$HOME" "$OPENGYM_ROOT/data" "$OPENGYM_ROOT/vm"
: > "$EVENTS"

# `run` keeps "<path>/tart run <name>" as its process title. USR2 is a clean guest shutdown (slow,
# like the real one), HUP an unexpected exit with code 0.
cat > "$TART" <<FAKE
#!/bin/bash
case \$1 in
    list) echo "$OPENGYM_VM" ;;
    ip) echo 192.0.2.1 ;;
    run) exec -a "\$0 run \$2" /bin/bash -c '
        trap "echo asked >>\$0; sleep 3; echo off >>\$0; exit 0" USR2
        trap "exit 0" HUP
        trap "echo direct-term >>\$0; exit 143" TERM
        echo boot >>\$0
        while :; do sleep 1; done' "$EVENTS" ;;
esac
FAKE
chmod +x "$TART"

cleanup() {
    for a in "$tunnel" "$agent"; do launchctl bootout "$domain/$a" 2>/dev/null || true; done
    sleep 5
    rm -rf "$tmp"
}
trap cleanup EXIT

fail() { echo "FAIL: $*"; cat "$EVENTS" "$OPENGYM_ROOT/vm/run.log" 2>/dev/null; exit 1; }
ok() { echo "ok: $*"; }
count() { grep -c "^$1\$" "$EVENTS" || true; }
# within <seconds> <command...>
within() {
    left=$1; shift
    until "$@"; do left=$((left - 1)); [ "$left" -gt 0 ] || return 1; sleep 1; done
}
booted() { [ "$(count boot)" -ge "$1" ]; }
up() { pgrep -f "^[^ ]*/tart run $OPENGYM_VM( |\$)"; }
loaded() { launchctl print "$domain/$1" >/dev/null 2>&1; }
runs() { launchctl print "$domain/$tunnel" | awk '$1 == "runs" { print $3 }'; }
retried() { [ "$(runs)" -ge 2 ]; }

"$src/opengym-vm" install
within 10 booted 1 || fail "install did not start the VM"
ok "install starts the VM"

kill -HUP "$(up)"
within 30 booted 2 || fail "exit 0 was not restarted"
grep -q 'without being asked (code 0)' "$OPENGYM_ROOT/vm/run.log" || fail "exit 0 was not logged"
ok "unexpected exit with code 0 restarts"

kill -KILL "$(up)"
within 30 booted 3 || fail "a killed VM was not restarted"
ok "killed VM restarts"

within 40 retried || fail "the forward was not retried"
ok "failed forward is retried"

# What logout sends. Outside a logout launchd then restarts the job.
launchctl kill TERM "$domain/$agent"
within 30 booted 4 || fail "no restart after TERM"
[ "$(count asked)/$(count off)" = 1/1 ] || fail "TERM was not a clean shutdown"
ok "TERM shuts the guest down cleanly"

"$vm" stop
[ "$(count asked)/$(count off)" = 2/2 ] || fail "stop returned before a clean shutdown"
! up >/dev/null || fail "VM still running after stop"
! loaded "$agent" && ! loaded "$tunnel" || fail "agents still loaded after stop"
sleep 20
booted 5 && fail "stop did not stay stopped"
"$vm" stop || fail "a second stop failed"
ok "stop is clean, stays down and can be repeated"

"$vm" start
within 10 booted 5 || fail "start did not start the VM"
"$vm" start
sleep 3
booted 6 && fail "a second start restarted the VM"
loaded "$tunnel" || fail "start did not load the forward"
ok "start works after stop and can be repeated"

# A stop that was interrupted right after asking launchd.
launchctl bootout "$domain/$agent"
"$vm" start
within 10 booted 6 || fail "start during a shutdown left the VM down"
[ "$(count off)" = 3 ] || fail "that shutdown was not clean"
ok "start during a shutdown waits, then starts"

"$src/opengym-vm" install
within 10 booted 7 || fail "reinstall did not start the VM"
[ "$(count off)" = 4 ] || fail "reinstall did not shut down cleanly"
ok "reinstall over a running VM works"

[ "$(count direct-term)" = 0 ] || fail "launchd signalled Tart directly"
echo PASS
