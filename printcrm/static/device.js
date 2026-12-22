import {
  $,
  $$,
  app,
  api,
  state,
  projectPath,
  siteOf,
  below,
  canHere,
  esc,
  titleBar,
  btn,
  option,
  on,
  dialog,
  input,
  check,
  today,
  modal,
  footer,
  bindForm,
  toast,
  run,
  stages,
  area,
  brand,
} from './ui.js'
import { checks } from './production.js'
import { planSvg } from './plan.js'

const supported = () => isSecureContext && 'serviceWorker' in navigator && 'indexedDB' in window
document.documentElement.dataset.theme = localStorage.theme || 'light'
let registration,
  installPrompt,
  syncing = false
window.addEventListener('beforeinstallprompt', (e) => {
  installPrompt = e
})
async function storage(method, key) {
  const db = await new Promise((resolve, reject) => {
    const req = indexedDB.open('printcrm-offline', 1)
    req.onupgradeneeded = () => req.result.createObjectStore('projects', { keyPath: 'id' })
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
  return new Promise((resolve, reject) => {
    const tx = db.transaction('projects', method === 'getAll' ? 'readonly' : 'readwrite')
    const store = tx.objectStore('projects')
    const r = key === undefined ? store[method]() : store[method](key)
    tx.oncomplete = () => {
      db.close()
      resolve(r.result)
    }
    tx.onabort = () => {
      db.close()
      reject(tx.error)
    }
  })
}
export async function clearDevice() {
  if (supported()) await storage('clear').catch(() => {})
}
async function copies() {
  if (!supported()) return []
  const result = []
  for (const copy of await storage('getAll')) {
    if (copy.expires < Date.now() || (state.me && copy.user !== state.me.id)) await storage('delete', copy.id)
    else result.push(copy)
  }
  return result
}
const pending = (c) => c.jobs.filter((j) => j.pending)
async function snapshot(p) {
  const sites = state.allSites.filter((s) => below(s.project_id, p.id)),
    ids = new Set(sites.map((s) => s.id))
  const jobs = []
  for (const brief of state.allJobs.filter((j) => ids.has(j.site_id))) {
    const j = await api('jobs/' + brief.id)
    delete j.files
    delete j.editions
    delete j.comments
    if (j.site_id !== brief.site_id) throw Error('Рисунок перемещён. Обновите страницу.')
    jobs.push({ ...j, editable: canHere('edit', siteOf(j).project_id) })
  }
  await storage('put', {
    id: p.id,
    name: projectPath(p.id),
    user: state.me.id,
    sites,
    jobs,
    expires: Date.now() + 12 * 3600 * 1000,
  })
}
export async function saveOffline(p) {
  if (!supported() || !registration)
    throw Error('Для офлайн-режима нужен HTTPS или localhost и поддержка Service Worker')
  if ((await copies()).some((c) => c.id === p.id && pending(c).length))
    throw Error('Сначала синхронизируйте изменения в разделе «Приложение»')
  if (
    !confirm(
      'Сохранить данные проекта на этом устройстве на 12 часов? Без сети любой с доступом к этому профилю браузера сможет читать копию. Используйте только личное устройство.',
    )
  )
    return
  await navigator.serviceWorker.ready
  await snapshot(p)
  toast('Проект сохранён без медиа')
}
async function sync(refresh) {
  if (syncing || !supported() || !navigator.onLine) return
  syncing = true
  try {
    let changed = false,
      conflict = false
    for (const copy of await copies()) {
      if (!state.projects.find((p) => p.id === copy.id)) {
        await storage('delete', copy.id)
        continue
      }
      for (const job of pending(copy)) {
        try {
          const { editable, pending, issue, ...data } = job
          await api('jobs/' + job.id, 'PUT', {
            ...data,
            manual: !!job.manual,
            printed: job.printed || '',
            planned: job.planned || '',
          })
          job.pending = false
          job.version++
          job.issue = ''
          changed = true
        } catch (e) {
          if (!e.status) throw e
          conflict = true
          job.issue = e.message
        }
        await storage('put', copy)
      }
    }
    if (changed) await refresh()
    if (conflict) toast('Не все изменения сохранены. Откройте раздел «Приложение».', true)
    else if (changed) toast('Офлайн-изменения отправлены')
  } finally {
    syncing = false
  }
}
export async function initDevice(refresh) {
  if (!supported()) return
  try {
    registration = await navigator.serviceWorker.register('/sw.js')
    const reconnect = run(() => sync(refresh))
    window.addEventListener('online', reconnect)
    window.addEventListener('offline', () => {
      toast('Нет сети. Открываю сохранённые проекты.')
      if (!modal.open) run(offlineStart)()
    })
    await reconnect()
  } catch (e) {
    toast('Устройство не поддерживает автономную работу', true)
  }
}
function edit(copy, j, redraw) {
  const site = copy.sites.find((s) => s.id === j.site_id)
  dialog(
    j.title,
    `<form><div class="pad stack"><h3>${esc(site.name)}</h3><p>${esc(site.address)} · ${esc(j.location)}</p><p>${j.width_mm} × ${j.height_mm} мм · ${area(j.area)}</p><p class="notes">${esc(j.description)}</p>${j.plan.length ? planSvg(j.plan) : ''}
 <fieldset class="stack" ${j.editable ? '' : 'disabled'}><label>Статус<select name="stage">${Object.entries(
   stages,
 )
   .map(([v, t]) => option(v, t, j.stage))
   .join('')}</select></label>
 ${input('Дата в плане', 'planned', j.planned || '', 'type="date"')}${input('Дата печати', 'printed', j.printed || today(), 'type="date"')}
 ${checks.map((v, i) => check('prep' + i, v, j.checklist[i])).join('')}</fieldset>
 <p class="red">${esc(j.issue)}</p></div>${j.editable ? footer('Сохранить локально') : ''}</form>`,
  )
  const f = $('#modal form').elements
  f.stage.onchange = () => {
    const done = f.stage.value === 'printed'
    f.printed.closest('label').hidden = !done
    f.printed.required = done
    f.planned.required = !done
  }
  f.stage.onchange()
  bindForm(async (d) => {
    if (!j.editable) return
    Object.assign(j, {
      stage: d.stage,
      planned: d.planned,
      printed: d.stage === 'printed' ? d.printed : '',
      checklist: checks.map((_, i) => !!d['prep' + i]),
      pending: true,
    })
    await storage('put', copy)
    modal.close()
    await redraw()
  })
}
async function list(container, redraw, online) {
  const projects = await copies()
  container.innerHTML =
    projects
      .map(
        (p) => `<section class="panel pad stack"><h2>${esc(p.name)}</h2>
 <small>До ${new Date(p.expires).toLocaleString('ru-RU')} · изменений в очереди ${pending(p).length}</small>
 ${p.jobs.map((j) => `<button class="jump" data-copy="${p.id}" data-off-job="${j.id}"><b>${esc(j.title)} · ${stages[j.stage]}</b><small>${esc(j.issue || j.location)} ${j.pending ? ' · ожидает отправки' : ''}</small></button>`).join('')}
 <div class="actions">${online ? btn('reloadCopy' + p.id, 'download', 'Обновить копию') : ''}${btn('forget' + p.id, 'delete', 'Удалить копию')}</div></section>`,
      )
      .join('') || '<p>Сохранённых проектов нет</p>'
  for (const p of projects) {
    on('#forget' + p.id, async () => {
      if (confirm('Удалить локальную копию и её неотправленные изменения?')) {
        await storage('delete', p.id)
        await redraw()
      }
    })
    on('#reloadCopy' + p.id, async () => {
      if (!pending(p).length || confirm('Заменить копию с неотправленными изменениями серверной версией?')) {
        await snapshot(p)
        await redraw()
      }
    })
  }
  for (const b of $$('[data-copy]', container))
    b.onclick = () => {
      const p = projects.find((c) => c.id === +b.dataset.copy)
      edit(
        p,
        p.jobs.find((j) => j.id === +b.dataset.offJob),
        redraw,
      )
    }
}
export async function offlineStart() {
  if (!supported() || !(await copies()).length) return false
  app.innerHTML = `<main class="offline stack">${brand}<h1>Без подключения</h1><p>При восстановлении соединения синхронизируем статус, даты и подготовку.</p>${btn('retryConnection', '', 'Подключиться')}<div class="stack" id="copies"></div></main>`
  const redraw = () => list($('#copies'), redraw, false)
  await redraw()
  on('#retryConnection', () => location.reload())
  window.ononline = () => location.reload()
  return true
}
export async function devicePage(refresh) {
  $('#main').innerHTML =
    titleBar('Приложение', 'Настройки этого устройства') +
    `<div class="stack"><section class="panel pad stack">
 <label>Тема<select id="theme">${option('light', 'Светлая', localStorage.theme)}${option('dark', 'Тёмная', localStorage.theme)}</select></label>
 <h2>Установка на телефон</h2><p>${registration ? 'Android · В меню браузера выберите «Установить приложение». На iPhone откройте «Поделиться» в Safari и нажмите «На экран Домой».' : 'Для установки и автономной работы откройте PrintCRM по HTTPS или на localhost.'}</p>
 ${installPrompt ? btn('installPwa', '', 'Установить') : ''}
 <h2>Офлайн-проекты</h2><p>Откройте нужный проект в журнале и нажмите «Сохранить офлайн». Карточки и схемы без вложений сохраняются на 12 часов. При выходе из аккаунта копии и несинхронизированные изменения удалятся.</p>
 ${registration ? btn('syncNow', 'cloud', 'Синхронизировать') : ''}</section><div id="copies" class="stack"></div></div>`
  $('#theme').onchange = (e) => (document.documentElement.dataset.theme = localStorage.theme = e.target.value)
  on('#installPwa', async () => {
    await installPrompt.prompt()
    installPrompt = null
  })
  on('#syncNow', async () => {
    await sync(refresh)
    await devicePage(refresh)
  })
  await list($('#copies'), () => devicePage(refresh), true)
}
