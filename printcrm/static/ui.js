export const $ = (sel, scope = document) => scope.querySelector(sel)
export const $$ = (sel, scope = document) => [...scope.querySelectorAll(sel)]
export const app = $('#app'),
  modal = $('#modal')
export const state = {
  me: null,
  projects: [],
  project: '',
  invites: [],
  allSites: [],
  allJobs: [],
  share: /^\/s\/[\w-]{43}$/.test(location.pathname) ? location.pathname : '',

  jobs: [],
  sites: [],
  page: 'jobs',
  filter: 'all',
  site: '',
  query: '',
  from: '',
  until: '',
  view: localStorage.view === 'list' ? 'list' : 'grid',
}
export const can = (p) => !!state.me?.permissions.includes(p)
export const esc = (v) =>
  String(v ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  )
export const roles = {
  admin: 'Администратор',
  manager: 'Менеджер',
  operator: 'Оператор',
  viewer: 'Наблюдатель',
}
export const rights = { edit: 'Создание и правка', upload: 'Загрузка файлов', delete: 'Удаление' }
export const crmName = document.documentElement.dataset.crm || 'PrintCRM'
export const logoURL = '/logo.png?v=' + document.documentElement.dataset.logo
export const yandexEnabled = document.documentElement.dataset.yandex === location.origin
export const brand = `<div class="brand" title="${esc(crmName)}"><img width="38" height="38" src="${logoURL}" alt=""><span>${esc(crmName)}</span></div>`
export const num = (n) => Number(n).toLocaleString('ru-RU', { maximumFractionDigits: 6 })
export const size = (n) =>
  n >= 1048576 ? num(+(n / 1048576).toFixed(2)) + ' МБ' : Math.ceil(n / 1024) + ' КБ'
export const date = (d) =>
  d
    ? new Date(d + 'T12:00:00')
        .toLocaleDateString('ru-RU', { day: 'numeric', month: 'short', year: 'numeric' })
        .replace(' г.', '')
    : '—'
export const today = () => {
  const d = new Date()
  return new Date(+d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10)
}
export const area = (n) => num(n) + ' м²'
export const siteOf = (j) => state.allSites.find((s) => s.id === j.site_id) || {}
export const stages = {
  planned: 'В плане',
  approval: 'Согласование',
  progress: 'В работе',
  printed: 'Напечатано',
  reprint: 'Перепечатка',
}
export const colors = {
  planned: '#c9820c',
  approval: '#8653cf',
  progress: '#2168dc',
  printed: '#13855f',
  reprint: '#cc3642',
}
export const badge = (j) => `<span class="badge stage-${j.stage}">${stages[j.stage] || 'В плане'}</span>`
export const fileUrl = (id) => (state.share || '/api') + '/files/' + id
export const projectBy = (id) => state.projects.find((p) => p.id === Number(id))
export const canHere = (permission, id) =>
  can(permission) && (!id || ['editor', 'owner'].includes(projectBy(id)?.role))
export const hasOwnerAccess = (id) => !id || projectBy(id)?.role === 'owner'
export function projectPath(id) {
  const chain = []
  let p = projectBy(id)
  while (p) {
    chain.unshift(p.name)
    p = projectBy(p.parent_id)
  }
  return chain.join(' / ') || 'Общий журнал'
}
export function below(id, root) {
  if (!root) return true
  if (root === 'common') return !id
  for (let p = projectBy(id); p; p = projectBy(p.parent_id)) if (p.id === Number(root)) return true
  return false
}
export const projectChoices = (id, filter = () => true, label = 'Общий журнал') =>
  option('', label, id || '') +
  state.projects
    .filter(filter)
    .map((p) => option(p.id, projectPath(p.id), id))
    .join('')
export const stamp = (ts) =>
  new Date(ts * 1000).toLocaleDateString('ru-RU', { year: 'numeric', month: 'long', day: 'numeric' })
const paths = {
  folder: 'M3 7V5a1 1 0 0 1 1-1h5l3 3h8a1 1 0 0 1 1 1v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM3 10h18',
  book: 'M12 6C8 3 4 4 2 5v14c3-1 6-1 10 1 4-2 7-2 10-1V5c-2-1-6-2-10 1v14',
  note: 'M5 3h14a1 1 0 0 1 1 1v11l-6 6H5a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1ZM14 21v-6h6M8 8h8M8 12h5',
  link: 'm9 15 6-6m-5-3 2-2a5.6 5.6 0 0 1 8 8l-2 2M6 10l-2 2a5.6 5.6 0 0 0 8 8l2-2',
  copy: 'M9 8h12v13H9zM15 5V3H3v12h3',
  excel: 'M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2ZM3 9h18M3 15h18M10 9v12',
  up: 'M5 12l7-7 7 7M12 5v14',
  down: 'M5 12l7 7 7-7M12 19V5',
  video: 'M3 5h13v14H3zM16 10l6-3v10l-6-3M8 10l3 2-3 2z',
  eye: 'M2 12Q12 -3 22 12 12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  quote: 'M10 5C5 6 3 11 3 18h7v-7H6m15-6c-5 1-7 6-7 13h7v-7h-4',
  lock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3',

  jobs: 'M3 5Q3 3 5 3H19Q21 3 21 5V19Q21 21 19 21H5Q3 21 3 19Z M3 17l5-5 4 4 4-5 5 5 M10 8a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0',
  sites: 'M3 21h18M5 21V4a1 1 0 0 1 1-1h9v18m0-14h5v14M8 7h3m-3 4h3m-3 4h3m-2 6v-3h2v3',
  users:
    'M15 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2M12.5 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0M16 3.5a4 4 0 0 1 0 7.3M18 14a5 5 0 0 1 4 5v2',
  user: 'M20 21a8 7 0 0 0-16 0M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  cloud: 'M6 18a4.5 4.5 0 1 1 0-9 6.5 6.5 0 0 1 12.8 1.5 3.8 3.8 0 1 1 0 7.5Z',
  exit: 'M10 4H4v16h6M9 12h12m-5-5 5 5-5 5',
  plus: 'M5 12h14M12 5v14',
  close: 'm6 6 12 12M6 18 18 6',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6',
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  list: 'M3 5h2m4 0h12M3 12h2m4 0h12M3 19h2m4 0h12',
  menu: 'M3 6h18M3 12h18M3 18h18',
  next: 'm9 6 6 6-6 6',
  pin: 'M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0ZM15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  date: 'M4 5h16a1 1 0 0 1 1 1v14H3V6a1 1 0 0 1 1-1M3 10h18M7 3v4m10-4v4M7 14h3m4 0h3m-10 3h3',
  check: 'm5 12 4 4L19 6',
  done: 'M21 12a9 9 0 1 1-9-9 9 9 0 0 1 9 9M8 12l3 3 5-6',
  area: 'M4 9V4h5M15 4h5v5M4 15v5h5m6 0h5v-5M4 20 20 4',
  attach: 'm20 11-8.5 8.5A5.3 5.3 0 0 1 4 12l9-9a3.7 3.7 0 0 1 5.2 5.2l-9 9a2 2 0 0 1-2.8-2.8L15 6',
  plan: 'M3 4h18v16H3zM11 4v6m0 5v5m0-7h4m4 0h2',
  edit: 'M4 16 16 4a2.8 2.8 0 0 1 4 4L8 20l-5 1ZM14 6l4 4',
  delete: 'M3 6h18M6 6l1 15h10l1-15M9 6V3h6v3m-5 4v7m4-7v7',
  upload: 'M4 16v4h16v-4M12 3v13M7 8l5-5 5 5',
  download: 'M4 16v4h16v-4M12 3v13M7 11l5 5 5-5',
  room: 'M3 5h18v14H3z',
  select: 'M4 3l15 9-7 1-3 7zM13 13l6 7',
  door: 'M2 19h4V5m14 14h2M6 5a14 14 0 0 1 14 14',
  window: 'M3 4h18v16H3zM12 4v16M3 10h18',
  opening: 'M2 12h5m0-5v10M22 12h-5m0-5v10',
  stairs: 'M2 19h5v-5h5V9h5V4h5M3 10l6-6H4m5 0v5',
  column: 'M4 4h16v16H4zM5 11l6-6m-6 13L18 5m-6 14 7-7',
  arrow: 'M4 20 20 4H9m11 0v11',
  keyboard: 'M2 5h20v14H2zM6 9h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M6 12h.1m3.9 0h.1m3.9 0h.1m3.9 0h.1M8 15h8',
  reverse: 'M3 8h18l-4-4M21 16H3l4 4',
  flip: 'M12 3v18M8 5 2 17h6zM16 5l6 12h-6z',
  wall: 'M4 20 20 4M4 15v5h5M15 4h5v5',
  label: 'M4 8V5h16v3M12 5v15M8 20h8',
  undo: 'M4 10h10a5 5 0 0 1 0 10h-4M4 10l5-5M4 10l5 5',
  redo: 'M20 10H10a5 5 0 0 0 0 10h4M20 10l-5-5M20 10l-5 5',
  erase: 'm3 14 11-11 7 7-10 10H9ZM9 8l7 7m-6 5h11',
  filter: 'M3 7h5m4 0h9M3 17h9m4 0h5M8 5h4v4H8zM12 15h4v4h-4z',
  shield: 'm12 2 8 3v7c0 5-8 10-8 10S4 17 4 12V5zM8 12l3 3 5-6',
}
export const icon = (name, w = 19) =>
  `<svg class="icon" aria-hidden="true" width="${w}" height="${w}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`
export const btn = (id, name, title, cls = '') =>
  `<button type="button" class="${cls}" id="${id}">${name ? icon(name) : ''}${title}</button>`
export const small = (id, name, title) =>
  `<button type="button" id="${id}" class="square" title="${title}" aria-label="${title}">${icon(name)}</button>`
export const submit = (text) => `<button type="submit" class="primary">${text}</button>`
export const input = (label, name, value = '', attr = '') =>
  `<label>${label}<input name="${name}" value="${esc(value)}" ${attr}></label>`
export const pass = (
  label = 'Пароль',
  name = 'password',
  extra = 'required autocomplete="current-password"',
) => input(label, name, '', `type="password" maxlength="256" ${extra}`)
export const codeInput = () =>
  input(
    'Код из приложения',
    'code',
    '',
    'inputmode="numeric" pattern="[0-9]{6}" maxlength="6" required autocomplete="one-time-code" placeholder="000000"',
  )
export const check = (name, label, on) =>
  `<label class="check"><input type="checkbox" name="${name}" ${on ? 'checked' : ''}>${label}</label>`
export const option = (v, text, selected) =>
  `<option value="${esc(v)}" ${String(v) === String(selected) ? 'selected' : ''}>${esc(text)}</option>`
export const values = (f) => Object.fromEntries(new FormData(f))
export function toast(message, error = false) {
  const node = document.createElement('div')
  node.className = error ? 'error' : 'success'
  node.textContent = message
  const root = $('#editor').open ? $('#editor') : modal.open ? modal : document.body
  let tray = $(':scope > .notices', root)
  if (!tray) {
    tray = document.createElement('div')
    tray.className = 'notices'
    tray.setAttribute('role', 'status')
    root.append(tray)
  }
  tray.replaceChildren(node)
  setTimeout(() => node.remove(), error ? 8000 : 2000)
}
export async function api(url, method = 'GET', data) {
  const r = await fetch((state.share || '/api') + '/' + url, {
    method,
    headers: { 'X-PrintCRM': '1', 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  const result = await r.json().catch(() => ({ error: 'Не удалось получить ответ сервера' }))
  if (r.status === 401 && state.me) location.reload()
  if (!r.ok) throw Object.assign(new Error(result.error || 'Ошибка запроса'), { status: r.status })
  return result
}
export function run(fn) {
  return async (e) => {
    e?.preventDefault()
    const el = e?.currentTarget
    const button = el?.matches('form') ? $('button[type=submit]', el) : el?.matches('button') ? el : null
    if (button) button.disabled = true
    try {
      await fn(e)
    } catch (err) {
      toast(err.message, true)
    } finally {
      if (button) button.disabled = false
    }
  }
}
export function on(sel, fn, ev = 'click', scope = document) {
  const el = $(sel, scope)
  if (el) el['on' + ev] = run(fn)
}
export function dialog(title, content, wide = false) {
  modal.className = wide ? 'wide' : ''
  modal.innerHTML = `<header><h2>${esc(title)}</h2>${small('close', 'close', 'Закрыть')}</header>${content}`
  modal.oncancel = null
  modal.onpaste = null
  modal.scrollTop = 0
  if (!modal.open) modal.showModal()
  on('#close', () => modal.close())
}
export const footer = (text = 'Сохранить', before = '') =>
  `<footer>${before}<span class="spacer"></span>${btn('cancel', '', 'Отмена')}${submit(text)}</footer>`
export function bindForm(fn, sel = '#modal form') {
  on('#cancel', () => modal.close())
  on(
    sel,
    async (e) => {
      const f = e.currentTarget
      await fn(values(f), f)
    },
    'submit',
  )
}
export const titleBar = (title, desc, action = '') =>
  `<div class="pageTitle"><div><h1>${title}</h1><p>${desc}</p></div>${action}</div>`
