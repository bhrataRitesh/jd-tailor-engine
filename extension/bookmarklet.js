/**
 * Zero-Token 1-Click Tailor Bookmarklet (No-Slop UI Compliant)
 * Scrapes current job page JD (Indeed, LinkedIn, Naukri, Greenhouse, Lever, generic),
 * compiles custom 1-page PDF via localhost:8765/tailor, copies absolute PDF path to clipboard,
 * and shows a clean Slate Noir notification card.
 */
(function () {
  const BRIDGE = "http://127.0.0.1:8765";

  function pickText(selectors) {
    for (const sel of selectors) {
      const el = document.querySelector(sel);
      if (el && el.innerText && el.innerText.trim().length > 2) {
        return el.innerText.trim();
      }
    }
    return "";
  }

  const title = pickText([
    "h1.jobsearch-JobInfoHeader-title",
    "h2.jobsearch-JobInfoHeader-title",
    ".job-details-jobs-unified-top-card__job-title h1",
    ".jd-header-title",
    "h1",
  ]).replace(/\s*-\s*job post$/i, "");

  const company = pickText([
    "[data-testid='inlineHeader-companyName']",
    ".job-details-jobs-unified-top-card__company-name a",
    ".jd-header-comp-name a",
    "[data-company-name='true']",
  ]) || document.title.split("|")[0].trim().slice(0, 40);

  const jdText = pickText([
    "#jobDescriptionText",
    ".jobs-description__content",
    ".dang-inner-html",
    "#job-description",
    "main",
  ]) || document.body.innerText.slice(0, 8000);

  const esc = (s) =>
    String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function showToast(htmlContent) {
    const existing = document.getElementById("jd-tailor-toast");
    if (existing) existing.remove();

    const box = document.createElement("div");
    box.id = "jd-tailor-toast";
    box.style.cssText = [
      "position:fixed",
      "bottom:20px",
      "right:20px",
      "z-index:2147483647",
      "width:360px",
      "background:#0f172a",
      "color:#f1f5f9",
      "border:1px solid #334155",
      "border-radius:8px",
      "padding:14px 16px",
      "font-family:Inter,system-ui,-apple-system,sans-serif",
      "font-size:13px",
      "line-height:1.45",
      "box-shadow:0 2px 8px rgba(0,0,0,0.24)",
    ].join(";");

    box.innerHTML = htmlContent;
    document.body.appendChild(box);
  }

  showToast(
    `<div style="font-weight:600;color:#f1f5f9;margin-bottom:4px;">Compiling Custom ATS PDF...</div>
     <div style="color:#94a3b8;font-size:12px;">${esc(company)} — ${esc(title)}</div>`
  );

  fetch(`${BRIDGE}/tailor`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      jd: jdText,
      company: company,
      role: title,
      track: "auto",
      copy_clipboard: true,
    }),
  })
    .then((r) => r.json())
    .then((res) => {
      if (res.error) throw new Error(res.error);
      const kws = (res.matched_keywords || []).slice(0, 8).join(", ");
      const sizeKb = Math.round((res.size_bytes || 0) / 1024);
      const fileName = (res.pdf_path || "").split("/").pop();
      showToast(
        `<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
           <span style="font-weight:600;color:#38bdf8;">${esc(res.track.toUpperCase())} Track • ${esc(res.match_score)}% Fit</span>
           <button onclick="this.closest('#jd-tailor-toast').remove()" style="background:#1e293b;color:#94a3b8;border:1px solid #334155;border-radius:6px;padding:2px 8px;cursor:pointer;font-size:12px;">Close</button>
         </div>
         <div style="background:#1e293b;border:1px solid #334155;border-radius:6px;padding:8px 10px;margin-bottom:8px;">
           <div style="font-weight:600;font-size:12px;color:#f1f5f9;">${esc(fileName)} (${esc(sizeKb)} KB • ${esc(res.pages)} pg)</div>
           <div style="font-size:11px;color:#94a3b8;margin-top:2px;">Matched: ${esc(kws || "Core Track Keywords")}</div>
         </div>
         <div style="display:flex;gap:8px;align-items:center;">
           <button id="jd-reveal-btn" style="flex:1;background:#2563eb;color:#ffffff;border:none;border-radius:6px;padding:7px 10px;font-size:12px;font-weight:500;cursor:pointer;">Reveal in Finder</button>
           <span style="font-size:11px;color:#94a3b8;">Path copied (Cmd+Shift+G)</span>
         </div>`
      );
      const btn = document.getElementById("jd-reveal-btn");
      if (btn) {
        btn.onclick = () => fetch(`${BRIDGE}/reveal?path=${encodeURIComponent(res.pdf_path)}`);
      }
    })
    .catch((err) => {
      showToast(
        `<div style="font-weight:600;color:#f87171;margin-bottom:4px;">Tailor Bridge Error</div>
         <div style="color:#94a3b8;font-size:12px;">${esc(err.message)}. Start server: <code>python3 -m src.auto_apply serve</code></div>`
      );
    });
})();
