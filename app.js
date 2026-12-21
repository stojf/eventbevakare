(() => {
  const DATA_URL = "data/events.json";
  const NEW_WINDOW_DAYS = 3;

  const MONTHS_SV = [
    "januari", "februari", "mars", "april", "maj", "juni",
    "juli", "augusti", "september", "oktober", "november", "december",
  ];
  const MONTHS_SHORT_SV = [
    "jan", "feb", "mar", "apr", "maj", "jun",
    "jul", "aug", "sep", "okt", "nov", "dec",
  ];
  const WEEKDAYS_SHORT_SV = ["sön", "mån", "tis", "ons", "tor", "fre", "lör"];

  const state = {
    data: null,
    category: "Alla",
    organizer: "Alla",
    timeSlot: "Alla",
    hideRestricted: false,
    search: "",
  };

  const els = {
    lastUpdated: document.getElementById("last-updated"),
    sourcePills: document.getElementById("source-pills"),
    eventCounter: document.getElementById("event-counter"),
    categoryFilters: document.getElementById("category-filters"),
    timeslotFilters: document.getElementById("timeslot-filters"),
    organizerFilters: document.getElementById("organizer-filters"),
    hideRestricted: document.getElementById("hide-restricted"),
    searchInput: document.getElementById("search-input"),
    container: document.getElementById("events-container"),
  };

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function isNewEvent(firstSeenIso) {
    if (!firstSeenIso) return false;
    const seen = new Date(firstSeenIso);
    if (Number.isNaN(seen.getTime())) return false;
    const diffDays = (Date.now() - seen.getTime()) / (1000 * 60 * 60 * 24);
    return diffDays <= NEW_WINDOW_DAYS;
  }

  function isRestrictedEvent(ev) {
    const note = (ev.access_note || "").toLowerCase();
    return (
      note.includes("private banking") ||
      note.includes("female network") ||
      note.includes("women in finance") ||
      note.includes("active trading") ||
      note.includes("medlemmar") ||
      note.includes("inbjudna") ||
      note.includes("alumner") ||
      note.includes("studenter") ||
      note.includes("ansökan")
    );
  }

  function isCapacityWarning(ev) {
    const note = (ev.access_note || "").toLowerCase();
    return note.includes("fullbokat") || note.includes("få platser");
  }

  function parseLocalDate(isoDate) {
    const [y, m, d] = isoDate.split("-").map(Number);
    return new Date(y, m - 1, d);
  }

  function formatDateTimeSv(isoStr) {
    if (!isoStr) return "Okänd tid";
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return isoStr;
    return new Intl.DateTimeFormat("sv-SE", {
      dateStyle: "medium",
      timeStyle: "short",
    }).format(d);
  }

  function formatIcsDateTime(dateStr, timeStr, addMinutes = 0) {
    const [y, m, d] = dateStr.split("-").map(Number);
    if (!timeStr) {
      const dt = new Date(y, m - 1, d + (addMinutes ? 1 : 0));
      const pad = (n) => String(n).padStart(2, "0");
      return `${dt.getFullYear()}${pad(dt.getMonth() + 1)}${pad(dt.getDate())}`;
    }
    const [hh, mm] = timeStr.split(":").map(Number);
    const dt = new Date(y, m - 1, d, hh, mm + addMinutes);
    const pad = (n) => String(n).padStart(2, "0");
    return `${dt.getFullYear()}${pad(dt.getMonth() + 1)}${pad(dt.getDate())}T${pad(dt.getHours())}${pad(dt.getMinutes())}00`;
  }

  function escapeIcsText(text) {
    return String(text || "")
      .replace(/\\/g, "\\\\")
      .replace(/\n/g, "\\n")
      .replace(/,/g, "\\,")
      .replace(/;/g, "\\;");
  }

  function buildIcsContent(ev) {
    const uid = `${ev.id}@eventbevakare.local`;
    const nowStamp = new Date().toISOString().replace(/[-:]/g, "").replace(/\.\d{3}Z$/, "Z");
    const isAllDay = !ev.start_time;

    const dtStart = isAllDay
      ? `DTSTART;VALUE=DATE:${formatIcsDateTime(ev.date, null, 0)}`
      : `DTSTART;TZID=Europe/Stockholm:${formatIcsDateTime(ev.date, ev.start_time, 0)}`;

    let dtEnd;
    if (isAllDay) {
      dtEnd = `DTEND;VALUE=DATE:${formatIcsDateTime(ev.date, null, 1)}`;
    } else if (ev.end_time) {
      dtEnd = `DTEND;TZID=Europe/Stockholm:${formatIcsDateTime(ev.date, ev.end_time, 0)}`;
    } else {
      dtEnd = `DTEND;TZID=Europe/Stockholm:${formatIcsDateTime(ev.date, ev.start_time, 60)}`;
    }

    const descParts = [
      `Arrangör: ${ev.organizer} (${ev.category})`,
      ev.access_note ? `Tillgänglighet: ${ev.access_note}` : "",
      ev.registration_url ? `Anmälan/info: ${ev.registration_url}` : "",
    ].filter(Boolean);

    return [
      "BEGIN:VCALENDAR",
      "VERSION:2.0",
      "PRODID:-//Eventbevakare//Stockholm//SV",
      "CALSCALE:GREGORIAN",
      "BEGIN:VEVENT",
      `UID:${uid}`,
      `DTSTAMP:${nowStamp}`,
      dtStart,
      dtEnd,
      `SUMMARY:${escapeIcsText(`${ev.title} (${ev.organizer})`)}`,
      `LOCATION:${escapeIcsText(ev.location || "Stockholm")}`,
      `DESCRIPTION:${escapeIcsText(descParts.join("\n"))}`,
      ev.registration_url ? `URL:${ev.registration_url}` : "",
      "END:VEVENT",
      "END:VCALENDAR",
    ]
      .filter(Boolean)
      .join("\r\n");
  }

  function downloadIcs(ev) {
    const content = buildIcsContent(ev);
    const blob = new Blob([content], { type: "text/calendar;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const slug = (ev.title || "event")
      .toLowerCase()
      .replace(/[^a-z0-9åäö]+/gi, "-")
      .replace(/^-|-$/g, "")
      .slice(0, 48);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${ev.date}-${slug || ev.id}.ics`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function buildGoogleCalendarUrl(ev) {
    const isAllDay = !ev.start_time;
    const start = isAllDay
      ? formatIcsDateTime(ev.date, null, 0)
      : formatIcsDateTime(ev.date, ev.start_time, 0);
    const end = isAllDay
      ? formatIcsDateTime(ev.date, null, 1)
      : ev.end_time
        ? formatIcsDateTime(ev.date, ev.end_time, 0)
        : formatIcsDateTime(ev.date, ev.start_time, 60);

    const details = [
      `Arrangör: ${ev.organizer} (${ev.category})`,
      ev.access_note ? `Tillgänglighet: ${ev.access_note}` : "",
      ev.registration_url ? `Anmälan: ${ev.registration_url}` : "",
    ]
      .filter(Boolean)
      .join("\n");

    const params = new URLSearchParams({
      action: "TEMPLATE",
      text: `${ev.title} (${ev.organizer})`,
      dates: `${start}/${end}`,
      location: ev.location || "Stockholm",
      details,
      ctz: "Europe/Stockholm",
    });
    return `https://calendar.google.com/calendar/render?${params.toString()}`;
  }

  function renderStatusBar(data) {
    els.lastUpdated.textContent = `Senast uppdaterad: ${formatDateTimeSv(data.last_updated)}`;

    const sources = data.sources || {};
    const pills = Object.values(sources).map((src) => {
      const ok = src.status === "ok";
      const title = ok
        ? `${src.organizer}: OK (${src.upcoming_count} kommande)`
        : `${src.organizer}: Fel – ${src.error || "Kunde inte hämtas"}`;
      return `
        <a
          class="source-pill"
          href="${escapeHtml(src.url)}"
          target="_blank"
          rel="noopener noreferrer"
          title="${escapeHtml(title)}"
        >
          <span class="source-pill__dot source-pill__dot--${ok ? "ok" : "error"}" aria-label="${ok ? "OK" : "Fel"}"></span>
          <span>${escapeHtml(src.organizer)}</span>
          <span class="source-pill__count">${ok ? src.upcoming_count : "!"}</span>
        </a>
      `;
    });
    els.sourcePills.innerHTML = pills.join("");
  }

  function renderOrganizerFilters(data) {
    const sources = Object.values(data.sources || {}).map((s) => s.organizer);
    const fromEvents = (data.events || []).map((e) => e.organizer);
    const unique = Array.from(new Set([...sources, ...fromEvents])).filter(Boolean);

    const html = [
      `<button type="button" class="pill ${state.organizer === "Alla" ? "is-active" : ""}" data-organizer="Alla">Alla</button>`,
      ...unique.map(
        (org) =>
          `<button type="button" class="pill ${state.organizer === org ? "is-active" : ""}" data-organizer="${escapeHtml(org)}">${escapeHtml(org)}</button>`
      ),
    ].join("");

    els.organizerFilters.innerHTML = html;
  }

  function getFilteredEvents() {
    const all = state.data?.events || [];
    const q = state.search.trim().toLowerCase();

    return all.filter((ev) => {
      if (state.category !== "Alla" && ev.category !== state.category) return false;
      if (state.organizer !== "Alla" && ev.organizer !== state.organizer) return false;
      if (state.timeSlot !== "Alla" && ev.time_slot !== state.timeSlot) return false;
      if (state.hideRestricted && isRestrictedEvent(ev)) return false;
      if (q) {
        const hay = `${ev.title} ${ev.organizer} ${ev.location} ${ev.access_note}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function renderEvents() {
    const events = getFilteredEvents();
    const total = (state.data?.events || []).length;

    els.eventCounter.textContent =
      events.length === total
        ? `${total} kommande event`
        : `Visar ${events.length} av ${total} event`;

    if (events.length === 0) {
      els.container.innerHTML = `
        <div class="empty-state">
          <h3>Inga matchande evenemang</h3>
          <p>Prova att ändra eller återställa dina filter för att se fler kommande event.</p>
          <button type="button" class="btn btn--secondary" id="reset-filters-btn">Återställ filter</button>
        </div>
      `;
      const resetBtn = document.getElementById("reset-filters-btn");
      if (resetBtn) {
        resetBtn.addEventListener("click", resetFilters);
      }
      return;
    }

    // Group chronologically by month
    const groups = new Map();
    for (const ev of events) {
      const dt = parseLocalDate(ev.date);
      const key = `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}`;
      const label = `${MONTHS_SV[dt.getMonth()]} ${dt.getFullYear()}`;
      if (!groups.has(key)) {
        groups.set(key, { label, items: [] });
      }
      groups.get(key).items.push(ev);
    }

    const html = Array.from(groups.values())
      .map((group) => {
        const cards = group.items.map((ev) => renderEventCard(ev)).join("");
        return `
          <section class="month-group">
            <h2 class="month-group__heading">
              <span>${escapeHtml(group.label)}</span>
              <span>${group.items.length} st</span>
            </h2>
            <div class="event-stack">${cards}</div>
          </section>
        `;
      })
      .join("");

    els.container.innerHTML = html;

    // Bind calendar dropdown & .ics handlers
    els.container.querySelectorAll(".cal-menu__trigger").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const menu = btn.closest(".cal-menu");
        const wasOpen = menu.classList.contains("is-open");
        closeAllCalMenus();
        if (!wasOpen) {
          menu.classList.add("is-open");
          btn.setAttribute("aria-expanded", "true");
        }
      });
    });

    els.container.querySelectorAll("[data-ics-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const ev = (state.data?.events || []).find((item) => item.id === btn.dataset.icsId);
        if (ev) downloadIcs(ev);
        closeAllCalMenus();
      });
    });
  }

  function renderEventCard(ev) {
    const dt = parseLocalDate(ev.date);
    const weekday = WEEKDAYS_SHORT_SV[dt.getDay()];
    const day = dt.getDate();
    const monthShort = MONTHS_SHORT_SV[dt.getMonth()];

    const isNew = isNewEvent(ev.first_seen_at);
    const restricted = isRestrictedEvent(ev);
    const capWarn = isCapacityWarning(ev);
    const catSlug = (ev.category || "").toLowerCase().replace("ö", "o");

    const timeText = ev.start_time
      ? ev.end_time
        ? `${ev.start_time}–${ev.end_time}`
        : `kl. ${ev.start_time}`
      : "Tid ej angiven";

    const showAccessBadge = ev.access_note && ev.access_note !== "Öppet för alla";
    const accessClass = capWarn ? "badge--warn" : restricted ? "badge--restricted" : "badge--slot";

    const gcalUrl = buildGoogleCalendarUrl(ev);

    return `
      <article class="event-card ${isNew ? "event-card--new" : ""}">
        <div class="event-date-box" aria-label="${escapeHtml(ev.date)}">
          <span class="event-date-box__weekday">${weekday}</span>
          <span class="event-date-box__day">${day}</span>
          <span class="event-date-box__month">${monthShort}</span>
        </div>

        <div class="event-body">
          <div class="event-badges">
            ${isNew ? `<span class="badge badge--new">NY</span>` : ""}
            <span class="badge badge--${escapeHtml(catSlug)}">${escapeHtml(ev.category)}</span>
            <span class="badge badge--organizer">${escapeHtml(ev.organizer)}</span>
            <span class="badge badge--slot">${escapeHtml(ev.time_slot)}</span>
            ${showAccessBadge ? `<span class="badge ${accessClass}">${escapeHtml(ev.access_note)}</span>` : ""}
          </div>

          <h3 class="event-title">
            <a href="${escapeHtml(ev.registration_url)}" target="_blank" rel="noopener noreferrer">
              ${escapeHtml(ev.title)}
            </a>
          </h3>

          <div class="event-meta">
            <span class="event-meta__item">🕒 ${escapeHtml(timeText)}</span>
            <span class="event-meta__item">📍 ${escapeHtml(ev.location || "Stockholm")}</span>
          </div>
        </div>

        <div class="event-actions">
          <a
            class="btn btn--primary"
            href="${escapeHtml(ev.registration_url)}"
            target="_blank"
            rel="noopener noreferrer"
          >
            Anmäl dig ↗
          </a>
          <div class="cal-menu">
            <button type="button" class="btn btn--secondary cal-menu__trigger" aria-expanded="false">
              + Kalender
            </button>
            <div class="cal-menu__dropdown" role="menu">
              <button type="button" class="cal-menu__item" data-ics-id="${escapeHtml(ev.id)}" role="menuitem">
                📅 Ladda ner .ics
              </button>
              <a
                class="cal-menu__item"
                href="${escapeHtml(gcalUrl)}"
                target="_blank"
                rel="noopener noreferrer"
                role="menuitem"
              >
                📆 Google Calendar ↗
              </a>
            </div>
          </div>
        </div>
      </article>
    `;
  }

  function closeAllCalMenus() {
    document.querySelectorAll(".cal-menu.is-open").forEach((m) => {
      m.classList.remove("is-open");
      const btn = m.querySelector(".cal-menu__trigger");
      if (btn) btn.setAttribute("aria-expanded", "false");
    });
  }

  function setActivePill(container, attr, value) {
    container.querySelectorAll(".pill").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset[attr] === value);
    });
  }

  function resetFilters() {
    state.category = "Alla";
    state.organizer = "Alla";
    state.timeSlot = "Alla";
    state.hideRestricted = false;
    state.search = "";

    setActivePill(els.categoryFilters, "category", "Alla");
    setActivePill(els.organizerFilters, "organizer", "Alla");
    setActivePill(els.timeslotFilters, "timeslot", "Alla");
    els.hideRestricted.checked = false;
    els.searchInput.value = "";

    renderEvents();
  }

  function bindEvents() {
    els.categoryFilters.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-category]");
      if (!btn) return;
      state.category = btn.dataset.category;
      setActivePill(els.categoryFilters, "category", state.category);
      renderEvents();
    });

    els.timeslotFilters.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-timeslot]");
      if (!btn) return;
      state.timeSlot = btn.dataset.timeslot;
      setActivePill(els.timeslotFilters, "timeslot", state.timeSlot);
      renderEvents();
    });

    els.organizerFilters.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-organizer]");
      if (!btn) return;
      state.organizer = btn.dataset.organizer;
      setActivePill(els.organizerFilters, "organizer", state.organizer);
      renderEvents();
    });

    els.hideRestricted.addEventListener("change", () => {
      state.hideRestricted = els.hideRestricted.checked;
      renderEvents();
    });

    els.searchInput.addEventListener("input", () => {
      state.search = els.searchInput.value;
      renderEvents();
    });

    document.addEventListener("click", closeAllCalMenus);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeAllCalMenus();
    });
  }

  async function init() {
    bindEvents();
    try {
      const resp = await fetch(`${DATA_URL}?t=${Date.now()}`, { cache: "no-store" });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      state.data = await resp.json();
      renderStatusBar(state.data);
      renderOrganizerFilters(state.data);
      renderEvents();
    } catch (err) {
      els.lastUpdated.textContent = "Kunde inte läsa data/events.json";
      els.container.innerHTML = `
        <div class="error-state">
          <h3>Kunde inte ladda evenemang</h3>
          <p>Kontrollera att sidan körs via en lokal webbserver (t.ex. <code>python3 -m http.server</code>) eller GitHub Pages, och att <code>data/events.json</code> finns.</p>
          <p><small>${escapeHtml(err.message)}</small></p>
        </div>
      `;
    }
  }

  init();
})();
