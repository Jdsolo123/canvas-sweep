// Run with Claude in Chrome's javascript tool on a signed-in Canvas tab. GET requests only, no API token.
// Replace COURSES with the "courses" array from data/courses.json.
// Saves canvas-scan-<timestamp>.json to the browser's download folder, so no file list is retyped.
const courses = COURSES;
const getAll = async (url) => {
  const out = [];
  while (url) {
    const r = await fetch(url, { credentials: 'same-origin' });
    if (r.status === 401) throw new Error('signed out');
    if (r.status === 403) throw new Error('blocked (Files hidden for students, or signed out)');
    if (!r.ok) throw new Error('HTTP ' + r.status);
    out.push(...JSON.parse((await r.text()).replace(/^while\(1\);/, '')));
    const next = (r.headers.get('Link') || '').match(/<([^>]+)>;\s*rel="next"/);
    url = next ? next[1] : null;
  }
  return out;
};
const scan = {};
for (const c of courses) {
  try {
    const folders = await getAll(`/api/v1/courses/${c.canvas_id}/folders?per_page=100`);
    const files = await getAll(`/api/v1/courses/${c.canvas_id}/files?per_page=100`);
    const names = Object.fromEntries(folders.map(f => [f.id, f.full_name.replace(/^course files\/?/, '')]));
    const work = await getAll(`/api/v1/courses/${c.canvas_id}/assignments?per_page=100`);
    scan[c.name] = { canvas: { status: 'ok', total: files.length, files: files.map(f => ({
      id: f.id, name: f.display_name, folder: names[f.folder_id] ?? '?',
      modified: f.modified_at, size: f.size })),
      assignments: work.map(a => ({ id: a.id, name: a.name, due: a.due_at, url: a.html_url })) } };
  } catch (e) {
    scan[c.name] = { canvas: { status: e.message, files: [] } };
  }
}
const a = document.createElement('a');
a.href = URL.createObjectURL(new Blob([JSON.stringify(scan)], { type: 'application/json' }));
a.download = `canvas-scan-${new Date().toISOString().replace(/\D/g, '').slice(0, 14)}.json`;
document.body.appendChild(a); a.click(); a.remove();
Object.entries(scan).map(([n, v]) => `${n}: ${v.canvas.status}, ${v.canvas.files.length} files`).join('; ') + ' -> ' + a.download;
