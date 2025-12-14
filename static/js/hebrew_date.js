// static/js/hebrew_date.js
// מציג תאריך עברי בתאים בלוח (באותיות, בלי ספרות).

(function () {
  function padHebrewNumerals(num) {
    // המרה לגימטריה (אותיות) כולל גרש/גרשיים
    // כללים חשובים: 15=ט״ו, 16=ט״ז
    const ones = ["", "א", "ב", "ג", "ד", "ה", "ו", "ז", "ח", "ט"];
    const tens = ["", "י", "כ", "ל", "מ", "נ", "ס", "ע", "פ", "צ"];
    const hundreds = ["", "ק", "ר", "ש", "ת", "תק", "תר", "תש", "תת", "תתק"];

    function addMarks(s) {
      // גרש/גרשיים
      if (!s) return s;
      if (s.length === 1) return s + "׳";
      return s.slice(0, -1) + "״" + s.slice(-1);
    }

    let n = num;

    // אלפים
    let out = "";
    const thousands = Math.floor(n / 1000);
    n = n % 1000;
    if (thousands > 0) {
      // בד"כ מציגים רק את האלף כאות + גרש (למשל ה׳)
      out += ones[thousands] + "׳ ";
    }

    // מאות
    const h = Math.floor(n / 100);
    n = n % 100;
    if (h > 0) out += hundreds[h];

    // 15/16 מיוחדים
    if (n === 15) {
      out += "טו";
      return out.trim().includes(" ") ? out.trim().replace(/טו$/, addMarks("טו")) : addMarks(out.trim());
    }
    if (n === 16) {
      out += "טז";
      return out.trim().includes(" ") ? out.trim().replace(/טז$/, addMarks("טז")) : addMarks(out.trim());
    }

    // עשרות + יחידות
    const t = Math.floor(n / 10);
    const o = n % 10;
    if (t > 0) out += tens[t];
    if (o > 0) out += ones[o];

    // להוסיף גרשיים לחלק האחרון (בלי האלפים)
    // אם יש אלפים, נסמן רק את החלק של אחרי הרווח
    const trimmed = out.trim();
    if (trimmed.includes(" ")) {
      const parts = trimmed.split(" ");
      const last = parts.pop();
      parts.push(addMarks(last));
      return parts.join(" ");
    }
    return addMarks(trimmed);
  }

  function hebrewMonthNameFromIntl(dateObj) {
    // נשתמש ב-Intl כדי לקבל שם חודש עברי (זה החלק שחשוב שיהיה נכון)
    try {
      const fmtMonth = new Intl.DateTimeFormat("he-IL-u-ca-hebrew", { month: "long" });
      return fmtMonth.format(dateObj);
    } catch (e) {
      return "";
    }
  }

  function getHebrewParts(dateObj) {
    // ננסה לקבל day/month/year עבריים דרך Intl, כדי שנדע את הערכים המספריים.
    // אם זה לא נתמך, נעשה fallback בסיסי (אבל לרוב זה נתמך בכרום).
    try {
      const fmt = new Intl.DateTimeFormat("en-u-ca-hebrew", {
        day: "numeric",
        month: "numeric",
        year: "numeric"
      });
      const parts = fmt.formatToParts(dateObj);
      const map = {};
      parts.forEach(p => { map[p.type] = p.value; });
      const day = parseInt(map.day, 10);
      const year = parseInt(map.year, 10);
      return { day, year };
    } catch (e) {
      return null;
    }
  }

  function formatHebrewDate(iso) {
    const d = new Date(iso + "T00:00:00");

    // ניסיון 1: Intl עם nu-hebr (אותיות במקום ספרות) — עובד ברוב הדפדפנים החדשים
    try {
      const fmt = new Intl.DateTimeFormat("he-IL-u-ca-hebrew-nu-hebr", {
        day: "numeric",
        month: "long",
        year: "numeric"
      });
      const txt = fmt.format(d);

      // אם עדיין יש ספרות, נעבור לפולבאק
      if (!/[0-9]/.test(txt)) return txt;
    } catch (e) {
      // נמשיך לפולבאק
    }

    // פולבאק: חודש מ-Intl, יום ושנה -> המרה לגימטריה (אותיות)
    const parts = getHebrewParts(d);
    const monthName = hebrewMonthNameFromIntl(d);

    if (!parts || !monthName) {
      // במקרה קיצון – לפחות להחזיר משהו
      try {
        const fmt2 = new Intl.DateTimeFormat("he-IL-u-ca-hebrew", {
          day: "numeric",
          month: "long",
          year: "numeric"
        });
        return fmt2.format(d);
      } catch (e) {
        return "";
      }
    }

    const dayHeb = padHebrewNumerals(parts.day);
    const yearHeb = padHebrewNumerals(parts.year);

    // לדוגמה: ט״ו כסלו תשפ״ו
    return `${dayHeb} ${monthName} ${yearHeb}`;
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll(".js-heb-date").forEach((el) => {
      const iso = el.getAttribute("data-iso");
      el.textContent = formatHebrewDate(iso);
    });
  });
})();
