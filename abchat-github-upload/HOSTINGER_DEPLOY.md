# Deploying abchat-python to Hostinger

> **Important:** `abchat-python` is a **FastAPI + WebSocket + WebRTC** Python server.
> - Use **Hostinger VPS** (Ubuntu / Debian KVM VPS).
> - Standard Hostinger **Shared Hosting** (hPanel PHP hosting) cannot keep a persistent ASGI/WebSocket server running.

---

## 1. Upload the Project to Hostinger VPS

You can upload the ready-made **`abchat-python-hostinger.zip`** file:

```bash
scp abchat-python-hostinger.zip root@YOUR_VPS_IP:/var/www/
ssh root@YOUR_VPS_IP
cd /var/www
apt update && apt install -y python3 python3-venv python3-pip unzip nginx certbot python3-certbot-nginx
unzip abchat-python-hostinger.zip -d abchat
cd /var/www/abchat
```

---

## 2. Create Virtual Environment & Configure `.env`

```bash
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

cp .env.example .env
# Generate a strong secret key and save it in .env:
python3 -c "import secrets; print('ABCHAT_SECRET_KEY=' + secrets.token_urlsafe(48))" >> .env
```

---

## 3. Run as a Background Service (`systemd`)

Create `/etc/systemd/system/abchat.service`:

```ini
[Unit]
Description=abchat FastAPI Server
After=network.target

[Service]
User=www-data
Group=www-data
WorkingDirectory=/var/www/abchat
EnvironmentFile=/var/www/abchat/.env
ExecStart=/var/www/abchat/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8085 --proxy-headers --forwarded-allow-ips=*
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

Set folder ownership and start the service:

```bash
chown -R www-data:www-data /var/www/abchat
systemctl daemon-reload
systemctl enable --now abchat
systemctl status abchat
```

---

## 4. Configure Nginx + WebSockets + HTTPS (Required for Camera/Mic/Calls/PWA)

Create `/etc/nginx/sites-available/abchat`:

```nginx
server {
    listen 80;
    server_name yourdomain.com www.yourdomain.com;

    client_max_body_size 15M;

    location /ws {
        proxy_pass http://127.0.0.1:8085;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }

    location / {
        proxy_pass http://127.0.0.1:8085;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

Enable Nginx and get free SSL:

```bash
ln -s /etc/nginx/sites-available/abchat /etc/nginx/sites-enabled/
nginx -t && systemctl reload nginx
certbot --nginx -d yourdomain.com -d www.yourdomain.com
```

Once SSL is active, open `https://yourdomain.com` — voice recording, video recording, WebRTC calls, real-time WebSockets, and mobile PWA install will all work over HTTPS.
