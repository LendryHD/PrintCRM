import { adminMenu, sections, branding, yandex } from './admin.js'
import { documentSettings } from './documents.js'
import { crmName } from './ui.js'
import { dashboard, calendar, inventory, collection } from './operations.js'
import { viewPost } from './posts.js'
import { toolsFor } from './production.js'
import { documents } from './documents.js'
import { initDevice, devicePage, saveOffline, offlineStart } from './device.js'
import { building } from './building.js'
import {
  $,
  $$,
  api,
  app,
  area,
  badge,
  brand,
  btn,
  can,
  canHere,
  below,
  projectPath,
  projectBy,
  fileUrl,
  date,
  esc,
  icon,
  input,
  num,
  on,
  option,
  roles,
  run,
  siteOf,
  small,
  state,
  titleBar,
  toast,
  today,
} from './ui.js'
import { gate, yandexCode, login, logout, profile, storage, users } from './accounts.js'
import { projectPage, projectSharing } from './projects.js'
import { postsPage, publicPost } from './posts.js'
import { address, detail, dimensions, jobForm, siteForm } from './jobs.js'
import { exportDialog, pageActions, excelSettings } from './export.js'

const pages = {
  dashboard: ['grid', 'Обзор'],
  calendar: ['date', 'Календарь'],
  inventory: ['list', 'Склад'],
  documents: ['note', 'PDF-документы'],
  collection: ['folder', 'Избранное и корзина'],
  device: ['shield', 'Приложение'],
  jobs: ['jobs', 'Рисунки'],
  sites: ['sites', 'Объекты'],
  projects: ['folder', 'Проекты'],
  notes: ['note', 'Заметки'],
  manuals: ['book', 'Мануалы'],
  admin: ['shield', 'Администрирование системы'],
  ...sections,
}
function shell() {
  const m = state.me
  const nav = (k) => `<button data-page="${k}">${icon(pages[k][0], 20)}${pages[k][1]}</button>`
  app.innerHTML = `<div class="top">${small('menu', 'menu', 'Открыть меню')}${brand}${small('account', 'user', 'Профиль')}</div>
    <div id="shade"></div>
    <aside>${brand}<nav><div class="group">Рабочее пространство</div>${nav('dashboard')}${nav('jobs')}${nav('sites')}${nav('projects')}${nav('calendar')}${nav('inventory')}${nav('documents')}${nav('collection')}${nav('device')}<div class="group">Публикации</div>${nav('notes')}${nav('manuals')}
    </nav>${can('admin') ? nav('admin') : ''}
    <div class="account"><button id="profile"><span class="avatar">${esc(m.name[0].toUpperCase())}</span>
    <span class="grow"><b>${esc(m.name)}</b><small>${roles[m.role]}</small></span></button>${small('logout', 'exit', 'Выйти')}</div></aside>
    <section hidden id="adminMenu"></section><main id="main"></main><div class="bottom">${nav('jobs')}${nav('sites')}${nav('projects')}${nav('calendar')}${small('more', 'menu', 'Ещё')}</div>`
  on('#more', () => app.classList.add('open'))
  on('#menu', () => app.classList.add('open'))
  on('#shade', () => app.classList.remove('open'))
  on('#profile', profile)
  on('#account', profile)
  on('#logout', logout)
  $$('[data-page]').forEach(
    (b) =>
      (b.onclick = run(async () => {
        if (['jobs', 'projects', 'sites'].includes(b.dataset.page)) clearFilters()
        if (b.dataset.page === 'projects') state.project = ''
        await navigate(b.dataset.page)
      })),
  )
}
async function navigate(page) {
  if (page === 'admin') page = 'branding'
  const isAdmin = Object.hasOwn(sections, page)
  if (isAdmin && !can('admin')) throw Error('Недостаточно прав')
  adminMenu(page, navigate)
  window.scrollTo(0, 0)
  state.page = page
  app.classList.remove('open')
  $$('[data-page]').forEach((b) =>
    b.classList.toggle('active', b.dataset.page === (isAdmin ? 'admin' : page)),
  )
  document.title = pages[page][1] + ' · ' + crmName
  $('#main').innerHTML = '<div class="loading">Загрузка…</div>'
  if (page === 'notes' || page === 'manuals') return postsPage()
  if (page === 'branding') return branding()
  if (page === 'yandex') return yandex()
  if (page === 'pdfSettings') return documentSettings()
  if (page === 'users') return users()
  if (page === 'storage') return storage()
  if (page === 'excel') return excelSettings()
  await refresh()
}
async function refresh() {
  const [board, access, favorites] = await Promise.all([api('board'), api('projects'), api('favorites')])
  state.favorites = favorites
  Object.assign(state, access, { allJobs: board.jobs, allSites: board.sites })
  const notice = $('[data-page=projects]')
  if (notice)
    notice.innerHTML =
      icon('folder', 20) +
      'Проекты' +
      (state.invites.length ? `<span class="inviteCount">${state.invites.length}</span>` : '')
  if (state.project && state.project !== 'common' && !projectBy(state.project)) state.project = ''
  if (state.page === 'dashboard') return dashboard(openRecord)
  if (state.page === 'calendar') return calendar(openRecord)
  if (state.page === 'inventory') return inventory()
  if (state.page === 'documents') return documents()
  if (state.page === 'collection') return collection(openRecord, refresh)
  if (state.page === 'device') return devicePage(refresh)
  renderScope()
}
async function openRecord(route) {
  const parts = /^(jobs|sites|projects|posts)-(\d+)$/.exec(route)
  if (!parts) return
  const [, kind, n] = parts,
    id = +n
  if (kind === 'jobs') return detail(id, refresh)
  if (kind === 'posts') return viewPost(id)
  if (kind === 'sites') {
    const site = state.allSites.find((s) => s.id === id)
    if (!site) throw Error('Объект недоступен')
    return building(site, refresh)
  }
  if (!projectBy(id)) throw Error('Проект недоступен')
  clearFilters()
  state.project = id
  await navigate('jobs')
}
function renderScope() {
  state.sites = state.allSites.filter((s) => below(s.project_id, state.project))
  const ids = new Set(state.sites.map((s) => s.id))
  state.jobs = state.allJobs.filter((j) => ids.has(j.site_id))
  if (state.site && !ids.has(Number(state.site))) state.site = ''
  if (state.page === 'projects')
    return projectPage(refresh, async (id) => {
      clearFilters()
      state.project = id
      await navigate('jobs')
    })
  if (state.page === 'sites') renderSites()
  if (state.page === 'jobs') renderBoard()
}
function clearFilters() {
  Object.assign(state, { query: '', site: '', filter: 'all', from: '', until: '' })
}
function writable(permission) {
  return canHere(permission, projectBy(state.project)?.id)
}
function projectBar() {
  if (!state.projects.length) return ''
  const p = projectBy(state.project)
  const opts = state.share
    ? ''
    : option('', 'Все проекты и общий журнал', state.project) +
      option('common', 'Общий журнал', state.project)
  return `<section class="projectBar panel"><div class="scopeLine">${icon('folder', 21)}
    <select id="scope" aria-label="Проект">${opts}${state.projects.map((row) => option(row.id, projectPath(row.id), state.project)).join('')}</select>
    ${p?.role === 'owner' ? btn('manageAccess', 'users', 'Доступ') : p?.role === 'viewer' ? '<span class="badge mute">Просмотр</span>' : ''}
    ${state.share ? btn('guestToggle', state.page === 'sites' ? 'jobs' : 'sites', state.page === 'sites' ? 'Рисунки' : 'Объекты') : ''}
    </div>${p && !state.share ? `<div class="actions projectFiles"><a href="/api/projects/${p.id}/archive" download>↓ Все файлы · ZIP</a>${btn('offlineProject', 'download', 'Сохранить офлайн')}${btn('projectMenu', 'folder', 'Ещё')}</div><div id="projectTools" hidden></div>` : ''}${p?.description ? `<p class="notes">${esc(p.description)}</p>` : ''}</section>`
}
function bindScope() {
  const el = $('#scope')
  if (el)
    el.onchange = () => {
      state.project = el.value
      clearFilters()
      renderScope()
    }
  on('#offlineProject', () => saveOffline(projectBy(state.project)))
  on('#projectMenu', () => {
    const el = $('#projectTools')
    el.hidden = !el.hidden
    toolsFor('#projectTools', 'projects', +state.project)
  })
  on('#manageAccess', () => projectSharing(projectBy(state.project), refresh))
  on('#guestToggle', () => {
    clearFilters()
    state.page = state.page === 'sites' ? 'jobs' : 'sites'
    renderScope()
  })
}
function empty(kind, filtered = false) {
  const job = kind === 'jobs'
  return `<section class="empty">
    ${filtered ? icon('search', 42) : '<img width="220" src="/static/wall.svg" alt="">'}
    <h2>${filtered ? 'Ничего не найдено' : !writable('edit') ? 'Пока пусто' : job ? 'Добавьте первый рисунок' : 'Добавьте первый объект'}</h2>
    <p>${filtered ? 'Попробуйте изменить условия поиска.' : !writable('edit') ? 'Здесь пока нет записей.' : job ? 'Укажите объект, размеры макета и дату печати.' : 'Объедините рисунки по адресу или зданию.'}</p>
    ${filtered ? btn('reset', '', 'Сбросить фильтры') : writable('edit') ? btn('start', 'plus', job ? 'Новый рисунок' : 'Новый объект', 'primary') : ''}</section>`
}
const total = (jobs) => jobs.reduce((a, j) => a + j.area, 0)
function stats() {
  const printed = state.jobs.filter((j) => j.printed),
    planned = state.jobs.filter((j) => !j.printed)
  const metric = (symbol, label, value, tone, note = '') =>
    `<div class="metric"><span class="tile ${tone}">${icon(symbol, 22)}</span><div><small>${label}</small><strong>${value}</strong>${note ? `<small>${note}</small>` : ''}</div></div>`
  return `<section class="panel metrics">${metric('jobs', 'Всего рисунков', num(state.jobs.length), 'blue')}
    ${metric('date', 'В плане', num(planned.length), 'gold', area(total(planned)))}
    ${metric('done', 'Напечатано', num(printed.length), 'green', area(total(printed)))}
    ${metric('area', 'Общая площадь', area(total(state.jobs)), 'purple')}</section>`
}
function renderBoard() {
  const add = writable('edit') ? btn('add', 'plus', 'Новый рисунок', 'primary') : ''
  const filtered = state.from || state.until
  $('#main').innerHTML =
    titleBar(
      state.share ? esc(projectBy(state.project)?.name) : 'Рисунки',
      state.share ? 'Рисунки · Только просмотр' : 'План печати и выполненные работы',
      pageActions(add),
    ) +
    projectBar() +
    stats() +
    `<section class="controls"><div class="tabs">${[
      ['all', 'Все'],
      ['planned', 'В плане'],
      ['printed', 'Напечатано'],
    ]
      .map(
        ([k, t]) => `<button data-filter="${k}" class="${state.filter === k ? 'active' : ''}">${t}</button>`,
      )
      .join('')}</div>
    <div class="search">${icon('search')}<input type="search" aria-label="Поиск рисунков" placeholder="Поиск рисунков" value="${esc(state.query)}" id="search"></div>
    <select aria-label="Объект" id="siteFilter">${option('', 'Все объекты', state.site)}${state.sites.map((s) => option(s.id, s.name, state.site)).join('')}</select>
    ${small('filters', 'filter', 'Период печати')}
    <div class="views">${small('grid', 'grid', 'Карточки')}${small('list', 'list', 'Список')}</div></section>
    <div class="period panel" ${filtered ? '' : 'hidden'}>${input('С', 'from', state.from, 'type="date"')}${input('По', 'until', state.until, 'type="date"')}
    ${btn('resetPeriod', '', 'Сбросить')}</div><div id="results"></div>`
  bindScope()
  on('#add', () => jobForm({}, refresh))
  $('#search').oninput = (e) => {
    state.query = e.target.value
    renderResults()
  }
  $('#siteFilter').onchange = (e) => {
    state.site = e.target.value
    renderResults()
  }
  $$('[data-filter]').forEach(
    (b) =>
      (b.onclick = () => {
        state.filter = b.dataset.filter
        $$('[data-filter]').forEach((t) => t.classList.toggle('active', b === t))
        renderResults()
      }),
  )
  on('#filters', () => {
    $('.period').hidden = !$('.period').hidden
  })
  $$('.period input').forEach(
    (el) =>
      (el.onchange = () => {
        state[el.name] = el.value
        renderResults()
      }),
  )
  on('#resetPeriod', () => {
    state.from = state.until = ''
    renderBoard()
  })
  for (const view of ['grid', 'list'])
    on('#' + view, () => {
      state.view = localStorage.view = view
      renderResults()
    })
  renderResults()
}
function renderResults() {
  const q = state.query.toLowerCase().trim()
  const jobs = state.jobs.filter((j) => {
    const s = siteOf(j),
      d = j.printed || j.planned
    return (
      (state.filter === 'all' || (j.printed ? 'printed' : 'planned') === state.filter) &&
      (!state.site || j.site_id === +state.site) &&
      (!state.from || d >= state.from) &&
      (!state.until || d <= state.until) &&
      [j.title, j.description, j.location, s.name, s.address].join(' ').toLowerCase().includes(q)
    )
  })
  on('#export', () => exportDialog(jobs))
  for (const view of ['grid', 'list']) $('#' + view).classList.toggle('active', state.view === view)
  const filtered = state.query || state.filter !== 'all' || state.site || state.from || state.until
  $('#filters').classList.toggle('active', !!(state.from || state.until))
  $('#results').innerHTML = jobs.length
    ? (filtered
        ? `<div class="line resultCount"><span>Найдено: ${jobs.length} · ${area(total(jobs))}</span>${btn('reset', 'close', 'Сбросить', 'ghost')}</div>`
        : '') + `<section class="gallery ${state.view}">${jobs.map(card).join('')}</section>`
    : empty('jobs', filtered)
  on('#reset', () => {
    clearFilters()
    renderBoard()
  })
  on('#start', () => jobForm({}, refresh))
  $$('[data-job]').forEach((b) => (b.onclick = run(() => detail(b.dataset.job, refresh))))
}
function card(j) {
  const s = siteOf(j)
  const location = [s.name, j.location].filter(Boolean).join(' · ')
  const late = !j.printed && j.planned < today()
  return `<button class="job panel" data-job="${j.id}"><span class="thumb tone${j.id % 4}">
    ${
      j.preview
        ? `<img loading="lazy" src="${fileUrl(j.preview)}?preview=1" alt="">`
        : `<span class="placeholder">${icon(j.has_plan ? 'plan' : 'jobs', 34)}<small>${j.has_plan ? 'Есть схема' : 'Без превью'}</small></span>`
    }</span>
    ${badge(j)}
    <span class="jobTitle"><b>${esc(j.title)}</b><small title="${esc(location)}">${icon('pin', 15)}<span>${esc(location)}</span></small></span>
    <span class="jobDim">${dimensions(j)}<b>${area(j.area)}</b></span>
    <span class="jobFoot"><span class="${late ? 'red' : ''}">${icon('date', 16)}${date(j.printed || j.planned)}</span>
    <span class="spacer"></span>${j.has_plan ? icon('plan', 17) : ''}${state.share && !state.attachments ? '' : icon('attach', 16) + j.file_count}</span></button>`
}
function renderSites() {
  $('#main').innerHTML =
    titleBar(
      'Объекты',
      'Здания и адреса печати',
      pageActions(writable('edit') ? btn('addSite', 'plus', 'Новый объект', 'primary') : ''),
    ) +
    projectBar() +
    (state.sites.length
      ? `<section class="gallery grid">${state.sites
          .map((s) => {
            const jobs = state.jobs.filter((j) => j.site_id === s.id)
            return `<article class="panel site"><div class="line"><span class="tile blue">${icon('sites', 24)}</span>
      ${canHere('edit', s.project_id) ? small('site' + s.id, 'edit', 'Изменить объект') : canHere('delete', s.project_id) ? small('deleteSite' + s.id, 'delete', 'Удалить объект') : ''}</div>
      <h2>${esc(s.name)}</h2><small>${esc(projectPath(s.project_id))}</small>${address(s)}<p class="notes">${esc(s.description)}</p>
      <div class="siteStats"><b>${jobs.length} рис. · ${area(total(jobs))}</b><small>В плане: ${jobs.filter((j) => !j.printed).length}</small></div>
      ${state.share ? '' : btn('building' + s.id, 'plan', 'План здания · 2D / 3D')}
      <button data-site="${s.id}">Рисунки объекта ${icon('next')}</button></article>`
          })
          .join('')}</section>`
      : empty('sites'))
  bindScope()
  on('#export', () => exportDialog())
  for (const el of ['#addSite', '#start']) on(el, () => siteForm({}, refresh))
  state.sites.forEach((s) => on('#building' + s.id, () => building(s, refresh)))
  state.sites.forEach((s) => on('#site' + s.id, () => siteForm(s, refresh)))
  state.sites.forEach((s) =>
    on('#deleteSite' + s.id, async () => {
      if (!confirm('Удалить объект «' + s.name + '»?')) return
      await api('sites/' + s.id, 'DELETE', { version: s.version })
      await refresh()
    }),
  )
  $$('[data-site]').forEach(
    (b) =>
      (b.onclick = run(() => {
        clearFilters()
        state.site = b.dataset.site
        if (state.share) {
          state.page = 'jobs'
          return renderScope()
        }
        return navigate('jobs')
      })),
  )
}
async function boot() {
  if (state.share) {
    let data
    try {
      data = await api('data')
    } catch (e) {
      if (e.status !== 401) throw e
      app.innerHTML = `<main class="loading"><form class="stack panel pad">${brand}<h2>Защищённая ссылка</h2><label>Пароль<input type="password" required autocomplete="current-password"></label><button class="primary" type="submit">Открыть</button></form></main>`
      return on(
        'form',
        async () => {
          await api('unlock', 'POST', { password: $('form input').value })
          await boot()
        },
        'submit',
      )
    }
    state.readonlyFiles = !data.download
    if (data.post) return publicPost(data.post)
    Object.assign(state, {
      allJobs: data.jobs,
      allSites: data.sites,
      projects: data.projects,
      project: data.root,
      attachments: data.attachments,
    })
    document.title = projectBy(data.root).name + ' · ' + crmName
    app.innerHTML = `<div class="guestHeader">${brand}<span>${icon('eye')} Только просмотр</span></div><main id="main" class="guest"></main>`
    return renderScope()
  }
  const query = new URLSearchParams(location.search)
  const status = query.get('yandex'),
    admin = query.get('admin')
  if (status || admin) history.replaceState(null, '', '/' + location.hash)
  if (status === 'totp') return yandexCode()
  const messages = new Map([
    ['failed', 'Не удалось получить подтверждение Яндекс ID. Повторите попытку.'],
    ['expired', 'Срок подтверждения истёк. Повторите попытку.'],
    ['cancelled', 'Вход через Яндекс отменён.'],
    ['taken', 'Этот Яндекс ID уже привязан к другой записи.'],
    ['unknown', 'Войдите по паролю и привяжите Яндекс ID в своём профиле.'],
    ['linked', 'Яндекс ID привязан.'],
  ])
  try {
    state.me = await api('me')
  } catch (e) {
    if (e.status === 401) return login(messages.get(status))
    if (!e.status && (await offlineStart())) return
    throw e
  }
  if (gate()) return
  shell()
  const saved = can('admin') && Object.hasOwn(sections, admin)
  await navigate('jobs')
  if (saved) await navigate(admin)
  if (saved) toast('Настройки сохранены')
  if (messages.has(status)) toast(messages.get(status), status !== 'linked')
  await initDevice(refresh)
  if (location.hash) await run(() => openRecord(location.hash.slice(1)))()
  window.onhashchange = run(() => openRecord(location.hash.slice(1)))
}
boot().catch((err) => {
  app.innerHTML = `<div class="loading">${esc(err.message)} ${btn('reload', '', 'Повторить')}</div>`
  on('#reload', () => location.reload())
})
