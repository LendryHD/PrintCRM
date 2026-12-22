import {
  $,
  $$,
  api,
  dialog,
  btn,
  option,
  input,
  esc,
  run,
  can,
  canHere,
  on,
  state,
  toast,
  modal,
  bindForm,
  footer,
  titleBar,
  area,
  below,
  siteOf,
  num,
  projectPath,
  date,
  today,
  small,
} from './ui.js'

const kinds = {
  projects: 'Проект',
  jobs: 'Рисунок',
  posts: 'Публикация',
  sites: 'Объект',
  files: 'Вложение',
  floors: 'Этаж',
}
const sum = (list) => list.reduce((v, j) => v + j.area, 0)
const when = (t) => new Date(t * 1000).toLocaleString('ru-RU')
const low = (i) => i.balance < i.minimum
const itemText = (i) => `${esc(i.name)} · ${num(i.balance)} ${esc(i.unit)}`
const cards = (items) =>
  `<div class="metrics">${items.map(([k, v]) => `<div class="panel pad"><small>${k}</small><h2>${v}</h2></div>`).join('')}</div>`
const go = (kind, id, title, sub = '') =>
  `<button class="jump" data-route="${kind}-${id}"><b>${esc(title)}</b><small>${esc(sub)}</small></button>`
function links(open) {
  $$('[data-route]').forEach((b) => (b.onclick = run(() => open(b.dataset.route))))
}
export async function dashboard(open) {
  const stock = await api('stock')
  if (state.page !== 'dashboard') return
  const now = today(),
    done = state.allJobs.filter((j) => j.printed),
    pending = state.allJobs.filter((j) => !j.printed)
  const time = (jobs) => num(+(jobs.reduce((v, j) => v + Number(j.minutes || 0), 0) / 60).toFixed(2)) + ' ч'
  const periods = [
    ['Сегодня', now],
    ['Месяц', now.slice(0, 7)],
    ['Год', now.slice(0, 4)],
  ]
  const dates = Array.from({ length: 14 }, (_, i) => {
    const d = new Date(now + 'T00:00:00Z')
    d.setUTCDate(d.getUTCDate() + i - 13)
    return d.toISOString().slice(0, 10)
  })
  const values = dates.map((day) => sum(done.filter((j) => j.printed === day)))
  const staff = Array.from(new Set(done.map((j) => j.staff)))
  const alerts = stock.items.filter(low)
  $('#main').innerHTML =
    titleBar('Обзор', 'Все доступные проекты · ' + date(now)) +
    `<div class="stack">
 ${cards([...periods.map(([name, prefix]) => [name, area(sum(done.filter((j) => j.printed.startsWith(prefix))))]), ['Напечатано', done.length], ['Время печати', time(done)]])}
 <section class="panel pad stack"><h2>Напечатано за 14 дней · м²</h2><div class="chart">${values.map((v, i) => `<div title="${date(dates[i])} · ${area(v)}"><small>${v ? num(+v.toFixed(2)) : ''}</small><i></i><small>${dates[i].slice(-2)}</small></div>`).join('')}</div></section>
 <div class="twin"><section class="panel pad stack"><h2>Выполнение проектов</h2>
 ${
   [...state.projects.map((p) => p.id), 'common']
     .map((id) => {
       const jobs = state.allJobs.filter((j) => below(siteOf(j).project_id, id)),
         remaining = jobs.filter((j) => !j.printed)
       if (!jobs.length) return ''
       return `<div><b>${esc(projectPath(id))}</b><progress value="${jobs.length - remaining.length}" max="${jobs.length}"></progress><small>${jobs.length - remaining.length} из ${jobs.length} · осталось ${area(sum(remaining))}</small></div>`
     })
     .join('') || '<small>Пока нет рисунков</small>'
 }</section>
 <section class="panel pad stack"><h2>Ближайшая печать</h2>${
   pending
     .slice(0, 10)
     .map((j) =>
       go(
         'jobs',
         j.id,
         j.title,
         date(j.planned) + ' · ' + siteOf(j).name + (j.planned < now ? ' · Просрочено' : ''),
       ),
     )
     .join('') || '<small>Нет запланированных работ</small>'
 }</section>
 <section class="panel pad stack"><h2>Сотрудники</h2>${
   staff
     .map((name) => {
       const jobs = done.filter((j) => j.staff === name)
       return `<div><b>${esc(name)}</b><small>${jobs.length} рис. · ${area(sum(jobs))} · ${time(jobs)}</small></div>`
     })
     .join('') || '<small>Пока нет выполненных работ</small>'
 }</section>
 <section class="panel pad stack"><h2>Пора пополнить склад</h2>${alerts.map((i) => `<p>${itemText(i)}</p>`).join('') || 'Все запасы в норме'}</section></div></div>`
  $$('.chart i').forEach(
    (el, i) => (el.style.height = (values[i] / (Math.max(...values) || 1)) * 125 + 3 + 'px'),
  )
  links(open)
}
export async function inventory() {
  const { items, events } = await api('stock')
  if (state.page !== 'inventory') return
  $('#main').innerHTML =
    titleBar(
      'Склад',
      'Общие запасы команды · ниже минимума ' + items.filter(low).length,
      can('edit') ? btn('addStock', 'plus', 'Материал', 'primary') : '',
    ) +
    `<div class="stack"><div class="metrics">${items.map((i) => `<section class="panel pad stack"><div class="line"><b>${esc(i.name)}</b>${can('edit') ? small('change' + i.id, 'edit', 'Настроить') : ''}</div><h2 class="${low(i) ? 'red' : ''}">${num(i.balance)} ${esc(i.unit)}</h2><small>${low(i) ? 'Пополнить · ' : ''}Минимум ${num(i.minimum)}</small>${can('edit') ? btn('move' + i.id, 'plus', 'Приход / расход') : ''}</section>`).join('')}</div>
 <div class="panel pad stack"><h2>Последние операции</h2>${
   events
     .map((e) => {
       const i = items.find((i) => i.id === e.material)
       return `<div class="eventRow"><b>${esc(i.name)} · ${e.quantity > 0 ? '+' : ''}${num(e.quantity)} ${esc(i.unit)}</b><p>${esc(e.note)}</p><small>${esc(e.name)} · ${when(e.created)} · остаток ${num(e.remaining)}</small></div>`
     })
     .join('') || 'Операций пока нет'
 }</div></div>`
  function edit(i = {}) {
    dialog(
      i.id ? 'Изменить материал' : 'Новый материал',
      `<form><div class="pad stack">${input('Название', 'name', i.name, 'required maxlength="120"')}${input('Единица измерения', 'unit', i.unit, i.id ? 'readonly' : 'required maxlength="25" placeholder="мл, шт, м²"')}${input('Минимальный остаток', 'minimum', i.minimum ?? 0, 'type="number" step=".001" min="0" required')}</div>${footer()}</form>`,
    )
    bindForm(async (d) => {
      await api('stock' + (i.id ? '/' + i.id : ''), i.id ? 'PUT' : 'POST', { ...d, minimum: +d.minimum })
      modal.close()
      await inventory()
    })
  }
  on('#addStock', () => edit())
  for (const i of items) {
    on('#change' + i.id, () => edit(i))
    on('#move' + i.id, () => {
      dialog(
        i.name,
        `<form><div class="pad stack"><select name="sign"><option value="1">Приход</option><option value="-1">Расход</option></select>${input('Количество, ' + esc(i.unit), 'qty', '', 'required type="number" step=".001" min=".001"')}${input('Комментарий', 'note', '', 'maxlength="350"')}</div>${footer()}</form>`,
      )
      bindForm(async (d) => {
        await api('stock/' + i.id + '/move', 'POST', { quantity: d.sign * d.qty, note: d.note })
        modal.close()
        await inventory()
      })
    })
  }
}
export async function calendar(open, month = today().slice(0, 7)) {
  const visits = await api('visits')
  if (state.page !== 'calendar') return
  const sites = state.allSites.filter((s) => canHere('edit', s.project_id))
  const [year, m] = month.split('-').map(Number),
    days = new Date(year, m, 0).getDate(),
    offset = (new Date(year, m - 1, 1).getDay() + 6) % 7
  $('#main').innerHTML =
    titleBar(
      'Календарь',
      'Печать и выезды',
      sites.length ? btn('newVisit', 'plus', 'Выезд', 'primary') : '',
    ) +
    `<section class="panel pad stack"><div class="actions"><input id="month" type="month" value="${month}"></div><div class="calendar">
 ${['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс'].map((d) => '<b>' + d + '</b>').join('')}${'<span></span>'.repeat(offset)}
 ${Array.from({ length: days }, (_, n) => {
   const day = month + '-' + String(n + 1).padStart(2, '0')
   const jobs = state.allJobs.filter((j) => (j.printed || j.planned) === day)
   const trips = visits.filter((v) => v.day === day)
   return `<div class="calDay ${day === today() ? 'now' : ''} ${jobs.length + trips.length ? 'busy' : ''}"><b>${n + 1}</b>
  ${jobs.map((j) => `<button data-route="jobs-${j.id}" class="badge stage-${j.stage}">${esc(j.title)}</button>`).join('')}
  ${trips.map((v) => `<button id="trip${v.id}">${esc(v.at)} ${esc(siteOf(v).name)} · ${esc(v.note)}</button>`).join('')}</div>`
 }).join('')}</div></section>`
  $('#month').onchange = (e) => {
    if (e.target.value) run(() => calendar(open, e.target.value))()
  }
  links(open)
  on('#newVisit', () => {
    dialog(
      'Выезд на объект',
      `<form><div class="pad stack"><label>Объект<select name="site_id">${sites.map((s) => option(s.id, s.name + ' · ' + projectPath(s.project_id))).join('')}</select></label>${input('Дата', 'day', month === today().slice(0, 7) ? today() : month + '-01', 'type="date" required')}${input('Время', 'at', '09:00', 'type="time"')}${input('Цель выезда', 'note', '', 'required maxlength="500"')}</div>${footer()}</form>`,
    )
    bindForm(async (d) => {
      await api('visits', 'POST', { ...d, site_id: +d.site_id })
      modal.close()
      await calendar(open, d.day.slice(0, 7))
    })
  })
  for (const v of visits)
    on('#trip' + v.id, () => {
      dialog(
        siteOf(v).name,
        `<div class="pad stack"><b>${date(v.day)} · ${esc(v.at)}</b><p>${esc(v.note)}</p><small>${esc(v.name)} · ${esc(siteOf(v).address)}</small>${canHere('edit', siteOf(v).project_id) && (can('delete') || v.author === state.me.id) ? btn('cancelVisit', 'delete', 'Отменить выезд') : ''}</div>`,
      )
      on('#cancelVisit', async () => {
        if (confirm('Отменить выезд?')) {
          await api('visits/' + v.id, 'DELETE')
          modal.close()
          await calendar(open, month)
        }
      })
    })
}
export async function collection(open, refresh) {
  const trash = await api('trash')
  if (state.page !== 'collection') return
  $('#main').innerHTML =
    titleBar('Избранное и корзина', 'Личные записи') +
    `<div class="twin"><section class="panel pad stack"><h2>Избранное</h2>${state.favorites.map((f) => go(f.kind, f.entity, f.name, kinds[f.kind])).join('') || '<small>Добавляйте записи звёздочкой в карточке</small>'}</section>
 <section class="panel pad stack"><h2>Корзина</h2><small>Сначала восстановите родительскую запись. Старые ссылки и приглашения удалённых проектов не возвращаются.</small>
 ${trash.map((t) => `<div class="eventRow"><b>${esc(t.name)}</b><small>${kinds[t.kind]} · ${when(t.deleted)}</small><div class="actions">${btn('undo' + t.id, 'undo', 'Восстановить')}${small('purge' + t.id, 'delete', 'Удалить навсегда')}</div></div>`).join('') || 'Пусто'}</section></div>`
  links(open)
  for (const t of trash)
    for (const mode of ['undo', 'purge'])
      on('#' + mode + t.id, async () => {
        if (mode === 'purge' && !confirm('Удалить навсегда?')) return
        await api('trash/' + t.id, mode === 'purge' ? 'DELETE' : 'POST')
        await refresh()
        toast(mode === 'purge' ? 'Удалено' : 'Восстановлено')
      })
}
