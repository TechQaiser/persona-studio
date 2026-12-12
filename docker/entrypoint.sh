#!/bin/sh
# Start the virtual screen, then the studio. With arguments, run the CLI instead:
#     docker compose run --rm studio list
set -e

if [ "$#" -gt 0 ]; then
  exec persona --data-dir /data "$@"
fi

# Nothing is running yet in a fresh container, so locks left by the last one are
# stale. (Process ids repeat between containers, so they can look alive.)
find /data/user-data -maxdepth 2 \
  \( -name '.persona-session.lock' -o -name 'Singleton*' \) -delete 2>/dev/null || true
rm -f /tmp/.X99-lock

Xvfb :99 -screen 0 "${SCREEN:-1920x1080x24}" -nolisten tcp &
for _ in 1 2 3 4 5 6 7 8 9 10; do
  [ -S /tmp/.X11-unix/X99 ] && break
  sleep 0.3
done
fluxbox >/dev/null 2>&1 &

# The screen shows logged-in browsers, and a web page can reach localhost, so it
# always has a password. VNC uses the first 8 characters.
if [ -z "$VNC_PASSWORD" ]; then
  VNC_PASSWORD=$(python -c "import secrets; print(secrets.token_hex(4))")
fi
x11vnc -storepasswd "$VNC_PASSWORD" "$HOME/.vncpass" >/dev/null 2>&1
x11vnc -display :99 -forever -shared -localhost -rfbport 5900 -rfbauth "$HOME/.vncpass" -quiet >/dev/null 2>&1 &
websockify --web /usr/share/novnc 6080 localhost:5900 >/dev/null 2>&1 &

echo "Browser screen: http://localhost:6080/vnc.html  (password: $VNC_PASSWORD)"
exec persona --data-dir /data studio --host 0.0.0.0
