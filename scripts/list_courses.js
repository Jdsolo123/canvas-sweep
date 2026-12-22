// Run with Claude in Chrome's javascript tool on a signed-in Canvas tab. GET requests only, no API token.
// Lists every course you are enrolled in as a student, with its term and assignment count,
// so you can pick this term's real classes. Old courses and non-class pages (library, advising,
// training, clubs) are flagged, not hidden. Saves canvas-courses-<timestamp>.json to the download folder.
const NON_CLASS = /librar|advis|orientation|training|sandbox|resource|club|community|integrity|career|tutorial|onboarding|module 0|student life/i;
const getAll = async (url) => {
  const out = [];
  while (url) {
    const r = await fetch(url, { credentials: 'same-origin' });
    if (r.status === 401) throw new Error('signed out');
    if (!r.ok) throw new Error('HTTP ' + r.status);
    out.push(...JSON.parse((await r.text()).replace(/^while\(1\);/, '')));
    const next = (r.headers.get('Link') || '').match(/<([^>]+)>;\s*rel="next"/);
    url = next ? next[1] : null;
  }
  return out;
};
const now = new Date();
const courses = await getAll('/api/v1/courses?enrollment_type=student&enrollment_state=active&include[]=term&per_page=100');
const list = [];
for (const c of courses) {
  if (!c.name) continue;
  let assignments = null;
  try {
    const r = await fetch(`/api/v1/courses/${c.id}/assignments?per_page=100`, { credentials: 'same-origin' });
    assignments = r.ok ? JSON.parse((await r.text()).replace(/^while\(1\);/, '')).length : null;
  } catch (e) { assignments = null; }
  const term = c.term || {};
  const ended = (term.end_at && new Date(term.end_at) < now) || (c.end_at && new Date(c.end_at) < now);
  const why = [];
  if (ended) why.push('term ended');
  if (NON_CLASS.test(c.name)) why.push('name looks like a non-class page');
  if (assignments === 0) why.push('no assignments');
  if (!term.name || /default term/i.test(term.name)) why.push('no real term');
  list.push({ canvas_id: c.id, name: c.name, code: c.course_code || '', term: term.name || null,
    term_end: term.end_at || c.end_at || null, assignments, guess: why.length === 0, why });
}
const a = document.createElement('a');
a.href = URL.createObjectURL(new Blob([JSON.stringify(list)], { type: 'application/json' }));
a.download = `canvas-courses-${now.toISOString().replace(/\D/g, '').slice(0, 14)}.json`;
document.body.appendChild(a); a.click(); a.remove();
`${list.length} courses, ${list.filter(x => x.guess).length} look like this term's classes -> ` + a.download;
