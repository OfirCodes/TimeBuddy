function pad2(n) { return String(n).padStart(2, "0"); }

function monthKey(dt) {
  return `${dt.getFullYear()}-${pad2(dt.getMonth() + 1)}`;
}

function gregISO(dt) {
  return `${dt.getFullYear()}-${pad2(dt.getMonth() + 1)}-${pad2(dt.getDate())}`;
}

function startOfMonth(dt) {
  return new Date(dt.getFullYear(), dt.getMonth(), 1);
}

function daysInMonth(dt) {
  return new Date(dt.getFullYear(), dt.getMonth() + 1, 0).getDate();
}

// Sunday-based grid (0..6)
function sundayDow(dt) {
  return dt.getDay();
}

let current = new Date();
current.setHours(0,0,0,0);

let cache = null;

async function fetchMonth(ym) {
  const res = await fetch(`/api/calendar?month=${encodeURIComponent(ym)}`);
  if (!res.ok) throw new Error("failed");
  return await res.json();
}

function renderCalendar(data) {
  cache = data;

  const title = document.getElementById("calTitle");
  title.textContent = data.month;

  const grid = document.getElementById("calendarGrid");
  grid.innerHTML = "";

  // Weekday header
  const week = ["א׳","ב׳","ג׳","ד׳","ה׳","ו׳","ש׳"];
  const header = document.createElement("div");
  header.className = "cal-row cal-weekhead";
  week.forEach(w => {
    const c = document.createElement("div");
    c.className = "cal-cell head";
    c.textContent = w;
    header.appendChild(c);
  });
  grid.appendChild(header);

  const [y, m] = data.month.split("-").map(x => parseInt(x, 10));
  const first = new Date(y, m - 1, 1);
  const total = daysInMonth(first);

  // Fill leading blanks
  let row = document.createElement("div");
  row.className = "cal-row";

  const lead = sundayDow(first); // 0=Sun
  for (let i = 0; i < lead; i++) {
    const cell = document.createElement("div");
    cell.className = "cal-cell empty";
    row.appendChild(cell);
  }

  for (let day = 1; day <= total; day++) {
    const dt = new Date(y, m - 1, day);
    const iso = gregISO(dt);

    const cell = document.createElement("button");
    cell.type = "button";
    cell.className = "cal-cell day";

    const top = document.createElement("div");
    top.className = "cal-daynum";
    top.textContent = day;

    const heb = document.createElement("div");
    heb.className = "cal-heb";
    heb.textContent = toHebrewDateNoDigits(iso);

    const events = (data.events && data.events[iso]) ? data.events[iso] : [];
    const badge = document.createElement("div");
    badge.className = "cal-badge";
    badge.textContent = events.length ? `${events.length}` : "";

    cell.appendChild(top);
    cell.appendChild(heb);
    cell.appendChild(badge);

    // today highlight
    const today = new Date();
    today.setHours(0,0,0,0);
    if (iso === gregISO(today)) cell.classList.add("today");

    cell.addEventListener("click", () => renderDay(iso));

    row.appendChild(cell);

    if ((lead + day) % 7 === 0) {
      grid.appendChild(row);
      row = document.createElement("div");
      row.className = "cal-row";
    }
  }

  // trailing blanks
  if (row.children.length) {
    while (row.children.length < 7) {
      const cell = document.createElement("div");
      cell.className = "cal-cell empty";
      row.appendChild(cell);
    }
    grid.appendChild(row);
  }

  // default select today if inside month
  const isoToday = gregISO(new Date());
  if (data.events && data.events[isoToday] !== undefined) {
    renderDay(isoToday);
  } else {
    // first day
    renderDay(`${data.month}-01`);
  }
}

function renderDay(iso) {
  const label = document.getElementById("selectedDateLabel");
  label.textContent = iso.split("-").reverse().join("/"); // dd/mm/yyyy

  const heb = document.getElementById("selectedHebrew");
  heb.textContent = toHebrewDateNoDigits(iso);

  const wrap = document.getElementById("dayEvents");
  wrap.innerHTML = "";

  const events = (cache && cache.events && cache.events[iso]) ? cache.events[iso] : [];

  if (!events.length) {
    const e = document.createElement("div");
    e.className = "empty";
    e.textContent = "אין משימות בתאריך הזה.";
    wrap.appendChild(e);
    return;
  }

  // Group by plan
  const byPlan = {};
  for (const ev of events) {
    const k = ev.plan_id;
    if (!byPlan[k]) byPlan[k] = { title: ev.plan_title, type: ev.plan_type, items: [] };
    byPlan[k].items.push(ev);
  }

  Object.keys(byPlan).forEach(pid => {
    const box = document.createElement("div");
    box.className = "event-box";

    const h = document.createElement("div");
    h.className = "event-head";
    h.innerHTML = `
      <div class="event-title">${byPlan[pid].title}</div>
      <div class="pill">${byPlan[pid].type}</div>
    `;
    box.appendChild(h);

    byPlan[pid].items.forEach(ev => {
      const item = document.createElement("div");
      item.className = "event-item";

      const timePart = (ev.start_time && ev.end_time)
        ? `<span class="ltr">${ev.start_time}-${ev.end_time}</span>`
        : `<span class="muted">ללא שעות</span>`;

      const hours = (ev.hours === null || ev.hours === undefined)
        ? "לא יודע"
        : Number(ev.hours).toFixed(1);

      item.innerHTML = `
        <div class="event-name">${ev.task_name}</div>
        <div class="event-meta">
          זמן: ${hours} | שעות ביום: ${timePart} | עדיפות: ${ev.priority}
        </div>
        <div class="event-meta muted">
          תאריך: <span class="ltr">${ev.date_greg}</span> | ${toHebrewDateNoDigits(iso)}
        </div>
      `;
      box.appendChild(item);
    });

    wrap.appendChild(box);
  });
}

async function load() {
  const ym = monthKey(current);
  const data = await fetchMonth(ym);
  renderCalendar(data);
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("prevMonth").addEventListener("click", async () => {
    current = new Date(current.getFullYear(), current.getMonth() - 1, 1);
    await load();
  });

  document.getElementById("nextMonth").addEventListener("click", async () => {
    current = new Date(current.getFullYear(), current.getMonth() + 1, 1);
    await load();
  });

  load().catch(() => {
    const grid = document.getElementById("calendarGrid");
    grid.innerHTML = `<div class="empty">שגיאה בטעינת לוח השנה.</div>`;
  });
});
