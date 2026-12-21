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
import { gate, login, logout, profile, storage, users } from './accounts.js'
import { address, detail, dimensions, jobForm, siteForm } from './jobs.js'

const pages = {
  jobs: ['jobs', 'Рисунки'],
  sites: ['sites', 'Объекты'],
  users: ['users', 'Пользователи'],
  storage: ['cloud', 'Хранилище'],
}
function shell() {
  const m = state.me
  const nav = (k) => `<button data-page="${k}">${icon(pages[k][0], 20)}${pages[k][1]}</button>`
  app.innerHTML = `<div class="top">${small('menu', 'menu', 'Открыть меню')}${brand}${small('account', 'user', 'Профиль')}</div>
    <div id="shade"></div>
    <aside>${brand}<nav><div class="group">Рабочее пространство</div>${nav('jobs')}${nav('sites')}
    ${can('admin') ? `<div class="group">Управление</div>${nav('users')}${nav('storage')}` : ''}</nav>
    <div class="account"><button id="profile"><span class="avatar">${esc(m.name[0].toUpperCase())}</span>
    <span class="grow"><b>${esc(m.name)}</b><small>${roles[m.role]}</small></span></button>${small('logout', 'exit', 'Выйти')}</div></aside>
    <main id="main"></main>`
  on('#menu', () => app.classList.add('open'))
  on('#shade', () => app.classList.remove('open'))
  on('#profile', profile)
  on('#account', profile)
  on('#logout', logout)
  $$('[data-page]').forEach(
    (b) =>
      (b.onclick = run(async () => {
        if (b.dataset.page === 'jobs') clearFilters()
        await navigate(b.dataset.page)
      })),
  )
}
async function navigate(page) {
  window.scrollTo(0, 0)
  state.page = page
  app.classList.remove('open')
  $$('[data-page]').forEach((b) => b.classList.toggle('active', b.dataset.page === page))
  document.title = pages[page][1] + ' · PrintCRM'
  $('#main').innerHTML = '<div class="loading">Загрузка…</div>'
  if (page === 'users') return users()
  if (page === 'storage') return storage()
  await refresh()
}
async function refresh() {
  Object.assign(state, await api('board'))
  if (state.page === 'sites') renderSites()
  if (state.page === 'jobs') renderBoard()
}
function clearFilters() {
  Object.assign(state, { query: '', site: '', filter: 'all', from: '', until: '' })
}
function empty(kind, filtered = false) {
  const job = kind === 'jobs'
  return `<section class="empty">
    ${filtered ? icon('search', 42) : '<img width="220" src="/static/wall.svg" alt="">'}
    <h2>${filtered ? 'Ничего не найдено' : job ? 'Добавьте первый рисунок' : 'Добавьте первый объект'}</h2>
    <p>${filtered ? 'Попробуйте изменить условия поиска.' : !can('edit') ? 'Здесь будут записи команды.' : job ? 'Укажите объект, размеры макета и дату печати.' : 'Объедините рисунки по адресу или зданию.'}</p>
    ${filtered ? btn('reset', '', 'Сбросить фильтры') : can('edit') ? btn('start', 'plus', job ? 'Новый рисунок' : 'Новый объект', 'primary') : ''}</section>`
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
  const add = can('edit') ? btn('add', 'plus', 'Новый рисунок', 'primary') : ''
  const filtered = state.from || state.until
  $('#main').innerHTML =
    titleBar('Рисунки', 'План печати и выполненные работы', add) +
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
        ? `<img loading="lazy" src="/api/files/${j.preview}?preview=1" alt="">`
        : `<span class="placeholder">${icon(j.has_plan ? 'plan' : 'jobs', 34)}<small>${j.has_plan ? 'Есть схема' : 'Без превью'}</small></span>`
    }</span>
    ${badge(j)}
    <span class="jobTitle"><b>${esc(j.title)}</b><small title="${esc(location)}">${icon('pin', 15)}<span>${esc(location)}</span></small></span>
    <span class="jobDim">${dimensions(j)}<b>${area(j.area)}</b></span>
    <span class="jobFoot"><span class="${late ? 'red' : ''}">${icon('date', 16)}${date(j.printed || j.planned)}</span>
    <span class="spacer"></span>${j.has_plan ? icon('plan', 17) : ''}${icon('attach', 16)}${j.file_count}</span></button>`
}
function renderSites() {
  $('#main').innerHTML =
    titleBar(
      'Объекты',
      'Здания и адреса печати',
      can('edit') ? btn('addSite', 'plus', 'Новый объект', 'primary') : '',
    ) +
    (state.sites.length
      ? `<section class="gallery grid">${state.sites
          .map((s) => {
            const jobs = state.jobs.filter((j) => j.site_id === s.id)
            return `<article class="panel site"><div class="line"><span class="tile blue">${icon('sites', 24)}</span>
      ${can('edit') ? small('site' + s.id, 'edit', 'Изменить объект') : can('delete') ? small('deleteSite' + s.id, 'delete', 'Удалить объект') : ''}</div>
      <h2>${esc(s.name)}</h2>${address(s)}<p class="notes">${esc(s.description)}</p>
      <div class="siteStats"><b>${jobs.length} рис. · ${area(total(jobs))}</b><small>В плане: ${jobs.filter((j) => !j.printed).length}</small></div>
      <button data-site="${s.id}">Рисунки объекта ${icon('next')}</button></article>`
          })
          .join('')}</section>`
      : empty('sites'))
  for (const el of ['#addSite', '#start']) on(el, () => siteForm({}, refresh))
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
        return navigate('jobs')
      })),
  )
}
async function boot() {
  try {
    state.me = await api('me')
  } catch (e) {
    if (e.status === 401) return login()
    throw e
  }
  if (gate()) return
  shell()
  await navigate('jobs')
}
boot().catch((err) => {
  app.innerHTML = `<div class="loading">${esc(err.message)} ${btn('reload', '', 'Повторить')}</div>`
  on('#reload', () => location.reload())
})
