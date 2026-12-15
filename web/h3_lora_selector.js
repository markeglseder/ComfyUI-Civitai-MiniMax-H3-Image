// Rows UI and Civitai browser for the CivitaiH3LoraSelector node. State lives in the node's hidden
// `loras_json` widget, so it is saved with the workflow and sent with the prompt.
import { app } from '../../scripts/app.js';

const NODE = 'CivitaiH3LoraSelector';
const ROW_H = 34;
const CSS = `
.h3l { display:flex; flex-direction:column; gap:4px; font:12px system-ui,sans-serif; color:#e4e4e7; }
.h3l-row { display:flex; align-items:center; gap:6px; height:${ROW_H - 4}px; background:#1f1f23; border:1px solid #27272a; border-radius:6px; padding:0 6px; }
.h3l-row.off { opacity:.45; }
.h3l-row img { width:24px; height:24px; object-fit:cover; border-radius:4px; }
.h3l-name { flex:1; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.h3l select, .h3l input[type=number], .h3m input, .h3m select { background:#27272a; color:#e4e4e7; border:1px solid #3f3f46; border-radius:5px; padding:2px 4px; font:inherit; }
.h3l select { max-width:90px; }
.h3l input[type=number] { width:58px; }
.h3l button, .h3m button { background:#27272a; color:#e4e4e7; border:1px solid #3f3f46; border-radius:5px; cursor:pointer; font:inherit; padding:4px 8px; }
.h3m-back { position:fixed; inset:0; background:rgba(0,0,0,.65); z-index:10000; display:flex; align-items:center; justify-content:center; }
.h3m { width:min(920px,94vw); height:min(760px,90vh); background:#18181b; color:#e4e4e7; border:1px solid #3f3f46; border-radius:10px; display:flex; flex-direction:column; font:13px system-ui,sans-serif; }
.h3m-bar { display:flex; gap:8px; align-items:center; padding:10px; border-bottom:1px solid #27272a; }
.h3m-bar input[type=search] { flex:1; padding:6px 8px; }
.h3m-msg { padding:0 10px; color:#a1a1aa; min-height:18px; margin-top:6px; }
.h3m-msg.bad { color:#f87171; }
.h3m-body { flex:1; overflow:auto; padding:10px; }
.h3m-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(180px,1fr)); gap:10px; }
.h3m-card { display:flex; flex-direction:column; text-align:left; padding:0 !important; overflow:hidden; }
.h3m-card img, .h3m-noimg { width:100%; aspect-ratio:4/5; object-fit:cover; background:#111113; }
.h3m-card span { padding:6px 8px 0; font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.h3m-card small { padding:2px 8px 8px; color:#a1a1aa; }
.h3m-more { display:block; margin:12px auto 0; }
`;

function el(tag, props = {}, ...children) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children.filter((c) => c != null && c !== ''));
  return e;
}

async function api(path, params) {
  const res = await fetch(`${path}?${new URLSearchParams(params)}`);
  const data = await res.json().catch(() => ({ error: `HTTP ${res.status}` }));
  if (data.error) throw new Error(data.error);
  return data;
}

const jsonWidget = (node) => node.widgets?.find((w) => w.name === 'loras_json');

function readRows(node) {
  try {
    const v = JSON.parse(jsonWidget(node)?.value || '[]');
    return Array.isArray(v) ? v : [];
  } catch {
    return [];
  }
}

function writeRows(node, rows) {
  const w = jsonWidget(node);
  w.value = JSON.stringify(rows);
  w.callback?.(w.value);
  app.graph.setDirtyCanvas(true, true);
}

const versionFields = (v) => ({
  air: v.air,
  versionName: v.name,
  thumbnailUrl: v.thumbnailUrl,
  triggerWord: v.trainedWords.join(', '),
});

function render(node) {
  const box = node.__h3l;
  const rows = readRows(node);
  const save = () => writeRows(node, rows);
  box.replaceChildren(
    ...rows.map((row, i) => {
      const on = el('input', {
        type: 'checkbox',
        checked: row.on !== false,
        title: 'Enable / disable',
      });
      const line = el('div', { className: 'h3l-row' + (row.on === false ? ' off' : '') });
      on.onchange = () => {
        row.on = on.checked;
        line.classList.toggle('off', !on.checked);
        save();
      };
      let version = null;
      if (row.versions?.length > 1) {
        version = el(
          'select',
          { title: 'Version' },
          ...row.versions.map((v) =>
            el('option', { value: v.air, textContent: v.name, selected: v.air === row.air })
          )
        );
        version.onchange = () => {
          Object.assign(row, versionFields(row.versions.find((v) => v.air === version.value)));
          save();
          render(node);
        };
      }
      const strength = el('input', {
        type: 'number',
        step: '0.05',
        value: row.strength ?? 1,
        title: 'Strength',
      });
      strength.onchange = () => {
        const n = parseFloat(strength.value);
        row.strength = Number.isNaN(n) ? 1 : n;
        save();
      };
      const remove = el('button', { textContent: '✕', title: 'Remove' });
      remove.onclick = () => {
        rows.splice(i, 1);
        save();
        render(node);
      };
      const words = row.triggerWord ? `\nTrigger words: ${row.triggerWord}` : '';
      line.append(
        ...[
          on,
          row.thumbnailUrl ? el('img', { src: row.thumbnailUrl }) : null,
          el('div', {
            className: 'h3l-name',
            textContent: row.name || row.air,
            title: `${row.name || ''} (${row.versionName || ''})\n${row.air}${words}`,
          }),
          version,
          strength,
          remove,
        ].filter(Boolean)
      );
      return line;
    }),
    el('button', { textContent: '＋ Add H3 LoRA', onclick: () => openBrowser(node) })
  );
  const need = node.computeSize();
  node.setSize([Math.max(node.size[0], 360), need[1]]);
  app.graph.setDirtyCanvas(true, true);
}

function openBrowser(node) {
  const query = el('input', {
    type: 'search',
    placeholder: 'Search H3 Image LoRAs, or paste a Civitai URL, AIR or version id',
  });
  const sort = el(
    'select',
    {},
    ...['Most Downloaded', 'Highest Rated', 'Newest'].map((s) => el('option', { textContent: s }))
  );
  const mature = el('input', { type: 'checkbox' });
  const msg = el('div', { className: 'h3m-msg' });
  const grid = el('div', { className: 'h3m-grid' });
  const more = el('button', { className: 'h3m-more', textContent: 'Load more', hidden: true });
  const close = el('button', { textContent: '✕', title: 'Close' });
  const modal = el(
    'div',
    { className: 'h3m' },
    el('div', { className: 'h3m-bar' }, query, sort, el('label', {}, mature, ' Mature'), close),
    msg,
    el('div', { className: 'h3m-body' }, grid, more)
  );
  const back = el('div', { className: 'h3m-back' }, modal);
  const shut = () => back.remove();
  close.onclick = shut;
  back.onpointerdown = (e) => e.target === back && shut();
  // Keep typing from reaching the canvas shortcuts.
  back.onkeydown = (e) => {
    e.stopPropagation();
    if (e.key === 'Escape') shut();
  };

  const say = (text, bad = false) => {
    msg.textContent = text;
    msg.classList.toggle('bad', bad);
  };

  const add = (entry) => {
    const rows = readRows(node);
    const first = entry.versions[0];
    if (rows.some((r) => entry.versions.some((v) => v.air === r.air)))
      return say(`${entry.name} is already added.`);
    rows.push({
      name: entry.name,
      strength: 1,
      on: true,
      versions: entry.versions,
      ...versionFields(first),
    });
    writeRows(node, rows);
    render(node);
    say(`Added ${entry.name}. Pick more, or close.`);
  };

  const card = (entry) => {
    const thumb = entry.versions[0].thumbnailUrl;
    const c = el(
      'button',
      { className: 'h3m-card', title: entry.name },
      thumb ? el('img', { src: thumb, loading: 'lazy' }) : el('div', { className: 'h3m-noimg' }),
      el('span', { textContent: entry.name }),
      el('small', {
        textContent: `${entry.creator} · ${entry.downloads.toLocaleString()} downloads`,
      })
    );
    // Search results can still hold LoRAs that Civitai won't generate with, so verify on click.
    c.onclick = async () => {
      say(`Checking ${entry.name}…`);
      try {
        await api('/civitai_h3/lora', { ref: entry.versions[0].air });
        add(entry);
      } catch (e) {
        say(e.message, true);
      }
    };
    return c;
  };

  let cursor = '';
  let run = 0;
  const load = async (append = false) => {
    const mine = ++run;
    const text = query.value.trim();
    if (!append) {
      grid.replaceChildren();
      cursor = '';
    }
    more.hidden = true;
    say('Loading…');
    try {
      const pasted = /^(\d+$|urn:|https?:\/\/)/.test(text);
      const data = pasted
        ? {
            items: [await api('/civitai_h3/lora', { ref: text, mature: mature.checked ? 1 : 0 })],
            nextCursor: '',
          }
        : await api('/civitai_h3/loras', {
            query: text,
            sort: sort.value,
            mature: mature.checked ? 1 : 0,
            cursor,
          });
      if (mine !== run) return;
      grid.append(...data.items.map(card));
      cursor = data.nextCursor;
      more.hidden = !cursor;
      say(grid.children.length ? '' : 'No H3 Image LoRAs found.');
    } catch (e) {
      if (mine === run) say(e.message, true);
    }
  };

  let timer;
  query.oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(() => load(), 400);
  };
  sort.onchange = mature.onchange = () => load();
  more.onclick = () => load(true);

  document.body.append(back);
  query.focus();
  load();
}

app.registerExtension({
  name: 'civitai.h3.loraSelector',
  setup() {
    document.head.append(el('style', { textContent: CSS }));
  },
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const r = created?.apply(this, arguments);
      const w = jsonWidget(this);
      w.type = 'hidden';
      w.hidden = true;
      w.computeSize = () => [0, -4];
      if (w.element) w.element.style.display = 'none';
      this.__h3l = el('div', { className: 'h3l' });
      const height = () => (readRows(this).length + 1) * ROW_H;
      const dom = this.addDOMWidget('h3_loras', 'h3_loras', this.__h3l, {
        serialize: false,
        getMinHeight: height,
        getMaxHeight: height,
      });
      dom.serialize = false;
      render(this);
      return r;
    };
    const configured = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const r = configured?.apply(this, arguments);
      render(this);
      return r;
    };
  },
});
