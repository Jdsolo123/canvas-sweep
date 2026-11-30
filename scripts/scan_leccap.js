// Run with Claude in Chrome's javascript tool on a signed-in leccap tab (https://leccap.engin.umich.edu/leccap/).
// Read-only. Replace COURSES with the config's course list. Skips courses with no leccap_site.
// Downloads leccap-scan-<time>.json: per course, every recording with its full caption text and timing.
const courses = COURSES.filter(c => c.leccap_site);
const scan = {};
for (const c of courses) {
  try {
    // The site page builds its recording list with JavaScript, so load it in a hidden same-origin frame.
    const keys = await new Promise((resolve, reject) => {
      const f = document.createElement('iframe');
      f.style.display = 'none'; f.src = `/leccap/site/${c.leccap_site}`;
      let tries = 0;
      const poll = () => {
        let doc; try { doc = f.contentDocument; } catch { doc = null; }
        if (!doc || !doc.location.host.includes('leccap')) { f.remove(); return reject(new Error('signed out')); }
        const links = [...doc.querySelectorAll('a[href*="/player/r/"]')];
        if (links.length || ++tries > 30) { f.remove(); resolve([...new Set(links.map(a => a.getAttribute('href').split('/').pop()))]); }
        else setTimeout(poll, 500);
      };
      f.onload = () => setTimeout(poll, 500);
      document.body.appendChild(f);
    });
    const recordings = [];
    for (const key of keys) {
      const r = await fetch(`/leccap/player/api/product/?rk=${key}`, { credentials: 'same-origin' });
      if (!r.ok) { recordings.push({ key, title: key, error: 'HTTP ' + r.status, captions: [] }); continue; }
      const j = await r.json(), p = (j.info?.products || [])[0] || {};
      recordings.push({
        key, title: j.title, date: j.date,
        duration: p.movie_exported_duration ?? p.movie_length_as_recorded ?? null,
        caption_status: j.info?.captionStatus ?? 'none',
        captions: (j.info?.captions || []).map(x => [x.intime, x.text.replace(/<br\s*\/?>/g, ' ')]),
      });
    }
    scan[c.name] = { leccap: { status: 'ok', total: keys.length, recordings } };
  } catch (e) {
    scan[c.name] = { leccap: { status: e.message, recordings: [] } };
  }
}
const a = document.createElement('a');
a.href = URL.createObjectURL(new Blob([JSON.stringify(scan)], { type: 'application/json' }));
a.download = `leccap-scan-${new Date().toISOString().replace(/\D/g, '').slice(0, 14)}.json`;
document.body.appendChild(a); a.click(); a.remove();
Object.entries(scan).map(([n, v]) => `${n}: ${v.leccap.status}, ${v.leccap.recordings.length} recordings`).join('; ') + ' -> ' + a.download;
