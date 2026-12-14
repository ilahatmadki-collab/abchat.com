(() => {
  const EMOJIS = [
    "😀","😂","😊","😍","🥰","😘","😎","🤗","🤔","😴","😭","😢",
    "😅","🙃","😉","🙌","👏","👍","👎","🙏","💪","🫶","❤️","💚",
    "💙","✨","🔥","🎉","🎂","🌟","☀️","🌈","☕","🍕","🍩","🚀"
  ];

  const state = {
    data: null,
    selectedId: null,
    filter: "all",
    query: "",
    memberQuery: "",
    showArchived: false,
    newConvoMode: null, // "chat" | "group" | null
    selectedGroupMembers: new Set(),
    infoOpen: false,
    replyTo: null,
    searchOpen: false,
    msgSearchQuery: "",
    starredOnly: false,
    sending: false,
    recording: false,
    recordSeconds: 0,
    recordTimer: null,
    mediaRecorder: null,
    mediaStream: null,
    audioChunks: [],
    cancelRecording: false,
    speechRec: null,
    speechTranscript: "",
    pendingAvatarPath: null,
  };

  const els = {
    appShell: document.getElementById("app-shell"),
    viewChats: document.getElementById("view-chats"),
    viewNewConvo: document.getElementById("view-new-convo"),
    viewProfile: document.getElementById("view-profile"),
    chatList: document.getElementById("chat-list"),
    memberList: document.getElementById("member-list"),
    currentUserAvatar: document.getElementById("current-user-avatar"),
    archivedBackBar: document.getElementById("archived-back-bar"),
    chatSearchInput: document.getElementById("chat-search-input"),
    newConvoTitle: document.getElementById("new-convo-title"),
    groupNameInput: document.getElementById("group-name-input"),
    memberSearchInput: document.getElementById("member-search-input"),
    groupCreateBar: document.getElementById("group-create-bar"),
    groupSelectedCount: document.getElementById("group-selected-count"),
    emptyChatState: document.getElementById("empty-chat-state"),
    chatWindow: document.getElementById("chat-window"),
    activeChatAvatar: document.getElementById("active-chat-avatar"),
    activeChatName: document.getElementById("active-chat-name"),
    activeChatSub: document.getElementById("active-chat-sub"),
    messagesScroll: document.getElementById("messages-scroll"),
    messagesContainer: document.getElementById("messages-container"),
    msgSearchBar: document.getElementById("msg-search-bar"),
    msgSearchInput: document.getElementById("msg-search-input"),
    msgSearchCount: document.getElementById("msg-search-count"),
    starredFilterBar: document.getElementById("starred-filter-bar"),
    sourceLangSelect: document.getElementById("source-language-select"),
    langSelect: document.getElementById("target-language-select"),
    sendingStatus: document.getElementById("sending-status"),
    replyBanner: document.getElementById("reply-banner"),
    replyBannerSender: document.getElementById("reply-banner-sender"),
    replyBannerText: document.getElementById("reply-banner-text"),
    messageInput: document.getElementById("message-input"),
    sendTextBtn: document.getElementById("send-text-btn"),
    startRecordBtn: document.getElementById("start-record-btn"),
    normalComposerRow: document.getElementById("normal-composer-row"),
    recordingRow: document.getElementById("recording-row"),
    recordTimer: document.getElementById("record-timer"),
    emojiPopover: document.getElementById("emoji-popover"),
    fileUploadInput: document.getElementById("file-upload-input"),
    infoPane: document.getElementById("info-pane"),
    contextMenu: document.getElementById("context-menu"),
    mobileBackBtn: document.getElementById("mobile-back-btn"),
  };

  function showToast(msg, type = "info") {
    const stack = document.getElementById("toast-stack");
    const div = document.createElement("div");
    div.className = `toast-item ${type}`;
    div.textContent = msg;
    stack.appendChild(div);
    setTimeout(() => div.remove(), 3500);
  }

  async function api(url, options = {}) {
    const res = await fetch(url, options);
    if (res.status === 401) {
      window.location.href = "/auth";
      throw new Error("Sign in required");
    }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || "Request failed");
    return data;
  }

  function renderAvatar(el, name, src, isGroup = false) {
    el.innerHTML = "";
    if (src) {
      const img = document.createElement("img");
      img.src = src;
      img.alt = "";
      img.onerror = () => {
        el.textContent = isGroup ? "👥" : (name || "?").slice(0, 1).toUpperCase();
      };
      el.appendChild(img);
    } else {
      el.textContent = isGroup ? "👥" : (name || "?").slice(0, 1).toUpperCase();
    }
  }

  function convName(conv) {
    if (conv.isGroup) return conv.name || "Group chat";
    const other = conv.members.find((m) => m.profile.id !== state.data.currentUser.id);
    return other ? other.profile.displayName : "Your notes";
  }

  function convAvatar(conv) {
    if (conv.isGroup) return conv.avatarUrl;
    const other = conv.members.find((m) => m.profile.id !== state.data.currentUser.id);
    return other ? other.profile.avatarUrl : null;
  }

  function isUnread(conv) {
    const last = conv.messages[conv.messages.length - 1];
    if (!last || last.senderId === state.data.currentUser.id || last.kind === "system") return false;
    return new Date(last.createdAt).getTime() > new Date(conv.lastReadAt).getTime();
  }

  function formatMsgTime(iso) {
    return new Intl.DateTimeFormat("en", { hour: "2-digit", minute: "2-digit", hour12: false }).format(new Date(iso));
  }

  function formatDay(iso) {
    const d = new Date(iso);
    const now = new Date();
    if (d.toDateString() === now.toDateString()) return "Today";
    const y = new Date(now);
    y.setDate(now.getDate() - 1);
    if (d.toDateString() === y.toDateString()) return "Yesterday";
    return new Intl.DateTimeFormat("en", { day: "numeric", month: "long", year: "numeric" }).format(d);
  }

  function formatDuration(sec) {
    const m = Math.floor((sec || 0) / 60);
    const s = String((sec || 0) % 60).padStart(2, "0");
    return `${m}:${s}`;
  }

  function messagePreview(msg) {
    if (!msg) return "No messages yet";
    if (msg.deletedAt) return "This message was deleted";
    if (msg.kind === "voice") return msg.content || "Voice message";
    if (msg.kind === "file") return msg.fileName || "Attachment";
    if (msg.kind === "system") return msg.content;
    return `${msg.senderId === state.data.currentUser.id ? "You: " : ""}${msg.content}`;
  }

  function openContextMenu(x, y, items) {
    els.contextMenu.innerHTML = "";
    items.forEach((item) => {
      if (item.divider) {
        const hr = document.createElement("hr");
        hr.style.margin = "4px 0";
        hr.style.border = "0";
        hr.style.borderTop = "1px solid var(--border)";
        els.contextMenu.appendChild(hr);
        return;
      }
      const btn = document.createElement("button");
      btn.type = "button";
      if (item.danger) btn.className = "danger";
      btn.textContent = item.label;
      btn.addEventListener("click", () => {
        els.contextMenu.classList.add("hidden");
        item.action();
      });
      els.contextMenu.appendChild(btn);
    });
    els.contextMenu.classList.remove("hidden");
    const rect = els.contextMenu.getBoundingClientRect();
    els.contextMenu.style.left = `${Math.min(x, window.innerWidth - rect.width - 12)}px`;
    els.contextMenu.style.top = `${Math.min(y, window.innerHeight - rect.height - 12)}px`;
  }

  document.addEventListener("click", (e) => {
    if (!els.contextMenu.contains(e.target)) els.contextMenu.classList.add("hidden");
    if (!els.emojiPopover.contains(e.target) && e.target.id !== "emoji-toggle-btn") {
      els.emojiPopover.classList.add("hidden");
    }
  });

  function renderSidebar() {
    renderAvatar(els.currentUserAvatar, state.data.currentUser.displayName, state.data.currentUser.avatarUrl);
    els.archivedBackBar.classList.toggle("hidden", !state.showArchived);
    document.getElementById("filter-pills").classList.toggle("hidden", state.showArchived);

    const q = state.query.trim().toLowerCase();
    const list = state.data.conversations
      .filter((c) => c.archived === state.showArchived)
      .filter((c) => {
        if (state.filter === "unread") return isUnread(c);
        if (state.filter === "favorites") return c.favorite;
        if (state.filter === "groups") return c.isGroup;
        return true;
      })
      .filter((c) => {
        if (!q) return true;
        const last = c.messages[c.messages.length - 1];
        return convName(c).toLowerCase().includes(q) || (last && last.content.toLowerCase().includes(q));
      })
      .sort((a, b) => {
        if (a.pinned !== b.pinned) return a.pinned ? -1 : 1;
        return new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime();
      });

    els.chatList.innerHTML = "";
    const normalizedQ = q.replace(/^@/, "");
    const matchingPeople = normalizedQ ? (state.searchedPeople || []) : [];

    if (list.length === 0 && matchingPeople.length === 0) {
      const empty = document.createElement("div");
      empty.style.cssText = "padding: 48px 24px; text-align: center; color: var(--wa-secondary); font-size: 14px;";
      empty.textContent = state.showArchived ? "No archived chats here." : "No chats or usernames match this view.";
      els.chatList.appendChild(empty);
      return;
    }

    list.forEach((conv) => {
      const row = document.createElement("div");
      row.className = `chat-item ${state.selectedId === conv.id ? "selected" : ""}`;

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chat-item-btn";
      btn.addEventListener("click", () => selectConversation(conv.id));

      const av = document.createElement("span");
      av.className = "avatar avatar-lg";
      renderAvatar(av, convName(conv), convAvatar(conv), conv.isGroup);

      const body = document.createElement("span");
      body.className = "chat-item-body";

      const last = conv.messages[conv.messages.length - 1];
      const unread = isUnread(conv);

      const top = document.createElement("span");
      top.className = "chat-item-top";
      const nameSpan = document.createElement("span");
      nameSpan.className = "chat-item-name";
      nameSpan.textContent = convName(conv);
      const timeSpan = document.createElement("span");
      timeSpan.className = `chat-item-time ${unread ? "unread" : ""}`;
      timeSpan.textContent = last ? formatMsgTime(last.createdAt) : "";
      top.append(nameSpan, timeSpan);

      const bottom = document.createElement("span");
      bottom.className = "chat-item-bottom";
      const preview = document.createElement("span");
      preview.className = "chat-item-preview";
      preview.textContent = messagePreview(last);
      const badges = document.createElement("span");
      badges.style.cssText = "display:flex;align-items:center;gap:6px;font-size:12px;";
      if (conv.muted) badges.append("🔇");
      if (conv.pinned) badges.append("📌");
      if (unread) {
        const dot = document.createElement("span");
        dot.className = "unread-dot";
        badges.appendChild(dot);
      }
      bottom.append(preview, badges);

      body.append(top, bottom);
      btn.append(av, body);

      const menuBtn = document.createElement("button");
      menuBtn.type = "button";
      menuBtn.className = "chat-item-menu-btn";
      menuBtn.setAttribute("aria-label", "Chat options");
      menuBtn.innerHTML = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="m6 9 6 6 6-6"/></svg>';
      menuBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        const rect = menuBtn.getBoundingClientRect();
        openContextMenu(rect.left, rect.bottom + 4, [
          { label: conv.pinned ? "Unpin chat" : "Pin chat", action: () => setPreference(conv.id, "pinned", !conv.pinned) },
          { label: conv.favorite ? "Remove from favorites" : "Add to favorites", action: () => setPreference(conv.id, "favorite", !conv.favorite) },
          { label: conv.muted ? "Unmute notifications" : "Mute notifications", action: () => setPreference(conv.id, "muted", !conv.muted) },
          { label: conv.archived ? "Unarchive chat" : "Archive chat", action: () => setPreference(conv.id, "archived", !conv.archived) },
          { divider: true },
          { label: conv.isGroup ? "Delete group chat" : "Delete contact", danger: true, action: () => deleteConversation(conv) },
        ]);
      });

      row.append(btn, menuBtn);
      els.chatList.appendChild(row);
    });

    if (matchingPeople.length > 0 && !state.showArchived) {
      const hdr = document.createElement("div");
      hdr.style.cssText = "padding: 10px 16px 6px; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: var(--wa-brand-deep);";
      hdr.textContent = "People by @username";
      els.chatList.appendChild(hdr);
      matchingPeople.slice(0, 8).forEach((m) => {
        const pBtn = document.createElement("button");
        pBtn.type = "button";
        pBtn.className = "chat-item-btn";
        pBtn.style.cssText = "width: 100%; border-bottom: 1px solid var(--wa-header);";
        const av = document.createElement("span");
        av.className = "avatar avatar-md";
        renderAvatar(av, m.displayName, m.avatarUrl);
        const body = document.createElement("span");
        body.className = "chat-item-body";
        const nm = document.createElement("span");
        nm.className = "chat-item-name";
        nm.style.display = "block";
        nm.textContent = m.displayName;
        const un = document.createElement("span");
        un.className = "chat-item-preview";
        un.style.display = "block";
        un.textContent = m.username ? `@${m.username}` : m.about;
        body.append(nm, un);
        pBtn.append(av, body);
        pBtn.addEventListener("click", async () => {
          try {
            const res = await api("/api/conversations/direct", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ targetUserId: m.id }),
            });
            await refreshData();
            selectConversation(res.conversationId);
          } catch (err) {
            showToast(err.message, "error");
          }
        });
        els.chatList.appendChild(pBtn);
      });
    }
  }

  function renderChatWindow() {
    const conv = state.data.conversations.find((c) => c.id === state.selectedId) || null;
    els.emptyChatState.classList.toggle("hidden", !!conv);
    els.chatWindow.classList.toggle("hidden", !conv);
    if (!conv) {
      els.infoPane.classList.add("hidden");
      return;
    }

    const name = convName(conv);
    renderAvatar(els.activeChatAvatar, name, convAvatar(conv), conv.isGroup);
    els.activeChatName.textContent = name;
    els.activeChatSub.textContent = conv.isGroup
      ? conv.members.map((m) => m.profile.displayName).join(", ")
      : "Community member";

    els.msgSearchBar.classList.toggle("hidden", !state.searchOpen);
    els.starredFilterBar.classList.toggle("hidden", !state.starredOnly);

    const mq = state.msgSearchQuery.trim().toLowerCase();
    const visible = conv.messages.filter((m) => {
      if (state.starredOnly && !m.starred) return false;
      if (mq && !m.content.toLowerCase().includes(mq)) return false;
      return true;
    });
    els.msgSearchCount.textContent = mq ? `${visible.length} found` : "";

    els.messagesContainer.innerHTML = "";
    let prevDay = null;
    visible.forEach((msg) => {
      const day = formatDay(msg.createdAt);
      if (day !== prevDay) {
        prevDay = day;
        const div = document.createElement("div");
        div.className = "day-divider";
        const span = document.createElement("span");
        span.textContent = day;
        div.appendChild(span);
        els.messagesContainer.appendChild(div);
      }

      if (msg.kind === "system") {
        const sys = document.createElement("div");
        sys.className = "notice-banner";
        sys.textContent = msg.content;
        els.messagesContainer.appendChild(sys);
        return;
      }

      const outgoing = msg.senderId === state.data.currentUser.id;
      const row = document.createElement("div");
      row.className = `msg-row ${outgoing ? "outgoing" : "incoming"}`;

      const bubble = document.createElement("div");
      bubble.className = "msg-bubble";

      if (conv.isGroup && !outgoing) {
        const senderEl = document.createElement("div");
        senderEl.className = "msg-sender";
        senderEl.textContent = msg.senderName;
        bubble.appendChild(senderEl);
      }

      if (msg.replyPreview) {
        const rep = document.createElement("div");
        rep.className = "msg-reply-box";
        const rs = document.createElement("div");
        rs.style.fontWeight = "600";
        rs.style.color = "var(--wa-brand-deep)";
        rs.textContent = msg.replyPreview.senderName;
        const rc = document.createElement("div");
        rc.style.color = "var(--wa-secondary)";
        rc.textContent = msg.replyPreview.content;
        rep.append(rs, rc);
        bubble.appendChild(rep);
      }

      if (msg.deletedAt) {
        const del = document.createElement("p");
        del.className = "msg-text";
        del.style.fontStyle = "italic";
        del.style.color = "var(--wa-secondary)";
        del.textContent = "This message was deleted";
        bubble.appendChild(del);
      } else if (msg.kind === "file") {
        const fname = (msg.fileName || "").toLowerCase();
        const isVideo = /\.(mp4|webm|mov|m4v|ogg|ogv)$/.test(fname);
        const isImage = /\.(png|jpe?g|gif|webp)$/.test(fname);
        if (isVideo) {
          const vWrap = document.createElement("div");
          vWrap.className = "chat-video-wrap";
          const vid = document.createElement("video");
          vid.className = "chat-video-player";
          vid.controls = true;
          vid.playsInline = true;
          vid.preload = "metadata";
          vid.src = msg.fileUrl;
          const cap = document.createElement("a");
          cap.href = msg.fileUrl;
          cap.target = "_blank";
          cap.rel = "noopener noreferrer";
          cap.style.cssText = "font-size:11px;color:var(--wa-secondary);text-decoration:none;display:flex;justify-content:space-between;gap:8px;";
          cap.innerHTML = `<span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">🎬 ${msg.fileName || "Video"}</span><span>${msg.fileSize || ""}</span>`;
          vWrap.append(vid, cap);
          bubble.appendChild(vWrap);
        } else if (isImage) {
          const imgLink = document.createElement("a");
          imgLink.href = msg.fileUrl;
          imgLink.target = "_blank";
          imgLink.rel = "noopener noreferrer";
          const img = document.createElement("img");
          img.className = "chat-image-preview";
          img.src = msg.fileUrl;
          img.alt = msg.fileName || "Image";
          imgLink.appendChild(img);
          bubble.appendChild(imgLink);
        } else {
          const link = document.createElement("a");
          link.href = msg.fileUrl;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          link.style.cssText = "display:flex;align-items:center;gap:10px;text-decoration:none;color:inherit;";
          link.innerHTML = `<span style="font-size:22px;">📄</span><span><strong style="display:block;font-size:13px;">${msg.fileName || "File"}</strong><span style="font-size:11px;color:var(--wa-secondary);">${msg.fileSize || ""}</span></span>`;
          bubble.appendChild(link);
        }
      } else if (msg.kind === "voice") {
        const WAVE_HEIGHTS = [7, 13, 19, 10, 23, 16, 8, 20, 25, 14, 9, 18, 22, 11, 7, 16, 21, 11, 6, 14, 19, 9];
        const buildVoicePlayer = (url, totalSeconds) => {
          const player = document.createElement("div");
          player.className = "voice-player";

          const playBtn = document.createElement("button");
          playBtn.type = "button";
          playBtn.className = "voice-play-btn";
          playBtn.setAttribute("aria-label", "Play voice note");
          const PLAY_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"/></svg>';
          const PAUSE_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4" height="16"/><rect x="14" y="4" width="4" height="16"/></svg>';
          playBtn.innerHTML = PLAY_SVG;

          const wave = document.createElement("div");
          wave.className = "voice-wave";
          const bars = WAVE_HEIGHTS.map((h) => {
            const bar = document.createElement("span");
            bar.className = "voice-bar";
            bar.style.height = `${h}px`;
            wave.appendChild(bar);
            return bar;
          });

          const dur = document.createElement("span");
          dur.className = "voice-duration";
          dur.textContent = formatDuration(totalSeconds || 0);

          const speedBtn = document.createElement("button");
          speedBtn.type = "button";
          speedBtn.className = "voice-speed-btn";
          speedBtn.textContent = "1x";

          let audio = null;
          let rateIdx = 0;
          const rates = [1, 1.5, 2];

          const updateBars = (ratio) => {
            const lit = Math.round(ratio * bars.length);
            bars.forEach((b, idx) => b.classList.toggle("played", idx < lit));
          };

          const ensureAudio = () => {
            if (audio) return audio;
            audio = new Audio(url);
            audio.playbackRate = rates[rateIdx];
            audio.addEventListener("loadedmetadata", () => {
              if (Number.isFinite(audio.duration) && audio.duration > 0) {
                dur.textContent = formatDuration(Math.round(audio.duration));
              }
            });
            audio.addEventListener("timeupdate", () => {
              const total = audio.duration || totalSeconds || 1;
              updateBars(Math.min(1, audio.currentTime / total));
              dur.textContent = formatDuration(Math.floor(audio.currentTime));
            });
            audio.addEventListener("ended", () => {
              playBtn.innerHTML = PLAY_SVG;
              updateBars(0);
              dur.textContent = formatDuration(Math.round(audio.duration || totalSeconds || 0));
            });
            return audio;
          };

          playBtn.addEventListener("click", async () => {
            const a = ensureAudio();
            if (!a.paused) {
              a.pause();
              playBtn.innerHTML = PLAY_SVG;
            } else {
              try {
                await a.play();
                playBtn.innerHTML = PAUSE_SVG;
              } catch {
                showToast("Could not play this voice note", "error");
              }
            }
          });

          wave.addEventListener("click", (e) => {
            const a = ensureAudio();
            const rect = wave.getBoundingClientRect();
            const pct = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
            if (Number.isFinite(a.duration) && a.duration > 0) {
              a.currentTime = pct * a.duration;
              updateBars(pct);
            }
          });

          speedBtn.addEventListener("click", () => {
            rateIdx = (rateIdx + 1) % rates.length;
            const rate = rates[rateIdx];
            speedBtn.textContent = `${rate}x`;
            if (audio) audio.playbackRate = rate;
          });

          player.append(playBtn, wave, dur, speedBtn);
          return player;
        };

        const wrap = document.createElement("div");
        if (msg.fileName && msg.originalFileUrl) {
          const badge = document.createElement("div");
          badge.className = "voice-badge";
          badge.textContent = `🌐 ${msg.fileName.replace("Translated voice note ", "").replace(/[()]/g, "")}`;
          wrap.appendChild(badge);
        }
        wrap.appendChild(buildVoicePlayer(msg.fileUrl, msg.voiceSeconds));
        if (msg.content) {
          const tr = document.createElement("p");
          tr.className = "msg-text";
          tr.dir = "auto";
          tr.style.marginTop = "6px";
          tr.style.paddingTop = "6px";
          tr.style.borderTop = "1px solid rgba(0,0,0,0.08)";
          tr.textContent = msg.content;
          wrap.appendChild(tr);
        }
        if (msg.originalFileUrl) {
          const origToggle = document.createElement("button");
          origToggle.type = "button";
          origToggle.className = "voice-orig-btn";
          origToggle.textContent = "🎧 Original voice";
          let origHolder = null;
          origToggle.addEventListener("click", () => {
            if (origHolder) {
              origHolder.classList.toggle("hidden");
              return;
            }
            origHolder = document.createElement("div");
            origHolder.style.marginTop = "6px";
            origHolder.appendChild(buildVoicePlayer(msg.originalFileUrl, msg.voiceSeconds));
            wrap.appendChild(origHolder);
          });
          wrap.appendChild(origToggle);
        }
        bubble.appendChild(wrap);
      } else {
        const p = document.createElement("p");
        p.className = "msg-text";
        p.dir = "auto";
        p.textContent = msg.content;
        bubble.appendChild(p);
      }

      const meta = document.createElement("div");
      meta.className = "msg-meta";
      if (msg.starred) meta.append("★ ");
      meta.append(formatMsgTime(msg.createdAt));
      if (outgoing) meta.append(" ✓✓");
      bubble.appendChild(meta);

      if (!msg.deletedAt) {
        const actBtn = document.createElement("button");
        actBtn.type = "button";
        actBtn.className = "msg-actions-trigger";
        actBtn.setAttribute("aria-label", "Message actions");
        actBtn.innerHTML = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="m6 9 6 6 6-6"/></svg>';
        actBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          const rect = actBtn.getBoundingClientRect();
          const items = [
            { label: "Reply", action: () => setReplyTo(msg) },
            { label: "✨ AI Reply", action: () => openAiSuggestions(msg) },
            { label: msg.starred ? "Unstar message" : "Star message", action: () => toggleStar(msg) },
          ];
          if (msg.content) {
            items.push({
              label: "Copy",
              action: () => navigator.clipboard.writeText(msg.content).then(() => showToast("Message copied", "success")),
            });
          }
          if (outgoing) {
            items.push({ divider: true });
            items.push({ label: "Delete for everyone", danger: true, action: () => deleteMsg(msg.id) });
          }
          openContextMenu(rect.left, rect.bottom + 4, items);
        });
        bubble.appendChild(actBtn);
      }

      row.appendChild(bubble);
      els.messagesContainer.appendChild(row);
    });

    els.messagesScroll.scrollTop = els.messagesScroll.scrollHeight;
    renderInfoPane(conv);
  }

  function renderInfoPane(conv) {
    els.infoPane.classList.toggle("hidden", !state.infoOpen);
    if (!state.infoOpen) return;
    const name = convName(conv);
    const other = conv.members.find((m) => m.profile.id !== state.data.currentUser.id)?.profile;
    document.getElementById("info-pane-title").textContent = conv.isGroup ? "Group info" : "Contact info";
    renderAvatar(document.getElementById("info-avatar"), name, convAvatar(conv), conv.isGroup);
    document.getElementById("info-name").textContent = name;
    document.getElementById("info-sub").textContent = conv.isGroup
      ? `${conv.members.length} members`
      : (other?.username ? `@${other.username}` : "Community member");
    document.getElementById("info-about").textContent = conv.isGroup
      ? "A place to share messages, ideas and updates."
      : (other?.about || "");
    document.getElementById("info-fav-state").textContent = conv.favorite ? "On" : "Off";
    document.getElementById("info-mute-state").textContent = conv.muted ? "On" : "Off";
    const files = conv.messages.filter((m) => m.kind === "file" && !m.deletedAt);
    document.getElementById("info-files-count").textContent = String(files.length);
    const infoDeleteBtn = document.getElementById("info-delete-chat-btn");
    if (infoDeleteBtn) {
      infoDeleteBtn.textContent = conv.isGroup ? "🗑 Delete group chat" : "🗑 Delete contact";
    }

    const membersCard = document.getElementById("info-members-card");
    membersCard.classList.toggle("hidden", !conv.isGroup);
    if (conv.isGroup) {
      const mList = document.getElementById("info-members-list");
      mList.innerHTML = "";
      conv.members.forEach((m) => {
        const div = document.createElement("div");
        div.style.cssText = "display:flex;align-items:center;gap:10px;font-size:14px;";
        const av = document.createElement("span");
        av.className = "avatar avatar-sm";
        renderAvatar(av, m.profile.displayName, m.profile.avatarUrl);
        const span = document.createElement("span");
        span.textContent = m.profile.id === state.data.currentUser.id ? "You" : m.profile.displayName;
        div.append(av, span);
        mList.appendChild(div);
      });
    }
  }

  async function renderMemberList() {
    const rawQ = state.memberQuery.trim();
    const q = rawQ.toLowerCase().replace(/^@/, "");
    const isGroup = state.newConvoMode === "group";
    els.newConvoTitle.textContent = isGroup ? "New group" : "New chat";
    els.groupNameInput.classList.toggle("hidden", !isGroup);
    els.groupCreateBar.classList.toggle("hidden", !isGroup);
    els.groupSelectedCount.textContent = `${state.selectedGroupMembers.size} selected`;

    const quickBar = document.getElementById("username-quick-bar");
    const quickLabel = document.getElementById("username-quick-label");
    if (!isGroup && q.length >= 3 && /^[a-z0-9._]+$/.test(q)) {
      quickBar.classList.remove("hidden");
      quickLabel.textContent = `Start chat with @${q}`;
    } else {
      quickBar.classList.add("hidden");
    }

    let members = [];
    if (q) {
      try {
        const searchRes = await api(`/api/users/search?q=${encodeURIComponent(rawQ)}`);
        members = searchRes.users || [];
      } catch {
        members = [];
      }
    }

    els.memberList.innerHTML = "";
    if (!q) {
      const prompt = document.createElement("div");
      prompt.style.cssText = "padding: 40px 24px; text-align: center; color: var(--wa-secondary); font-size: 13px; line-height: 1.5;";
      prompt.textContent = "Search by @username or name above to find another user.";
      els.memberList.appendChild(prompt);
      return;
    }
    if (members.length === 0) {
      const empty = document.createElement("div");
      empty.style.cssText = "padding: 36px 24px; text-align: center; color: var(--wa-secondary); font-size: 13px;";
      empty.textContent = q ? `No users found for "@${q}".` : "No other community members yet.";
      els.memberList.appendChild(empty);
      return;
    }

    members.forEach((m) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chat-item-btn";
      btn.style.width = "100%";
      btn.style.borderBottom = "1px solid var(--wa-header)";

      const av = document.createElement("span");
      av.className = "avatar avatar-lg";
      renderAvatar(av, m.displayName, m.avatarUrl);

      const info = document.createElement("span");
      info.className = "chat-item-body";
      const nameEl = document.createElement("span");
      nameEl.className = "chat-item-name";
      nameEl.style.display = "block";
      nameEl.textContent = m.displayName;
      const subEl = document.createElement("span");
      subEl.className = "chat-item-preview";
      subEl.style.display = "block";
      subEl.textContent = m.username ? `@${m.username} · ${m.about}` : m.about;
      info.append(nameEl, subEl);

      btn.append(av, info);
      if (isGroup) {
        const check = document.createElement("span");
        const checked = state.selectedGroupMembers.has(m.id);
        check.style.cssText = `width:20px;height:20px;border-radius:4px;border:1px solid var(--wa-icon);display:inline-flex;align-items:center;justify-content:center;${checked ? "background:var(--wa-brand);border-color:var(--wa-brand);color:#fff;" : ""}`;
        check.textContent = checked ? "✓" : "";
        btn.appendChild(check);
      }

      btn.addEventListener("click", async () => {
        if (isGroup) {
          if (state.selectedGroupMembers.has(m.id)) state.selectedGroupMembers.delete(m.id);
          else state.selectedGroupMembers.add(m.id);
          renderMemberList();
        } else {
          try {
            const res = await api("/api/conversations/direct", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ targetUserId: m.id }),
            });
            closeSubViews();
            await refreshData();
            selectConversation(res.conversationId);
          } catch (err) {
            showToast(err.message, "error");
          }
        }
      });
      els.memberList.appendChild(btn);
    });
  }

  function closeSubViews() {
    state.newConvoMode = null;
    els.viewChats.classList.remove("hidden");
    els.viewNewConvo.classList.add("hidden");
    els.viewProfile.classList.add("hidden");
  }

  function openNewConvo(mode) {
    state.newConvoMode = mode;
    state.selectedGroupMembers.clear();
    els.groupNameInput.value = "";
    els.memberSearchInput.value = "";
    state.memberQuery = "";
    els.viewChats.classList.add("hidden");
    els.viewProfile.classList.add("hidden");
    els.viewNewConvo.classList.remove("hidden");
    renderMemberList();
  }

  function openProfileEditor() {
    state.pendingAvatarPath = null;
    document.getElementById("profile-name-input").value = state.data.currentUser.displayName;
    document.getElementById("profile-username-input").value = state.data.currentUser.username || "";
    document.getElementById("profile-about-input").value = state.data.currentUser.about;
    renderAvatar(
      document.getElementById("profile-editor-avatar"),
      state.data.currentUser.displayName,
      state.data.currentUser.avatarUrl,
    );
    els.viewChats.classList.add("hidden");
    els.viewNewConvo.classList.add("hidden");
    els.viewProfile.classList.remove("hidden");
  }

  async function selectConversation(id) {
    state.selectedId = id;
    state.infoOpen = false;
    state.replyTo = null;
    els.replyBanner.classList.add("hidden");
    els.appShell.classList.add("mobile-chat-open");
    renderSidebar();
    renderChatWindow();
    api(`/api/conversations/${id}/read`, { method: "POST" }).catch(() => {});
    document.getElementById("ai-suggestions-tray")?.classList.add("hidden");
  }

  async function openAiSuggestions(targetMsg = null) {
    if (!state.selectedId) return;
    if (targetMsg) setReplyTo(targetMsg);
    const tray = document.getElementById("ai-suggestions-tray");
    const listEl = document.getElementById("ai-suggestions-list");
    tray.classList.remove("hidden");
    listEl.innerHTML = '<div style="font-size:12px;color:var(--wa-secondary);padding:6px 4px;">AI is reading &amp; thinking like a human…</div>';
    try {
      const res = await api("/api/ai/suggest-reply", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          conversationId: state.selectedId,
          messageId: targetMsg ? targetMsg.id : null,
          targetLanguage: els.langSelect.value || "original",
        }),
      });
      listEl.innerHTML = "";
      (res.suggestions || []).forEach((item) => {
        const chip = document.createElement("button");
        chip.type = "button";
        chip.className = "ai-chip";

        const top = document.createElement("div");
        top.className = "ai-chip-top";
        const lbl = document.createElement("span");
        lbl.className = "ai-chip-label";
        lbl.textContent = item.label || "Reply";
        const th = document.createElement("span");
        th.className = "ai-chip-thought";
        th.textContent = item.thought || "";
        top.append(lbl, th);

        const body = document.createElement("div");
        body.className = "ai-chip-reply";
        body.textContent = item.reply;

        const actions = document.createElement("div");
        actions.className = "ai-chip-actions";

        const editBtn = document.createElement("button");
        editBtn.type = "button";
        editBtn.className = "ai-edit-btn";
        editBtn.textContent = "Edit first";
        editBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          els.messageInput.value = item.reply;
          tray.classList.add("hidden");
          updateComposerButtons();
          els.messageInput.focus();
        });

        const sendBtn = document.createElement("button");
        sendBtn.type = "button";
        sendBtn.className = "ai-approve-btn";
        sendBtn.textContent = "Approve & Send ✓";
        sendBtn.addEventListener("click", async (e) => {
          e.stopPropagation();
          els.messageInput.value = item.reply;
          tray.classList.add("hidden");
          await sendTextMessage();
        });

        actions.append(editBtn, sendBtn);
        chip.append(top, body, actions);
        chip.addEventListener("click", () => {
          els.messageInput.value = item.reply;
          tray.classList.add("hidden");
          updateComposerButtons();
          els.messageInput.focus();
        });
        listEl.appendChild(chip);
      });
    } catch (err) {
      tray.classList.add("hidden");
      showToast(err.message, "error");
    }
  }

  function setReplyTo(msg) {
    state.replyTo = msg;
    els.replyBannerSender.textContent = `Replying to ${msg.senderId === state.data.currentUser.id ? "yourself" : msg.senderName}`;
    els.replyBannerText.textContent = msg.content || msg.fileName || "Voice message";
    els.replyBanner.classList.remove("hidden");
    els.messageInput.focus();
  }

  async function setPreference(convId, field, value) {
    try {
      await api(`/api/conversations/${convId}/preference`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ field, value }),
      });
      await refreshData();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function toggleStar(msg) {
    try {
      await api(`/api/messages/${msg.id}/star`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ starred: msg.starred }),
      });
      await refreshData();
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function deleteMsg(id) {
    try {
      await api(`/api/messages/${id}`, { method: "DELETE" });
      await refreshData();
      showToast("Message deleted", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function deleteConversation(conv) {
    if (!conv) return;
    const label = convName(conv);
    if (!window.confirm(`Delete ${conv.isGroup ? "group" : "contact"} "${label}" from your chats?`)) {
      return;
    }
    try {
      await api(`/api/conversations/${conv.id}`, { method: "DELETE" });
      if (state.selectedId === conv.id) {
        state.selectedId = null;
        state.infoOpen = false;
        els.appShell.classList.remove("mobile-chat-open");
      }
      await refreshData();
      showToast(`${conv.isGroup ? "Group" : "Contact"} deleted`, "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  async function browserTranslateText(text, targetLang) {
    if (!targetLang || targetLang === "original") return text;
    const tl = targetLang === "zh" ? "zh-CN" : targetLang;
    try {
      const url = `https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=${encodeURIComponent(tl)}&dt=t&q=${encodeURIComponent(text)}`;
      const res = await fetch(url);
      if (res.ok) {
        const payload = await res.json();
        const segs = Array.isArray(payload) && Array.isArray(payload[0]) ? payload[0] : [];
        const joined = segs.map((s) => (Array.isArray(s) && s[0] ? String(s[0]) : "")).join("").trim();
        if (joined) return joined;
      }
    } catch {}
    try {
      const src = /[\u0900-\u097F]/.test(text) ? "hi" : (tl === "en" ? "hi" : "en");
      if (src === tl) return text;
      const mmUrl = `https://api.mymemory.translated.net/get?q=${encodeURIComponent(text.slice(0, 500))}&langpair=${encodeURIComponent(`${src}|${tl}`)}`;
      const res = await fetch(mmUrl);
      if (res.ok) {
        const data = await res.json();
        const out = String(data?.responseData?.translatedText || "").trim();
        if (out && !out.toUpperCase().includes("MYMEMORY WARNING")) return out;
      }
    } catch {}
    return null;
  }

  async function sendTextMessage() {
    const content = els.messageInput.value.trim();
    if (!content || state.sending || !state.selectedId) return;
    state.sending = true;
    els.messageInput.value = "";
    updateComposerButtons();
    const targetLanguage = els.langSelect.value;
    if (targetLanguage !== "original") {
      els.sendingStatus.textContent = "Translating…";
      els.sendingStatus.classList.remove("hidden");
    }
    try {
      await api("/api/messages", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          conversationId: state.selectedId,
          content,
          kind: "text",
          targetLanguage,
          replyToId: state.replyTo ? state.replyTo.id : null,
        }),
      });
      state.replyTo = null;
      els.replyBanner.classList.add("hidden");
      await refreshData();
    } catch (err) {
      if (targetLanguage !== "original") {
        const fallbackTranslated = await browserTranslateText(content, targetLanguage);
        if (fallbackTranslated) {
          try {
            await api("/api/messages", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                conversationId: state.selectedId,
                content: fallbackTranslated,
                kind: "text",
                targetLanguage: "original",
                replyToId: state.replyTo ? state.replyTo.id : null,
              }),
            });
            state.replyTo = null;
            els.replyBanner.classList.add("hidden");
            await refreshData();
            return;
          } catch (innerErr) {
            els.messageInput.value = content;
            showToast(innerErr.message, "error");
            return;
          }
        }
      }
      els.messageInput.value = content;
      showToast(err.message, "error");
    } finally {
      state.sending = false;
      els.sendingStatus.classList.add("hidden");
      updateComposerButtons();
    }
  }

  function updateComposerButtons() {
    const hasText = els.messageInput.value.trim().length > 0;
    els.sendTextBtn.classList.toggle("hidden", !hasText);
    els.startRecordBtn.classList.toggle("hidden", hasText);
  }

  async function startRecording() {
    if (!navigator.mediaDevices?.getUserMedia) {
      showToast("Voice recording is not supported in this browser", "error");
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const recorder = new MediaRecorder(stream);
      state.mediaStream = stream;
      state.mediaRecorder = recorder;
      state.audioChunks = [];
      state.cancelRecording = false;
      state.recordSeconds = 0;
      state.speechTranscript = "";
      els.recordTimer.textContent = "0:00";

      const SPEECH_CODES = {
        en: "en-US", hi: "hi-IN", mr: "mr-IN", gu: "gu-IN", bn: "bn-IN",
        ta: "ta-IN", te: "te-IN", kn: "kn-IN", ml: "ml-IN", pa: "pa-IN",
        ur: "ur-IN", ar: "ar-SA", es: "es-ES", fr: "fr-FR", de: "de-DE",
        pt: "pt-BR", zh: "zh-CN", ja: "ja-JP", ko: "ko-KR", ru: "ru-RU"
      };
      const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (SpeechRec) {
        try {
          const sr = new SpeechRec();
          const chosenSource = els.sourceLangSelect?.value || "auto";
          if (chosenSource !== "auto" && SPEECH_CODES[chosenSource]) {
            sr.lang = SPEECH_CODES[chosenSource];
          } else if (els.langSelect.value === "en") {
            sr.lang = "hi-IN";
          }
          sr.continuous = true;
          sr.interimResults = true;
          sr.onresult = (ev) => {
            const parts = [];
            for (let i = 0; i < ev.results.length; i++) {
              if (ev.results[i][0]?.transcript) parts.push(ev.results[i][0].transcript);
            }
            state.speechTranscript = parts.join(" ").trim();
          };
          sr.start();
          state.speechRec = sr;
        } catch {}
      }

      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) state.audioChunks.push(e.data);
      };
      recorder.onstop = async () => {
        if (state.speechRec) {
          await new Promise((resolve) => {
            let done = false;
            const finish = () => {
              if (!done) {
                done = true;
                resolve();
              }
            };
            state.speechRec.onend = finish;
            try { state.speechRec.stop(); } catch { finish(); }
            setTimeout(finish, 400);
          });
          state.speechRec = null;
        }
        stream.getTracks().forEach((t) => t.stop());
        clearInterval(state.recordTimer);
        els.recordingRow.classList.add("hidden");
        els.normalComposerRow.classList.remove("hidden");
        if (state.cancelRecording) return;

        const seconds = Math.max(1, state.recordSeconds);
        const lang = els.langSelect.value;
        const blob = new Blob(state.audioChunks, { type: recorder.mimeType || "audio/webm" });
        state.sending = true;
        els.sendingStatus.textContent = lang === "original" ? "Sending voice…" : "Translating voice…";
        els.sendingStatus.classList.remove("hidden");
        try {
          if (lang !== "original") {
            const buildVoiceFd = (translatedText = "") => {
              const fd = new FormData();
              fd.append("audio", new File([blob], "voice.webm", { type: blob.type || "audio/webm" }));
              fd.append("conversationId", state.selectedId);
              fd.append("targetLanguage", lang);
              fd.append("sourceLanguage", els.sourceLangSelect?.value || "auto");
              fd.append("voiceSeconds", String(seconds));
              if (state.speechTranscript) fd.append("transcript", state.speechTranscript);
              if (translatedText) fd.append("translatedText", translatedText);
              if (state.replyTo) fd.append("replyToId", state.replyTo.id);
              return fd;
            };
            try {
              await api("/api/messages/voice-translated", { method: "POST", body: buildVoiceFd() });
            } catch (serverErr) {
              if (!state.speechTranscript) throw serverErr;
              const translatedText = await browserTranslateText(state.speechTranscript, lang);
              if (!translatedText) throw serverErr;
              await api("/api/messages/voice-translated", { method: "POST", body: buildVoiceFd(translatedText) });
            }
            showToast("Voice note translated and sent", "success");
          } else {
            const fd = new FormData();
            fd.append("conversationId", state.selectedId);
            fd.append("file", new File([blob], "voice.webm", { type: blob.type || "audio/webm" }));
            const uploaded = await api("/api/attachments", { method: "POST", body: fd });
            await api("/api/messages", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                conversationId: state.selectedId,
                content: "",
                kind: "voice",
                fileUrl: uploaded.fileUrl,
                fileName: "Voice note",
                voiceSeconds: seconds,
                replyToId: state.replyTo ? state.replyTo.id : null,
              }),
            });
          }
          state.replyTo = null;
          els.replyBanner.classList.add("hidden");
          await refreshData();
        } catch (err) {
          showToast(err.message, "error");
        } finally {
          state.sending = false;
          els.sendingStatus.classList.add("hidden");
        }
      };

      recorder.start();
      els.normalComposerRow.classList.add("hidden");
      els.recordingRow.classList.remove("hidden");
      state.recordTimer = setInterval(() => {
        state.recordSeconds += 1;
        els.recordTimer.textContent = formatDuration(state.recordSeconds);
      }, 1000);
    } catch {
      showToast("Allow microphone access to record a voice note", "error");
    }
  }

  function stopRecording(cancel = false) {
    state.cancelRecording = cancel;
    if (state.mediaRecorder && state.mediaRecorder.state === "recording") {
      state.mediaRecorder.stop();
    }
  }

  async function refreshData() {
    state.data = await api("/api/messaging");
    state.searchedPeople = [];
    const savedLang = localStorage.getItem(`abchat-message-language-${state.data.currentUser.id}`);
    if (savedLang && [...els.langSelect.options].some((o) => o.value === savedLang)) {
      els.langSelect.value = savedLang;
    }
    const savedSourceLang = localStorage.getItem(`abchat-source-language-${state.data.currentUser.id}`);
    if (savedSourceLang && els.sourceLangSelect && [...els.sourceLangSelect.options].some((o) => o.value === savedSourceLang)) {
      els.sourceLangSelect.value = savedSourceLang;
    }
    if (!state.selectedId || !state.data.conversations.some((c) => c.id === state.selectedId)) {
      const first = [...state.data.conversations]
        .filter((c) => !c.archived)
        .sort((a, b) => new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime())[0];
      state.selectedId = first ? first.id : null;
    }
    renderSidebar();
    renderChatWindow();
  }

  let pollTimer = null;
  function startPollingFallback() {
    if (pollTimer) return;
    pollTimer = setInterval(() => {
      if (!document.hidden) refreshData().catch(() => {});
    }, 3500);
  }
  function stopPollingFallback() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function connectWebSocket() {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    let ws;
    try {
      ws = new WebSocket(`${proto}//${window.location.host}/ws`);
    } catch {
      startPollingFallback();
      return;
    }
    state.ws = ws;
    ws.onopen = () => {
      stopPollingFallback();
    };
    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === "refresh") {
          refreshData().catch(() => {});
        } else if (msg.type && msg.type.startsWith("call-")) {
          handleCallSignal(msg);
        }
      } catch {}
    };
    ws.onerror = () => {
      startPollingFallback();
    };
    ws.onclose = () => {
      if (state.ws === ws) state.ws = null;
      startPollingFallback();
      setTimeout(connectWebSocket, 4000);
    };
  }

  // -------------------------------------------------------------------------
  // Voice & Video Calling (WebRTC over WebSocket signaling)
  // -------------------------------------------------------------------------
  const callState = {
    active: false,
    conversationId: null,
    callType: "voice",
    pc: null,
    localStream: null,
    pendingOffer: null,
    pendingIce: [],
    timerInterval: null,
    elapsedSeconds: 0,
    micMuted: false,
    camOff: false,
  };

  function sendWsSignal(payload) {
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify(payload));
    }
  }

  function showCallModal({ name, avatarUrl, statusText, incoming = false, isVideo = false }) {
    const modal = document.getElementById("call-modal");
    renderAvatar(document.getElementById("call-peer-avatar"), name, avatarUrl);
    document.getElementById("call-peer-name").textContent = name;
    document.getElementById("call-status-text").textContent = statusText;
    document.getElementById("call-incoming-actions").classList.toggle("hidden", !incoming);
    document.getElementById("call-active-actions").classList.toggle("hidden", incoming);
    document.getElementById("call-cam-btn").classList.toggle("hidden", !isVideo);
    document.getElementById("call-remote-video").classList.toggle("hidden", !isVideo);
    document.getElementById("call-local-video").classList.toggle("hidden", !isVideo);
    document.getElementById("call-voice-stage").classList.toggle("hidden", false);
    modal.classList.remove("hidden");
  }

  function startCallTimer() {
    clearInterval(callState.timerInterval);
    callState.elapsedSeconds = 0;
    const statusEl = document.getElementById("call-status-text");
    statusEl.textContent = "00:00";
    callState.timerInterval = setInterval(() => {
      callState.elapsedSeconds += 1;
      const m = String(Math.floor(callState.elapsedSeconds / 60)).padStart(2, "0");
      const s = String(callState.elapsedSeconds % 60).padStart(2, "0");
      statusEl.textContent = `${m}:${s}`;
    }, 1000);
  }

  function cleanupCall() {
    clearInterval(callState.timerInterval);
    callState.timerInterval = null;
    if (callState.pc) {
      callState.pc.onicecandidate = null;
      callState.pc.ontrack = null;
      callState.pc.close();
      callState.pc = null;
    }
    if (callState.localStream) {
      callState.localStream.getTracks().forEach((t) => t.stop());
      callState.localStream = null;
    }
    const rv = document.getElementById("call-remote-video");
    const lv = document.getElementById("call-local-video");
    const ra = document.getElementById("call-remote-audio");
    if (rv) rv.srcObject = null;
    if (lv) lv.srcObject = null;
    if (ra) ra.srcObject = null;
    callState.active = false;
    callState.conversationId = null;
    callState.pendingOffer = null;
    callState.pendingIce = [];
    callState.micMuted = false;
    callState.camOff = false;
    document.getElementById("call-mute-btn")?.classList.remove("is-off");
    document.getElementById("call-cam-btn")?.classList.remove("is-off");
    document.getElementById("call-modal")?.classList.add("hidden");
  }

  function createPeerConnection(conversationId) {
    const pc = new RTCPeerConnection({
      iceServers: [{ urls: "stun:stun.l.google.com:19302" }],
    });
    pc.onicecandidate = (event) => {
      if (event.candidate) {
        sendWsSignal({
          type: "call-ice",
          conversationId,
          candidate: event.candidate,
        });
      }
    };
    pc.ontrack = (event) => {
      const [remoteStream] = event.streams;
      if (!remoteStream) return;
      if (callState.callType === "video") {
        const rv = document.getElementById("call-remote-video");
        rv.srcObject = remoteStream;
        rv.classList.remove("hidden");
        document.getElementById("call-voice-stage").classList.add("hidden");
      } else {
        document.getElementById("call-remote-audio").srcObject = remoteStream;
      }
    };
    pc.onconnectionstatechange = () => {
      if (pc.connectionState === "connected") {
        startCallTimer();
      } else if (pc.connectionState === "failed" || pc.connectionState === "disconnected") {
        endActiveCall(false);
      }
    };
    return pc;
  }

  async function startCall(callType) {
    const conv = state.data?.conversations?.find((c) => c.id === state.selectedId);
    if (!conv) return;
    if (callState.active) return;
    if (!navigator.mediaDevices?.getUserMedia) {
      showToast("Calling requires microphone/camera access in this browser", "error");
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: true,
        video: callType === "video",
      });
      callState.active = true;
      callState.conversationId = conv.id;
      callState.callType = callType;
      callState.localStream = stream;
      callState.pendingIce = [];

      const name = convName(conv);
      showCallModal({
        name,
        avatarUrl: convAvatar(conv),
        statusText: callType === "video" ? "Starting video call…" : "Calling…",
        incoming: false,
        isVideo: callType === "video",
      });

      if (callType === "video") {
        document.getElementById("call-local-video").srcObject = stream;
      }

      const pc = createPeerConnection(conv.id);
      callState.pc = pc;
      stream.getTracks().forEach((track) => pc.addTrack(track, stream));

      const offer = await pc.createOffer();
      await pc.setLocalDescription(offer);
      sendWsSignal({
        type: "call-offer",
        conversationId: conv.id,
        callType,
        sdp: offer,
      });
    } catch {
      cleanupCall();
      showToast(`Allow ${callType === "video" ? "camera & microphone" : "microphone"} access to make a call`, "error");
    }
  }

  async function acceptIncomingCall() {
    if (!callState.pendingOffer || !callState.conversationId) return;
    const convId = callState.conversationId;
    const callType = callState.callType;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: true,
        video: callType === "video",
      });
      callState.localStream = stream;
      document.getElementById("call-incoming-actions").classList.add("hidden");
      document.getElementById("call-active-actions").classList.remove("hidden");
      document.getElementById("call-cam-btn").classList.toggle("hidden", callType !== "video");
      document.getElementById("call-status-text").textContent = "Connecting…";
      if (callType === "video") {
        const lv = document.getElementById("call-local-video");
        lv.srcObject = stream;
        lv.classList.remove("hidden");
      }

      const pc = createPeerConnection(convId);
      callState.pc = pc;
      stream.getTracks().forEach((track) => pc.addTrack(track, stream));

      await pc.setRemoteDescription(new RTCSessionDescription(callState.pendingOffer));
      for (const cand of callState.pendingIce) {
        await pc.addIceCandidate(new RTCIceCandidate(cand)).catch(() => {});
      }
      callState.pendingIce = [];

      const answer = await pc.createAnswer();
      await pc.setLocalDescription(answer);
      sendWsSignal({
        type: "call-answer",
        conversationId: convId,
        sdp: answer,
      });
      startCallTimer();
    } catch {
      endActiveCall(true);
      showToast("Could not access microphone/camera to answer call", "error");
    }
  }

  function endActiveCall(notifyPeer = true) {
    const convId = callState.conversationId;
    if (notifyPeer && convId) {
      sendWsSignal({ type: "call-end", conversationId: convId });
    }
    cleanupCall();
  }

  async function handleCallSignal(msg) {
    if (msg.type === "call-status") {
      if (callState.active && callState.conversationId === msg.conversationId) {
        document.getElementById("call-status-text").textContent =
          msg.onlineCount > 0 ? "Ringing…" : "Calling… (waiting for user to open abchat)";
      }
      return;
    }
    if (msg.type === "call-offer") {
      if (callState.active) {
        sendWsSignal({ type: "call-reject", conversationId: msg.conversationId });
        return;
      }
      callState.active = true;
      callState.conversationId = msg.conversationId;
      callState.callType = msg.callType === "video" ? "video" : "voice";
      callState.pendingOffer = msg.sdp;
      callState.pendingIce = [];
      showCallModal({
        name: msg.fromName || "Incoming Call",
        avatarUrl: msg.fromAvatarUrl || null,
        statusText: callState.callType === "video" ? "Incoming video call…" : "Incoming voice call…",
        incoming: true,
        isVideo: callState.callType === "video",
      });
      return;
    }
    if (msg.type === "call-answer" && callState.pc && msg.conversationId === callState.conversationId) {
      await callState.pc.setRemoteDescription(new RTCSessionDescription(msg.sdp)).catch(() => {});
      for (const cand of callState.pendingIce) {
        await callState.pc.addIceCandidate(new RTCIceCandidate(cand)).catch(() => {});
      }
      callState.pendingIce = [];
      startCallTimer();
      return;
    }
    if (msg.type === "call-ice" && msg.candidate && msg.conversationId === callState.conversationId) {
      if (callState.pc && callState.pc.remoteDescription) {
        await callState.pc.addIceCandidate(new RTCIceCandidate(msg.candidate)).catch(() => {});
      } else {
        callState.pendingIce.push(msg.candidate);
      }
      return;
    }
    if ((msg.type === "call-reject" || msg.type === "call-end") && msg.conversationId === callState.conversationId) {
      cleanupCall();
      showToast(msg.type === "call-reject" ? "Call declined" : "Call ended", "info");
    }
  }

  // Build Emoji Picker
  EMOJIS.forEach((em) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "emoji-btn";
    b.textContent = em;
    b.addEventListener("click", () => {
      els.messageInput.value += em;
      els.emojiPopover.classList.add("hidden");
      updateComposerButtons();
      els.messageInput.focus();
    });
    els.emojiPopover.appendChild(b);
  });

  // Event Listeners
  document.getElementById("theme-toggle-btn").addEventListener("click", () => {
    document.documentElement.classList.toggle("dark");
  });
  const mobileFrameToggle = document.getElementById("mobile-frame-toggle");
  if (mobileFrameToggle) {
    const applyMobileFrame = (enabled) => {
      els.appShell.classList.toggle("mobile-frame", enabled);
      mobileFrameToggle.classList.toggle("active", enabled);
    };
    try {
      const savedFrame = localStorage.getItem("abchat-mobile-frame");
      // Default to sleek mobile-size frame on desktop unless toggled off
      applyMobileFrame(savedFrame !== "0");
    } catch {
      applyMobileFrame(true);
    }
    mobileFrameToggle.addEventListener("click", () => {
      const next = !els.appShell.classList.contains("mobile-frame");
      applyMobileFrame(next);
      try { localStorage.setItem("abchat-mobile-frame", next ? "1" : "0"); } catch {}
    });
  }
  const openAppBtn = document.getElementById("open-app-popup-btn");
  if (openAppBtn) {
    openAppBtn.addEventListener("click", () => {
      if (window.openAppDownloadPopup) window.openAppDownloadPopup();
    });
  }
  document.getElementById("new-chat-btn").addEventListener("click", () => openNewConvo("chat"));
  document.getElementById("new-convo-back").addEventListener("click", closeSubViews);
  document.getElementById("open-profile-btn").addEventListener("click", openProfileEditor);
  document.getElementById("profile-back-btn").addEventListener("click", closeSubViews);
  document.getElementById("archived-back-bar").addEventListener("click", () => {
    state.showArchived = false;
    renderSidebar();
  });

  document.getElementById("sidebar-menu-btn").addEventListener("click", (e) => {
    e.stopPropagation();
    const rect = e.currentTarget.getBoundingClientRect();
    const archivedCount = state.data.conversations.filter((c) => c.archived).length;
    openContextMenu(rect.left, rect.bottom + 4, [
      { label: "New group", action: () => openNewConvo("group") },
      { label: `Archived chats (${archivedCount})`, action: () => { state.showArchived = true; renderSidebar(); } },
      { label: "Your profile", action: openProfileEditor },
      { label: "Get mobile app", action: () => window.openAppDownloadPopup && window.openAppDownloadPopup() },
      { divider: true },
      {
        label: "Log out",
        danger: true,
        action: async () => {
          await fetch("/api/auth/signout", { method: "POST" });
          window.location.href = "/auth";
        },
      },
    ]);
  });

  els.chatSearchInput.addEventListener("input", async (e) => {
    state.query = e.target.value;
    const raw = state.query.trim();
    if (!raw) {
      state.searchedPeople = [];
      renderSidebar();
      return;
    }
    renderSidebar();
    try {
      const res = await api(`/api/users/search?q=${encodeURIComponent(raw)}`);
      if (state.query.trim() === raw) {
        state.searchedPeople = res.users || [];
        renderSidebar();
      }
    } catch {
      state.searchedPeople = [];
    }
  });

  document.querySelectorAll("#filter-pills .filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      state.filter = pill.dataset.filter;
      document.querySelectorAll("#filter-pills .filter-pill").forEach((p) => p.classList.toggle("active", p === pill));
      renderSidebar();
    });
  });

  els.memberSearchInput.addEventListener("input", (e) => {
    state.memberQuery = e.target.value;
    void renderMemberList();
  });

  document.getElementById("username-quick-btn").addEventListener("click", async () => {
    const uname = state.memberQuery.trim().replace(/^@/, "");
    if (!uname) return;
    try {
      const res = await api("/api/conversations/direct", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: uname }),
      });
      closeSubViews();
      await refreshData();
      selectConversation(res.conversationId);
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("create-group-submit").addEventListener("click", async () => {
    const name = els.groupNameInput.value.trim();
    if (!name) {
      showToast("Enter a group name", "error");
      return;
    }
    try {
      const res = await api("/api/conversations/group", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, memberIds: [...state.selectedGroupMembers] }),
      });
      closeSubViews();
      await refreshData();
      selectConversation(res.conversationId);
      showToast("Group created", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("profile-photo-input").addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await api("/api/avatars", { method: "POST", body: fd });
      state.pendingAvatarPath = res.avatarPath;
      renderAvatar(document.getElementById("profile-editor-avatar"), state.data.currentUser.displayName, res.previewUrl);
      showToast("Photo ready — save your profile to apply it", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("save-profile-btn").addEventListener("click", async () => {
    const displayName = document.getElementById("profile-name-input").value.trim();
    const username = document.getElementById("profile-username-input").value.trim();
    const about = document.getElementById("profile-about-input").value.trim();
    if (!displayName) {
      showToast("Enter your display name", "error");
      return;
    }
    try {
      await api("/api/profile", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          displayName,
          ...(username ? { username } : {}),
          about,
          ...(state.pendingAvatarPath ? { avatarUrl: state.pendingAvatarPath } : {}),
        }),
      });
      closeSubViews();
      await refreshData();
      showToast("Profile updated", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  els.mobileBackBtn.addEventListener("click", () => {
    els.appShell.classList.remove("mobile-chat-open");
  });

  document.getElementById("open-info-btn").addEventListener("click", () => {
    state.infoOpen = !state.infoOpen;
    renderChatWindow();
  });
  document.getElementById("close-info-btn").addEventListener("click", () => {
    state.infoOpen = false;
    renderChatWindow();
  });

  document.getElementById("info-fav-btn").addEventListener("click", () => {
    const conv = state.data.conversations.find((c) => c.id === state.selectedId);
    if (conv) setPreference(conv.id, "favorite", !conv.favorite);
  });
  document.getElementById("info-mute-btn").addEventListener("click", () => {
    const conv = state.data.conversations.find((c) => c.id === state.selectedId);
    if (conv) setPreference(conv.id, "muted", !conv.muted);
  });
  const infoDeleteBtn = document.getElementById("info-delete-chat-btn");
  if (infoDeleteBtn) {
    infoDeleteBtn.addEventListener("click", () => {
      const conv = state.data.conversations.find((c) => c.id === state.selectedId);
      if (conv) void deleteConversation(conv);
    });
  }
  const aiSuggestBtn = document.getElementById("ai-suggest-btn");
  if (aiSuggestBtn) aiSuggestBtn.addEventListener("click", () => openAiSuggestions(null));
  const closeAiTrayBtn = document.getElementById("close-ai-tray-btn");
  if (closeAiTrayBtn) {
    closeAiTrayBtn.addEventListener("click", () => {
      document.getElementById("ai-suggestions-tray").classList.add("hidden");
    });
  }

  document.getElementById("voice-call-btn")?.addEventListener("click", () => startCall("voice"));
  document.getElementById("video-call-btn")?.addEventListener("click", () => startCall("video"));
  document.getElementById("call-accept-btn")?.addEventListener("click", acceptIncomingCall);
  document.getElementById("call-decline-btn")?.addEventListener("click", () => {
    const convId = callState.conversationId;
    if (convId) sendWsSignal({ type: "call-reject", conversationId: convId });
    cleanupCall();
  });
  document.getElementById("call-end-btn")?.addEventListener("click", () => endActiveCall(true));
  document.getElementById("call-mute-btn")?.addEventListener("click", (e) => {
    if (!callState.localStream) return;
    callState.micMuted = !callState.micMuted;
    callState.localStream.getAudioTracks().forEach((t) => { t.enabled = !callState.micMuted; });
    e.currentTarget.classList.toggle("is-off", callState.micMuted);
  });
  document.getElementById("call-cam-btn")?.addEventListener("click", (e) => {
    if (!callState.localStream) return;
    callState.camOff = !callState.camOff;
    callState.localStream.getVideoTracks().forEach((t) => { t.enabled = !callState.camOff; });
    e.currentTarget.classList.toggle("is-off", callState.camOff);
  });

  document.getElementById("search-msg-btn").addEventListener("click", () => {
    state.searchOpen = !state.searchOpen;
    renderChatWindow();
    if (state.searchOpen) els.msgSearchInput.focus();
  });
  document.getElementById("msg-search-close").addEventListener("click", () => {
    state.searchOpen = false;
    state.msgSearchQuery = "";
    els.msgSearchInput.value = "";
    renderChatWindow();
  });
  els.msgSearchInput.addEventListener("input", (e) => {
    state.msgSearchQuery = e.target.value;
    renderChatWindow();
  });

  document.getElementById("clear-starred-filter").addEventListener("click", () => {
    state.starredOnly = false;
    renderChatWindow();
  });

  document.getElementById("chat-menu-btn").addEventListener("click", (e) => {
    e.stopPropagation();
    const conv = state.data.conversations.find((c) => c.id === state.selectedId);
    if (!conv) return;
    const rect = e.currentTarget.getBoundingClientRect();
    openContextMenu(rect.left, rect.bottom + 4, [
      { label: conv.isGroup ? "Group info" : "Contact info", action: () => { state.infoOpen = true; renderChatWindow(); } },
      { label: "✨ Suggest AI Reply", action: () => openAiSuggestions(null) },
      { label: state.starredOnly ? "Show all messages" : "Starred messages", action: () => { state.starredOnly = !state.starredOnly; renderChatWindow(); } },
      { label: "Export chat", action: () => {
          const lines = conv.messages.map((m) => `[${new Date(m.createdAt).toLocaleString()}] ${m.senderName}: ${m.content || m.fileName || "Voice message"}`);
          const blob = new Blob([lines.join("\n")], { type: "text/plain;charset=utf-8" });
          const a = document.createElement("a");
          a.href = URL.createObjectURL(blob);
          a.download = `${convName(conv).replace(/[^a-zA-Z0-9_-]/g, "-")}-chat.txt`;
          a.click();
        },
      },
      { divider: true },
      { label: conv.isGroup ? "Delete group chat" : "Delete contact", danger: true, action: () => deleteConversation(conv) },
    ]);
  });

  els.langSelect.addEventListener("change", () => {
    if (state.data?.currentUser?.id) {
      localStorage.setItem(`abchat-message-language-${state.data.currentUser.id}`, els.langSelect.value);
    }
  });
  if (els.sourceLangSelect) {
    els.sourceLangSelect.addEventListener("change", () => {
      if (state.data?.currentUser?.id) {
        localStorage.setItem(`abchat-source-language-${state.data.currentUser.id}`, els.sourceLangSelect.value);
      }
    });
  }

  document.getElementById("cancel-reply-btn").addEventListener("click", () => {
    state.replyTo = null;
    els.replyBanner.classList.add("hidden");
  });

  document.getElementById("emoji-toggle-btn").addEventListener("click", (e) => {
    e.stopPropagation();
    els.emojiPopover.classList.toggle("hidden");
  });

  document.getElementById("attach-file-btn").addEventListener("click", () => {
    els.fileUploadInput.click();
  });

  async function uploadAndSendFile(file) {
    if (!file || !state.selectedId) return;
    const fd = new FormData();
    fd.append("conversationId", state.selectedId);
    fd.append("file", file);
    try {
      const uploaded = await api("/api/attachments", { method: "POST", body: fd });
      await api("/api/messages", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          conversationId: state.selectedId,
          content: "",
          kind: "file",
          fileUrl: uploaded.fileUrl,
          fileName: uploaded.fileName,
          fileSize: uploaded.fileSize,
          replyToId: state.replyTo ? state.replyTo.id : null,
        }),
      });
      state.replyTo = null;
      els.replyBanner.classList.add("hidden");
      await refreshData();
      showToast("Sent", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  }

  els.fileUploadInput.addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    await uploadAndSendFile(file);
    els.fileUploadInput.value = "";
  });

  // Record or choose video message
  const videoModal = document.getElementById("video-record-modal");
  const videoPreview = document.getElementById("video-preview-el");
  const videoStartStopBtn = document.getElementById("video-start-stop-btn");
  const videoRecStatus = document.getElementById("video-rec-status");
  const videoRecTimer = document.getElementById("video-rec-timer");
  const videoUploadInput = document.getElementById("video-upload-input");
  let videoStream = null;
  let videoRecorder = null;
  let videoChunks = [];
  let videoTimer = null;
  let videoSeconds = 0;

  function closeVideoModal() {
    clearInterval(videoTimer);
    videoTimer = null;
    if (videoRecorder && videoRecorder.state === "recording") {
      videoRecorder.onstop = null;
      videoRecorder.stop();
    }
    videoRecorder = null;
    if (videoStream) {
      videoStream.getTracks().forEach((t) => t.stop());
      videoStream = null;
    }
    videoPreview.srcObject = null;
    videoStartStopBtn.textContent = "⏺ Start Recording";
    videoRecStatus.textContent = "Camera ready";
    videoRecTimer.textContent = "0:00";
    videoModal.classList.add("hidden");
  }

  document.getElementById("record-video-btn")?.addEventListener("click", async () => {
    if (!state.selectedId) return;
    videoModal.classList.remove("hidden");
    if (!navigator.mediaDevices?.getUserMedia) {
      videoRecStatus.textContent = "Camera unavailable — choose a video file";
      return;
    }
    try {
      videoStream = await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
      videoPreview.srcObject = videoStream;
      videoRecStatus.textContent = "Camera ready";
    } catch {
      videoRecStatus.textContent = "Camera blocked — use Choose Video instead";
    }
  });

  document.getElementById("close-video-modal-btn")?.addEventListener("click", closeVideoModal);
  videoModal?.addEventListener("click", (e) => {
    if (e.target === videoModal) closeVideoModal();
  });

  document.getElementById("video-pick-file-btn")?.addEventListener("click", () => {
    videoUploadInput.click();
  });

  videoUploadInput?.addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (file) {
      closeVideoModal();
      await uploadAndSendFile(file);
    }
    videoUploadInput.value = "";
  });

  videoStartStopBtn?.addEventListener("click", () => {
    if (videoRecorder && videoRecorder.state === "recording") {
      videoRecorder.stop();
      return;
    }
    if (!videoStream) {
      videoUploadInput.click();
      return;
    }
    videoChunks = [];
    videoSeconds = 0;
    videoRecTimer.textContent = "0:00";
    videoRecorder = new MediaRecorder(videoStream);
    videoRecorder.ondataavailable = (ev) => {
      if (ev.data.size > 0) videoChunks.push(ev.data);
    };
    videoRecorder.onstop = async () => {
      clearInterval(videoTimer);
      const blob = new Blob(videoChunks, { type: videoRecorder?.mimeType || "video/webm" });
      const file = new File([blob], `video-${Date.now()}.webm`, { type: blob.type || "video/webm" });
      closeVideoModal();
      await uploadAndSendFile(file);
    };
    videoRecorder.start();
    videoStartStopBtn.textContent = "⏹ Stop & Send Video";
    videoRecStatus.textContent = "Recording video…";
    videoTimer = setInterval(() => {
      videoSeconds += 1;
      videoRecTimer.textContent = formatDuration(videoSeconds);
    }, 1000);
  });

  els.messageInput.addEventListener("input", updateComposerButtons);
  document.getElementById("message-form").addEventListener("submit", (e) => {
    e.preventDefault();
    sendTextMessage();
  });
  els.sendTextBtn.addEventListener("click", sendTextMessage);
  els.startRecordBtn.addEventListener("click", startRecording);
  document.getElementById("cancel-record-btn").addEventListener("click", () => stopRecording(true));
  document.getElementById("send-record-btn").addEventListener("click", () => stopRecording(false));

  // Initial load
  refreshData().then(connectWebSocket).catch((err) => showToast(err.message, "error"));
})();
