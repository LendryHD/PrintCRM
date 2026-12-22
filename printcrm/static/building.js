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
  canHere,
  on,
  state,
  toast,
  badge,
  modal,
  bindForm,
  footer,
} from './ui.js'
import { scene } from './scene.js'
import { editPlan } from './plan.js'
import { detail } from './jobs.js'
import { toolsFor } from './production.js'

export async function building(site, refresh, focus = 0, level = 0, three = true) {
  const url = 'sites/' + site.id + '/floors',
    floors = await api(url),
    edit = canHere('edit', site.project_id)
  const jobs = state.allJobs.filter((j) => j.site_id === site.id)
  const locate = (id) => floors.find((f) => f.pins.some((p) => p.job_id === id))
  let floor = floors.find((f) => f.id === level) || locate(focus) || floors[0],
    placing = false
  const reopen = (id = level, mode = three) => building(site, refresh, focus, id, mode)
  function form(item) {
    dialog(
      item ? 'Параметры этажа' : 'Новый этаж',
      `<form><div class="stack pad">${input('Название', 'name', item?.name || '', 'required placeholder="Первый этаж"')}${input('Номер этажа', 'level', item?.level ?? (floors.at(-1)?.level || 0) + 1, 'type="number" min="-100" max="999" required')}<small>Для подвала укажите отрицательный номер. После создания можно загрузить план или нарисовать его.</small></div>${footer('Сохранить', item ? btn('delFloor', 'delete', 'Удалить') : '')}</form>`,
    )
    bindForm(async (d) => {
      const saved = await api(url + (item ? '/' + item.id : ''), item ? 'PUT' : 'POST', {
        ...item,
        ...d,
        level: +d.level,
      })
      await reopen(saved.id, false)
    })
    on('#delFloor', async () => {
      if (confirm('Убрать этаж с метками в корзину? Сами рисунки останутся.')) {
        await api('floors/' + item.id, 'DELETE', { version: item.version })
        await reopen(0, true)
      }
    })
    on('#cancel', () => reopen())
  }
  if (!floor) {
    dialog(
      site.name,
      `<div class="pad stack"><h3>План здания</h3><p>Этажи пока не добавлены. На каждом этаже можно разместить несколько рисунков.</p>${edit ? btn('newFloor', 'plus', 'Добавить этаж', 'primary') : ''}<div id="siteTools"></div></div>`,
    )
    on('#newFloor', () => form())
    toolsFor('#siteTools', 'sites', site.id, refresh)
    return
  }
  if (focus && !level && locate(focus)) level = floor.id
  if (!three || floors.length === 1) level = floor.id
  dialog(
    site.name,
    `<div class="pad stack">
 <div class="actions">
 ${btn('flat', '', '2D')}${btn('orbit', '', '3D')}
 <select id="level" aria-label="Этаж">${option(0, 'Все этажи', level)}${floors.map((f) => option(f.id, f.name, level)).join('')}</select>
 ${btn('minus', '', '−')}${btn('plusZoom', '', '+')}${btn('homeCam', 'eye', 'Сброс')}
 </div>
 <div class="mapLayout"><div><canvas id="scene" aria-label="Интерактивная модель здания"></canvas><small id="gesture"></small></div>
 <div class="mapList"><input type="search" id="findPrint" placeholder="Найти рисунок или место"><div id="locations"></div></div></div>
 <div id="chosen"></div>
 <div class="actions" id="mapEdit">${edit ? btn('newFloor', 'plus', 'Этаж') + btn('renameFloor', 'edit', 'Параметры') + btn('drawFloor', 'plan', 'Чертить') + (canHere('upload', site.project_id) ? btn('bgFloor', 'upload', 'PDF или фото') : '') : ''}</div>
 <div id="siteTools"></div></div>`,
    true,
  )
  modal.classList.add('building')
  const current = () => floors.find((f) => f.id === level)
  const display = scene(
    $('#scene'),
    floors,
    jobs,
    run(async (job, pt) => {
      if (placing && pt) {
        const [x, y] = pt
        if (x < 0 || y < 0 || x > 800 || y > 480) return toast('Нажмите внутри плана', true)
        const wall = $('#wallSelect').value
        await api('jobs/' + focus + '/pin', 'PUT', {
          floor_id: floor.id,
          version: floor.version,
          x,
          y,
          wall: wall === '' ? null : +wall,
        })
        return reopen(floor.id, false)
      }
      if (job) await detail(job.id, refresh)
    }),
  )
  function list() {
    const q = $('#findPrint').value.trim().toLowerCase()
    const matches = jobs.filter((j) =>
      (j.title + ' ' + j.location + ' ' + j.description + ' ' + (locate(j.id)?.name || ''))
        .toLowerCase()
        .includes(q),
    )
    $('#locations').innerHTML =
      matches
        .map(
          (j) =>
            `<button data-locate="${j.id}" class="${focus === j.id ? 'chosen' : ''}"><b>${jobs.indexOf(j) + 1}. ${esc(j.title)}</b><small>${esc(locate(j.id)?.name || 'Без метки')} · ${esc(j.location)}</small>${badge(j)}</button>`,
        )
        .join('') || '<small>Рисунков не найдено</small>'
    $$('[data-locate]').forEach(
      (b) =>
        (b.onclick = () => {
          focus = +b.dataset.locate
          placing = false
          floor = locate(focus) || floor
          level = floor.id
          display.reset()
          paint()
        }),
    )
  }
  function paint() {
    floor = current() || floor
    $('#level').value = level
    $('#orbit').classList.toggle('primary', three)
    $('#flat').classList.toggle('primary', !three)
    display.show(level ? [floor] : floors, three, focus)
    $('#gesture').textContent = placing
      ? 'Нажмите на плане, чтобы поставить метку.'
      : three
        ? 'Вращайте мышью или пальцем. Колесо меняет масштаб, Shift и перетаскивание двигают вид.'
        : 'Тяните план для перемещения. Нажмите метку для просмотра.'
    for (const id of ['drawFloor', 'renameFloor', 'bgFloor']) if ($('#' + id)) $('#' + id).disabled = !level
    list()
    const job = jobs.find((j) => j.id === focus)
    const pin = locate(focus)?.pins.find((p) => p.job_id === focus)
    const bound = locate(focus)?.plan[pin?.wall]
    const walls = floor.plan
      .map((s, i) =>
        s.kind === 'wall'
          ? option(
              i,
              'Стена ' + (i + 1) + ' · ' + (s.length || '—') + ' × ' + (s.height || '—') + ' мм',
              pin?.wall,
            )
          : '',
      )
      .join('')
    $('#chosen').innerHTML = job
      ? `<div class="actions"><strong>${esc(job.title)}</strong>${bound ? `<small>Стена ${pin.wall + 1} · ${bound.length || '—'} × ${bound.height || '—'} мм</small>` : ''}${btn('openMark', 'jobs', 'Карточка')}${edit && level ? btn('placeMark', 'pin', placing ? 'Отмена' : 'Разместить на этаже', 'primary') + (pin ? btn('dropMark', 'delete', 'Убрать метку') : '') : ''}${placing ? `<select id="wallSelect">${option('', 'Свободная метка', pin?.wall ?? '')}${walls}</select>` : ''}</div>`
      : '<small>Выберите рисунок из списка, чтобы найти его или поставить метку на выбранном этаже.</small>'
    if (placing) {
      $('#wallSelect').onchange = (e) => display.highlight(e.target.value)
      display.highlight($('#wallSelect').value)
    }
    on('#placeMark', () => {
      placing = !placing
      three = false
      display.reset()
      paint()
    })
    on('#dropMark', async () => {
      await api('jobs/' + focus + '/pin', 'DELETE')
      await reopen(floor.id)
    })
    on('#openMark', () => detail(focus, refresh))
  }
  $('#findPrint').oninput = list
  $('#findPrint').onkeydown = (e) => {
    if (e.key === 'Enter') $('[data-locate]')?.click()
  }
  $('#level').onchange = (e) => {
    level = +e.target.value
    placing = false
    if (!level) three = true
    display.reset()
    paint()
  }
  on('#flat', () => {
    three = false
    level = floor.id
    display.reset()
    paint()
  })
  on('#orbit', () => {
    three = true
    placing = false
    display.reset()
    paint()
  })
  on('#minus', () => display.magnify(0.8))
  on('#plusZoom', () => display.magnify(1.25))
  on('#homeCam', display.reset)
  on('#newFloor', () => form())
  on('#renameFloor', () => form(floor))
  on('#drawFloor', () => editPlan(floor.plan, site.id, null, runSave, floor))
  async function runSave(plan) {
    try {
      await api(url + '/' + floor.id, 'PUT', {
        name: floor.name,
        level: floor.level,
        version: floor.version,
        plan,
      })
      await reopen(floor.id, false)
    } catch (e) {
      toast(e.message, true)
    }
  }
  on('#bgFloor', () => {
    dialog(
      'Подложка · ' + floor.name,
      `<form><div class="pad stack"><label>План до 64 МБ<input type="file" accept="image/*,application/pdf" required name="file"></label>${input('Страница PDF', 'page', 1, 'type="number" required min="1"')}<small>Сохранится изображение выбранной страницы. Обведите стены для объёмного вида.</small></div>${footer('Загрузить', floor.image ? btn('removeBg', 'delete', 'Убрать подложку') : '')}</form>`,
    )
    const path = 'floors/' + floor.id + '/image?version=' + floor.version
    bindForm(async (d) => {
      const r = await fetch('/api/' + path + '&page=' + d.page, {
        method: 'PUT',
        body: d.file,
        headers: { 'X-PrintCRM': '1' },
      })
      if (!r.ok) throw Error((await r.json()).error)
      await reopen(floor.id, false)
    })
    on('#removeBg', async () => {
      await api(path, 'DELETE')
      await reopen(floor.id, false)
    })
    on('#cancel', () => reopen())
  })
  toolsFor('#siteTools', 'sites', site.id, refresh)
  paint()
}
