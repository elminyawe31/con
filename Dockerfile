FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    ROOT_PASSWORD=ELMINYAWE \
    TZ=UTC \
    LANG=en_US.UTF-8 \
    LC_ALL=en_US.UTF-8

RUN set -eux; \
    echo 'Acquire::ForceIPv4 "true";' > /etc/apt/apt.conf.d/99force-ipv4; \
    echo 'Acquire::Retries "5";' > /etc/apt/apt.conf.d/80retries; \
    apt_ok=0; \
    for i in 1 2 3 4; do \
        rm -rf /var/lib/apt/lists/*; \
        if [ "$i" -eq 3 ] && [ -f /etc/apt/sources.list.d/ubuntu.sources ]; then \
            sed -i 's|http://archive.ubuntu.com/ubuntu|http://azure.archive.ubuntu.com/ubuntu|g' /etc/apt/sources.list.d/ubuntu.sources; \
        fi; \
        if [ "$i" -eq 4 ] && [ -f /etc/apt/sources.list.d/ubuntu.sources ]; then \
            sed -i 's|http://azure.archive.ubuntu.com/ubuntu|http://mirrors.edge.kernel.org/ubuntu|g' /etc/apt/sources.list.d/ubuntu.sources; \
        fi; \
        if apt-get -o APT::Update::Error-Mode=any update -y; then \
            apt_ok=1; \
            break; \
        fi; \
        echo "apt-get update failed (attempt $i), retrying..."; \
        sleep 5; \
    done; \
    [ "$apt_ok" -eq 1 ]; \
    apt-get install -y --no-install-recommends \
      openssh-server sudo curl wget git vim nano htop tmux \
      zip unzip tar rsync net-tools iproute2 iputils-ping dnsutils \
      build-essential python3 python3-pip ca-certificates gnupg lsb-release \
      locales tzdata cron bash-completion jq less file passwd openssh-client sqlite3 && \
    locale-gen en_US.UTF-8 && \
    rm -rf /var/lib/apt/lists/*

# Prebuilt Python 3.11, 3.12, 3.13 via uv (~15s instead of 20m pyenv source compilation)
RUN curl -4fsSL --retry 3 https://astral.sh/uv/install.sh | sh
ENV PATH="/root/.local/bin:$PATH"
RUN uv python install 3.11 3.12 3.13 && \
    ln -sf "$(uv python find 3.13)" /usr/local/bin/python3.13 && \
    ln -sf "$(uv python find 3.12)" /usr/local/bin/python3.12 && \
    ln -sf "$(uv python find 3.11)" /usr/local/bin/python3.11

RUN pip3 install --break-system-packages --no-cache-dir bcrypt

RUN set -eux; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
        amd64) t=x86_64; cf=amd64 ;; \
        arm64) t=aarch64; cf=arm64 ;; \
        *) t="$arch"; cf="$arch" ;; \
    esac; \
    curl -4fsSL --retry 3 "https://github.com/tsl0922/ttyd/releases/latest/download/ttyd.${t}" \
      -o /usr/local/bin/ttyd && chmod +x /usr/local/bin/ttyd; \
    curl -4fsSL --retry 3 "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-${cf}" \
      -o /usr/local/bin/cloudflared && chmod +x /usr/local/bin/cloudflared

RUN set -eux; \
    curl -4fsSL --retry 3 https://packagecloud.io/install/repositories/pufferpanel/pufferpanel/script.deb.sh | os=ubuntu dist=noble bash && \
    apt-get -o APT::Update::Error-Mode=any update -y && \
    apt-get install -y pufferpanel && \
    rm -rf /var/lib/apt/lists/*

RUN mkdir -p /var/lib/pufferpanel/email /var/lib/pufferpanel/servers /etc/pufferpanel && \
    echo '{}' > /var/lib/pufferpanel/email/emails.json

COPY <<'EOF' /etc/pufferpanel/config.json
{
  "panel": {
    "web": {
      "listen": "0.0.0.0:8080",
      "files": "/var/www/pufferpanel"
    },
    "database": {
      "dialect": "sqlite3",
      "url": "file:/var/lib/pufferpanel/pufferpanel.db?cache=shared&mode=rwc"
    }
  },
  "daemon": {
    "sftp": {
      "port": 5657
    }
  }
}
EOF

RUN cp /etc/pufferpanel/config.json /var/lib/pufferpanel/config.json && \
    mkdir -p /run/sshd && \
    sed -i 's/^#\?PermitRootLogin.*/PermitRootLogin yes/' /etc/ssh/sshd_config && \
    sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication yes/' /etc/ssh/sshd_config

COPY <<'EOF' /entrypoint.sh
#!/usr/bin/env bash
set -e

echo "root:${ROOT_PASSWORD}" | chpasswd
/usr/sbin/sshd

export PATH="/root/.local/bin:/usr/local/bin:$PATH"

/usr/local/bin/ttyd --port 8081 --writable --credential "root:${ROOT_PASSWORD}" /bin/bash -l &

touch /tmp/cf.log
(while true; do
  /usr/local/bin/cloudflared tunnel --url http://localhost:8081 >> /tmp/cf.log 2>&1
  sleep 5
done) &

(
  cd /var/lib/pufferpanel
  unset PORT
  while true; do
    pufferpanel run > /var/log/pufferpanel.log 2>&1 &
    PUFFER_PID=$!

    sleep 5
    if ! kill -0 $PUFFER_PID 2>/dev/null; then
        echo "PufferPanel crashed! Error logs:"
        cat /var/log/pufferpanel.log
        echo "Restarting PufferPanel in 5 seconds..."
        sleep 5
    else
        wait $PUFFER_PID
        echo "PufferPanel stopped. Restarting in 5 seconds..."
        sleep 5
    fi
  done
) &

(
  echo "Waiting for PufferPanel database to initialize..."
  while ! sqlite3 /var/lib/pufferpanel/pufferpanel.db ".tables" 2>/dev/null | grep -q "users"; do
    sleep 2
  done

  echo "Creating Admin User (ELMINYAWE) and granting permissions..."
  python3 << 'PYEOF'
import sqlite3, bcrypt

db_path = '/var/lib/pufferpanel/pufferpanel.db'
conn = sqlite3.connect(db_path)
c = conn.cursor()

try:
    c.execute("SELECT id FROM users WHERE email='ELMINYAWE@localhost.com'")
    user_row = c.fetchone()
    if not user_row:
        hashed = bcrypt.hashpw(b'ELMINYAWE', bcrypt.gensalt(10)).decode()
        c.execute("INSERT INTO users (username, email, password) VALUES (?, ?, ?)", ('ELMINYAWE', 'ELMINYAWE@localhost.com', hashed))
        conn.commit()
        c.execute("SELECT id FROM users WHERE email='ELMINYAWE@localhost.com'")
        user_row = c.fetchone()
        print("Admin User created.")
    else:
        print("Admin User already exists.")

    user_id = user_row[0]

    c.execute("SELECT 1 FROM permissions WHERE user_id=?", (user_id,))
    if not c.fetchone():
        c.execute("""
            INSERT INTO permissions (
                user_id, admin, view_server, create_server, view_nodes, edit_nodes,
                deploy_nodes, view_templates, edit_templates, edit_users, view_users,
                edit_server_admin, delete_server, panel_settings, edit_server_data,
                edit_server_users, install_server, update_server, view_server_console,
                send_server_console, stop_server, start_server, view_server_stats,
                view_server_files, sftp_server, put_server_files
            ) VALUES (?, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1)
        """, (user_id,))
        conn.commit()
        print("Admin permissions granted successfully!")
    else:
        c.execute("UPDATE permissions SET admin=1 WHERE user_id=?", (user_id,))
        conn.commit()
        print("Admin permissions updated.")

except Exception as e:
    print(f"Error: {e}")
finally:
    conn.close()
PYEOF
) &

(while true; do
  sleep 5
  URL=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' /tmp/cf.log | tail -n 1)

  echo "=========================================================="
  echo "  WEB TERMINAL IS READY!"
  echo "  Link : ${URL:-Waiting for Cloudflare Tunnel...}"
  echo "  User : root"
  echo "  Pass : ${ROOT_PASSWORD}"
  echo "=========================================================="
  echo "  PufferPanel is running on port 8080"
  echo "  URL  : (Railway Settings -> Networking -> Port 8080)"
  echo "  Email: ELMINYAWE@localhost.com"
  echo "  Pass : ELMINYAWE"
  echo "=========================================================="

  sleep 25
done) &

wait
EOF

RUN chmod +x /entrypoint.sh

EXPOSE 8080 8081 22 5657

CMD ["/entrypoint.sh"]
