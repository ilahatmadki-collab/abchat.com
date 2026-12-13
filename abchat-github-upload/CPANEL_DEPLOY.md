# Deploying abchat-python on cPanel (Fixes 403 Forbidden)

The **403 Forbidden** error happens when files are uploaded directly to `public_html/` without registering the Python app in cPanel's **Setup Python App** tool.

---

## Step 1: Check for "Setup Python App" in cPanel
Log in to **cPanel** → look under **Software** for **Setup Python App**.
> If **Setup Python App** is missing from your cPanel, your hosting plan only supports PHP (not Python).

---

## Step 2: Upload & Extract Outside `public_html/`
1. In cPanel **File Manager**, go to your home folder (`/home/YOUR_CPANEL_USER/`), **NOT** `public_html/`.
2. Create a folder named `abchat` (so the path is `/home/YOUR_CPANEL_USER/abchat`).
3. Upload **`abchat-python-cpanel.zip`** into `/home/YOUR_CPANEL_USER/abchat` and click **Extract**.
   - Make sure `passenger_wsgi.py`, `requirements.txt`, and `app/` are directly inside `/home/YOUR_CPANEL_USER/abchat/`.

---

## Step 3: Create the Python App in cPanel
Open **cPanel → Setup Python App → Create Application**:
- **Python version:** `3.10`, `3.11`, or `3.12`
- **Application root:** `abchat`
- **Application URL:** `skilloxysolutions.com` (leave URI blank for the main domain)
- **Application startup file:** `passenger_wsgi.py`
- **Application Entry point:** `application`
- Click **Create**.

---

## Step 4: Install Dependencies & Set `.env`
1. In the **Setup Python App** page, under **Configuration files**, type `requirements.txt` and click **Add**, then click **Run Pip Install**.
2. Add **Environment variables** (or create `/home/YOUR_CPANEL_USER/abchat/.env`):
   - `ABCHAT_SECRET_KEY` = any long random string
   - `ABCHAT_HTTPS` = `true`
3. Click **Restart** at the top of the Python App page.

---

## Step 5: Remove Conflicting Files in `public_html/`
If you previously uploaded files into `public_html/`, delete those leftover files from `public_html/` (keep only `.well-known` for SSL) so cPanel's Passenger `.htaccess` routes `https://skilloxysolutions.com/` cleanly to your Python app instead of returning `403 Forbidden`.

> **Note on cPanel Shared Hosting:** Text chat, `@username` search, translation, voice/video messaging, attachments, and AI reply drafts all work through HTTP + automatic polling fallback. Real-time WebSocket (`/ws`) calls require a VPS if cPanel Passenger disables WebSocket upgrades.
