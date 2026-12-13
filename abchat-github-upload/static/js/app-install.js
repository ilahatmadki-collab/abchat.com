(() => {
  let deferredPrompt = null;

  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }

  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredPrompt = e;
    const installBtn = document.getElementById("pwa-install-btn");
    if (installBtn) installBtn.textContent = "Install App Now";
  });

  function ensureModal() {
    if (document.getElementById("app-download-modal")) return;
    const overlay = document.createElement("div");
    overlay.id = "app-download-modal";
    overlay.className = "modal-backdrop hidden";
    overlay.innerHTML = `
      <div class="app-modal" role="dialog" aria-modal="true" aria-labelledby="app-modal-title">
        <div class="app-modal-header">
          <div style="display:flex;align-items:center;gap:12px;">
            <img src="/static/images/app-icon.svg" alt="abchat" style="width:42px;height:42px;border-radius:10px;border:2px solid rgba(255,255,255,0.4);" />
            <div>
              <h2 id="app-modal-title" style="margin:0;font-size:18px;font-weight:600;color:#fff;">Get abchat Mobile App</h2>
              <p style="margin:2px 0 0;font-size:12px;color:rgba(255,255,255,0.85);">Android, iPhone &amp; Desktop app</p>
            </div>
          </div>
          <button type="button" id="close-app-modal-btn" class="icon-btn" aria-label="Close">✕</button>
        </div>

        <div class="app-modal-body">
          <div class="app-platform-grid">
            <div class="app-platform-card">
              <div class="app-platform-title">🤖 Android App</div>
              <p class="app-platform-desc">Install abchat on Android (Chrome / Edge) as a full-screen mobile app.</p>
              <button type="button" id="pwa-install-btn" class="btn-primary" style="height:36px;font-size:13px;">
                Install Mobile App
              </button>
              <div id="android-guide" class="app-guide-text">
                In Chrome on Android: tap <strong>⋮ Menu → Install app</strong> (or <strong>Add to Home screen</strong>).
              </div>
            </div>

            <div class="app-platform-card">
              <div class="app-platform-title">🍎 iPhone / iPad (iOS)</div>
              <p class="app-platform-desc">Install on iOS Safari with native home-screen icon &amp; full-screen chat.</p>
              <div class="app-guide-text" style="margin-top:8px;">
                1. Open the link below in <strong>Safari</strong>.<br/>
                2. Tap <strong>Share (□↑)</strong> at the bottom.<br/>
                3. Tap <strong>Add to Home Screen → Add</strong>.
              </div>
            </div>

            <div class="app-platform-card">
              <div class="app-platform-title">💻 Desktop App</div>
              <p class="app-platform-desc">Download a quick-launch desktop shortcut or install as a standalone window.</p>
              <button type="button" id="download-shortcut-btn" class="btn-outline" style="height:36px;font-size:13px;">
                Download App Launcher
              </button>
            </div>
          </div>

          <div class="app-link-box">
            <div style="font-size:12px;font-weight:600;color:var(--wa-brand-deep);margin-bottom:6px;">
              Open on your phone (same Wi-Fi):
            </div>
            <div style="display:flex;gap:8px;align-items:center;">
              <input id="mobile-app-url-input" class="text-input" readonly style="height:36px;font-size:13px;" value="${window.location.origin}" />
              <button type="button" id="copy-mobile-url-btn" class="btn-primary" style="width:auto;height:36px;padding:0 14px;font-size:12px;white-space:nowrap;flex-shrink:0;">
                Copy Link
              </button>
            </div>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(overlay);

    const close = () => {
      overlay.classList.add("hidden");
      try { localStorage.setItem("abchat-app-popup-dismissed", "1"); } catch {}
    };

    overlay.addEventListener("click", (e) => {
      if (e.target === overlay) close();
    });
    document.getElementById("close-app-modal-btn").addEventListener("click", close);

    document.getElementById("pwa-install-btn").addEventListener("click", async () => {
      if (deferredPrompt) {
        deferredPrompt.prompt();
        const choice = await deferredPrompt.userChoice;
        if (choice.outcome === "accepted") close();
        deferredPrompt = null;
      } else {
        const guide = document.getElementById("android-guide");
        guide.style.color = "var(--wa-brand-deep)";
        guide.style.fontWeight = "600";
      }
    });

    document.getElementById("download-shortcut-btn").addEventListener("click", () => {
      const targetUrl = document.getElementById("mobile-app-url-input").value || window.location.origin;
      const launcherHtml = `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=${targetUrl}"><title>abchat</title></head><body>Opening <a href="${targetUrl}">abchat</a>...</body></html>`;
      const blob = new Blob([launcherHtml], { type: "text/html;charset=utf-8" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "abchat-app.html";
      a.click();
      URL.revokeObjectURL(a.href);
    });

    document.getElementById("copy-mobile-url-btn").addEventListener("click", async () => {
      const input = document.getElementById("mobile-app-url-input");
      try {
        await navigator.clipboard.writeText(input.value);
        const btn = document.getElementById("copy-mobile-url-btn");
        btn.textContent = "Copied!";
        setTimeout(() => { btn.textContent = "Copy Link"; }, 1800);
      } catch {
        input.select();
      }
    });

    fetch("/api/app-info")
      .then((r) => r.json())
      .then((info) => {
        if (info?.mobileUrl) {
          document.getElementById("mobile-app-url-input").value = info.mobileUrl;
        }
      })
      .catch(() => {});
  }

  window.openAppDownloadPopup = () => {
    ensureModal();
    document.getElementById("app-download-modal").classList.remove("hidden");
  };

  window.addEventListener("DOMContentLoaded", () => {
    ensureModal();
    const isStandalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
    let dismissed = false;
    try { dismissed = localStorage.getItem("abchat-app-popup-dismissed") === "1"; } catch {}
    if (!isStandalone && !dismissed) {
      setTimeout(() => {
        window.openAppDownloadPopup();
      }, 600);
    }
  });
})();
