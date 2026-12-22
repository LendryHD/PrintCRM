import { stages } from './ui.js'
import { building } from './building.js'
import { versions, jobTools, prep, passportData, previewable } from './production.js'
import {
  $,
  $$,
  api,
  area,
  badge,
  bindForm,
  btn,
  can,
  canHere,
  fileUrl,
  projectBy,
  projectChoices,
  projectPath,
  hasOwnerAccess,
  check,
  date,
  dialog,
  esc,
  footer,
  icon,
  input,
  modal,
  num,
  on,
  option,
  run,
  siteOf,
  size,
  small,
  state,
  toast,
  today,
} from './ui.js'
import { planSvg, editPlan } from './plan.js'

const description = (value = '', limit = 8000) =>
  `<label>Описание<textarea name="description" rows="3" maxlength="${limit}" placeholder="Дополнительные сведения">${esc(value)}</textarea></label>`
const siteInputs = (s = {}) =>
  input(
    'Название объекта',
    'siteName',
    s.name,
    'required maxlength="160" placeholder="Например, школа № 57"',
  ) + input('Адрес или координаты', 'address', s.address, 'maxlength="350" placeholder="Город, улица, дом"')
function chooseProject(current, locked = false, onlyOwn = false) {
  if (!state.projects.length) return ''
  return `<label>Проект<select name="project_id" ${locked ? 'disabled' : ''}>${projectChoices(current, (p) => canHere('edit', p.id) && (!onlyOwn || p.role === 'owner' || p.id === current))}</select><small>Общий журнал виден всем пользователям PrintCRM.</small></label>`
}
export function siteForm(s, refresh) {
  const pid = s.id ? s.project_id : projectBy(state.project)?.id
  const movable = !s.id || (can('delete') && hasOwnerAccess(pid))

  dialog(
    s.id ? 'Изменить объект' : 'Новый объект',
    `<form><section class="pad stack">${chooseProject(pid, !movable, !!s.id)}${siteInputs(s)}${description(s.description, 4000)}</section>
    ${footer('Сохранить', s.id && can('delete') ? btn('delSite', 'delete', 'Удалить', 'danger') : '')}</form>`,
  )
  bindForm(async (d) => {
    const project_id = movable ? Number(d.project_id) || null : pid
    if (
      s.id &&
      s.project_id !== project_id &&
      !confirm(
        'Перенести объект со всеми рисунками и вложениями? Они станут доступны получателям нового проекта.',
      )
    )
      return
    await api('sites' + (s.id ? '/' + s.id : ''), s.id ? 'PUT' : 'POST', {
      ...d,
      name: d.siteName,
      project_id,
      version: s.version,
    })
    modal.close()
    await refresh()
    toast('Объект сохранён')
  })
  on('#delSite', async () => {
    if (!confirm('Удалить объект «' + s.name + '»?')) return
    await api('sites/' + s.id, 'DELETE', { version: s.version })
    modal.close()
    await refresh()
  })
}
const dimensions = (j) => `${num(j.width_mm)} × ${num(j.height_mm)} мм`
function attachment(f, canDelete) {
  if (state.readonlyFiles)
    return `<div class="file">${f.mime?.startsWith('image/') ? `<img src="${fileUrl(f.id)}?preview=1">` : ''}${esc(f.name)}</div>`
  const tif = !state.share && previewable(f) && !f.mime?.startsWith('image/')

  return `<div class="file">
    ${f.mime?.startsWith('image/') ? `<a href="${fileUrl(f.id)}?preview=1" target="_blank" rel="noopener"><img src="${fileUrl(f.id)}?preview=1" alt="Открыть изображение"></a>` : icon('attach', 23)}
    ${tif ? `<a href="${fileUrl(f.id)}/thumbnail" target="_blank" rel="noopener">Превью</a>` : ''}
    <a class="grow" href="${fileUrl(f.id)}"><b>${esc(f.name)}</b><small>${size(f.size)}${f.purpose === 'before' ? ' · До' : f.purpose === 'after' ? ' · После' : ''}${state.share ? '' : f.cloud ? ' · MinIO' : ' · Сервер'}</small></a>
    <a class="square" title="Скачать" aria-label="Скачать" href="${fileUrl(f.id)}">${icon('download')}</a>
    ${canDelete ? small('delFile' + f.id, 'delete', 'Удалить файл') : ''}</div>`
}
const dropzone = (
  editions = [],
) => `<div class="actions"><select id="purpose" aria-label="Назначение"><option value="">Вложение</option><option value="before">Фото до печати</option><option value="after">Фото результата</option></select><select id="edition" aria-label="Версия"><option value="">Без версии</option>${editions.map((v) => option(v.id, 'Версия ' + v.number + (v.approved ? ' ✓' : ''))).join('')}</select><label class="camera">Сделать фото<input type="file" id="camera" accept="image/*" capture="environment" hidden></label></div><label class="drop" id="drop">${icon('upload', 25)}
  <b>Выбрать или перетащить файлы</b><small>Можно вставить скриншот из буфера · до ${size(state.me.file_limit)} на файл</small>
  <input id="picker" type="file" multiple></label><div id="queue"></div>`

function upload(jid, file, params) {
  return new Promise((resolve, reject) => {
    const ajax = new XMLHttpRequest()
    ajax.open('PUT', `/api/jobs/${jid}/files?name=${encodeURIComponent(file.name)}&${params}`)
    ajax.setRequestHeader('X-PrintCRM', '1')
    ajax.upload.onprogress = (e) => {
      if (e.lengthComputable) $('#uploading progress').value = (e.loaded / e.total) * 100
    }
    ajax.responseType = 'json'
    ajax.onload = () =>
      ajax.status >= 200 && ajax.status < 300
        ? resolve()
        : reject(
            Error(
              ajax.response?.error ||
                (ajax.status === 413 ? 'Слишком большой файл для сервера' : 'Не удалось сохранить файл'),
            ),
          )
    ajax.onerror = () => reject(Error('Связь с сервером прервалась'))
    ajax.send(file)
  })
}
function fileQueue() {
  const files = []
  if (!$('#drop')) return files
  function redraw() {
    $('#queue').innerHTML = files
      .map(
        (f, i) =>
          `<div class="file">${icon('attach')}<span class="grow">${esc(f.name)}<small>${size(f.size)}</small></span>${small('remove' + i, 'close', 'Убрать')}</div>`,
      )
      .join('')
    files.forEach((f, i) =>
      on('#remove' + i, () => {
        files.splice(i, 1)
        redraw()
      }),
    )
    if ($('#send')) $('#send').disabled = !files.length
  }
  function add(incoming) {
    for (const f of incoming) {
      if (f.size > state.me.file_limit || !f.size) toast('Проверьте размер файла ' + f.name, true)
      else files.push(f)
    }
    redraw()
  }
  $('#camera').onchange = $('#picker').onchange = (e) => {
    add(e.target.files)
    e.target.value = ''
  }
  $('#drop').ondragover = (e) => {
    e.preventDefault()
    $('#drop').classList.add('over')
  }
  $('#drop').ondragleave = () => $('#drop').classList.remove('over')
  $('#drop').ondrop = (e) => {
    e.preventDefault()
    $('#drop').classList.remove('over')
    add(e.dataTransfer.files)
  }
  modal.onpaste = (e) => {
    if (e.clipboardData.files.length) {
      e.preventDefault()
      add(e.clipboardData.files)
    }
  }
  redraw()
  return files
}
async function send(
  jid,
  files,
  refresh,
  params = new URLSearchParams({ purpose: $('#purpose')?.value || '', edition: $('#edition')?.value || '' }),
) {
  if (!files.length) return
  const pending = [...files]
  modal.oncancel = (e) => e.preventDefault()
  modal.onpaste = null
  modal.innerHTML =
    '<section id="uploading" class="pad stack"><h2>Загрузка вложений</h2><p></p><progress max="100"></progress><small>Оставьте окно открытым до завершения загрузки.</small></section>'
  for (let i = 0; i < files.length; i++) {
    const f = files[i]
    $('#uploading p').textContent = `${i + 1} / ${files.length} · ${f.name}`
    $('#uploading progress').value = 0
    try {
      await upload(jid, f, params)
      pending.shift()
    } catch (err) {
      dialog(
        'Рисунок сохранён',
        `<section class="pad stack"><p class="red">${esc(err.message)}</p>
      <p>Осталось загрузить файлов: ${pending.length}. Первый в очереди — ${esc(f.name)}.</p>
      ${btn('retry', 'upload', 'Повторить загрузку', 'primary')}${btn('skip', '', 'Открыть карточку')}</section>`,
      )
      on('#retry', async () => {
        if ((await send(jid, pending, refresh, params)) !== false) {
          await refresh()
          await detail(jid, refresh)
        }
      })
      on('#skip', async () => {
        await refresh()
        await detail(jid, refresh)
      })
      await refresh()
      return false
    }
  }
  modal.oncancel = null
}
function address(s) {
  if (!s.address) return ''
  return `<a target="_blank" rel="noopener noreferrer" href="https://yandex.ru/maps/?text=${encodeURIComponent(s.address)}">${esc(s.address)}</a>`
}
export async function detail(id, refresh) {
  const j = await api('jobs/' + id),
    s = siteOf(j)
  const cover = j.files.find((f) => f.mime?.startsWith('image/'))
  const allowed = (permission) => canHere(permission, s.project_id)
  const datum = (label, text) => `<div><small>${label}</small><b>${text}</b></div>`
  dialog(
    j.title,
    `<div class="pad stack">
    <div class="line">${badge(j)}<span class="sub">Рисунок № ${id}</span></div>
    ${cover ? `<a class="coverImage" href="${fileUrl(cover.id)}?preview=1" target="_blank" rel="noopener"><img src="${fileUrl(cover.id)}?preview=1" alt="${esc(cover.name)}"></a>` : ''}
    <section class="facts soft">${datum('Размер макета', dimensions(j))}${datum('Площадь' + (j.manual ? ' · вручную' : ''), area(j.area))}
    ${datum('Дата в плане', date(j.planned))}${datum('Дата печати', date(j.printed))}</section>
    <section class="place">${icon('pin', 22)}<div><small>${esc(projectPath(s.project_id))}</small><h3>${esc(s.name)}</h3>${address(s)}<p>${esc(j.location)}</p></div></section>
    ${j.description ? `<p class="notes">${esc(j.description)}</p>` : ''}
    ${state.share ? '' : versions(j)}
    ${j.plan.length ? `<section><h3>Схема помещения</h3><button class="planPreview" id="viewPlan">${planSvg(j.plan)}</button></section>` : ''}
    <section><h3>${state.share && !state.attachments ? 'Вложения закрыты' : 'Вложения · ' + j.files.length}</h3>${j.files.map((f) => attachment(f, allowed('delete'))).join('')}</section>
    ${allowed('upload') ? dropzone(j.editions) + btn('send', 'upload', 'Загрузить выбранные файлы') : ''}
    </div><footer>${allowed('delete') ? small('delJob', 'delete', 'Удалить рисунок') : ''}<span class="spacer"></span>
    ${allowed('edit') ? btn('editJob', 'edit', 'Изменить') + (!j.printed ? btn('finish', 'check', 'Напечатано', 'primary') : '') : btn('cancel', '', 'Закрыть')}</footer>`,
    true,
  )
  if (!state.share) {
    jobTools(j, () => detail(id, refresh), refresh)
    on('#building', () => building(s, refresh, j.id))
  }
  const queue = fileQueue()
  on('#cancel', () => modal.close())
  on('#viewPlan', () => {
    const ed = $('#editor')
    ed.innerHTML = `<header><h2>${esc(j.title)}</h2>${small('hidePlan', 'close', 'Закрыть')}</header><div class="planArea">${planSvg(j.plan, 'editorDots')}</div>`
    ed.showModal()
    on('#hidePlan', () => ed.close())
  })
  on('#send', async () => {
    if ((await send(id, queue, refresh)) === false) return
    await refresh()
    await detail(id, refresh)
    toast('Файлы загружены')
  })
  for (const f of j.files)
    on('#delFile' + f.id, async () => {
      if (!confirm('Удалить файл «' + f.name + '»?')) return
      await api('files/' + f.id, 'DELETE')
      await refresh()
      await detail(id, refresh)
    })
  on('#editJob', () => jobForm(j, refresh))
  on('#finish', () => {
    dialog(
      'Подтвердить печать',
      `<form><div class="pad stack"><h3>${esc(j.title)}</h3>${input('Фактическая дата', 'printed', today(), 'type="date" required')}</div>${footer('Напечатано')}</form>`,
    )
    bindForm(async (data) => {
      await api('jobs/' + id, 'PUT', {
        ...j,
        manual: !!j.manual,
        planned: j.planned || '',
        printed: data.printed,
      })
      modal.close()
      await refresh()
      toast('Печать отмечена')
    })
  })
  on('#delJob', async () => {
    if (!confirm('Удалить рисунок «' + j.title + '» со всеми вложениями? Запись попадёт в корзину.')) return
    await api('jobs/' + id, 'DELETE', { version: j.version })
    modal.close()
    await refresh()
    toast('Рисунок удалён')
  })
}

export function jobForm(j, refresh) {
  let plan = j.plan || [],
    factor = j.id ? 1 : 10
  const selected = state.allSites.find((s) => s.id === Number(j.site_id || state.site))
  const pid = selected ? selected.project_id : projectBy(state.project)?.id || null
  function sitesIn(projectId) {
    const sites = state.allSites.filter((s) => s.project_id === projectId && canHere('edit', s.project_id))
    const current =
      selected?.project_id === projectId
        ? selected.id
        : sites.length === 1
          ? sites[0].id
          : sites.length
            ? ''
            : 'new'
    return (
      (sites.length > 1 ? option('', 'Выберите объект', current) : '') +
      sites.map((s) => option(s.id, s.name + (s.address ? ' · ' + s.address : ''), current)).join('') +
      option('new', '＋ Новый объект', current)
    )
  }
  const dim = 'type="number" step="any" min="0.001" required inputmode="decimal"'
  dialog(
    j.id ? 'Изменить рисунок' : 'Новый рисунок',
    `<form id="jobForm"><div class="pad stack">
    ${input('Название рисунка', 'title', j.title, 'required maxlength="160" placeholder="Например, Театральные маски" autofocus')}
    ${chooseProject(pid, !!j.id && (!can('delete') || !hasOwnerAccess(pid)), !!j.id)}
    <label>Объект<select name="site_id" required>${sitesIn(pid)}</select></label>
    <fieldset id="newSite" class="soft stack">${siteInputs()}</fieldset>
    ${input('Расположение на объекте', 'location', j.location, 'maxlength="350" placeholder="Этаж, помещение, стена"')}
    <div class="pair"><label>Статус<select name="status">${Object.entries(stages)
      .map(([v, label]) => option(v, label, j.stage))
      .join('')}</select></label>
    ${input('Дата в плане', 'planned', j.id ? j.planned : today(), 'type="date"')}</div>
    ${input('Дата печати', 'printed', j.printed || today(), 'type="date" required')}
    <div class="dimensions">${input('Ширина', 'width', j.width_mm, dim + ' placeholder="150"')}<span>×</span>${input('Высота', 'height', j.height_mm, dim + ' placeholder="100"')}
    <label>Ед.<select name="unit">${[
      [1, 'мм'],
      [10, 'см'],
      [1000, 'м'],
    ]
      .map(([n, t]) => option(n, t, factor))
      .join('')}</select></label></div>
    <div class="areaBox soft">${input('Площадь, м²', 'area', j.area, dim.replace('0.001', '0.000001'))}${check('manual', 'Указать вручную', j.manual)}</div>
    ${description(j.description)}
    ${prep(j)}<section id="scheme"></section>
    ${can('upload') ? dropzone(j.editions) : ''}
    </div>${footer(j.id ? 'Сохранить' : 'Добавить рисунок')}</form>`,
    true,
  )
  const queue = fileQueue()
  const f = $('#jobForm').elements
  function dateInputs() {
    const done = f.status.value === 'printed'
    f.printed.closest('label').hidden = f.printed.disabled = !done
    f.planned.required = !done
  }
  f.status.onchange = dateInputs
  dateInputs()
  function setSite() {
    $('#newSite').hidden = $('#newSite').disabled = f.site_id.value !== 'new'
  }
  if (f.project_id)
    f.project_id.onchange = () => {
      f.site_id.innerHTML = sitesIn(Number(f.project_id.value) || null)
      setSite()
    }
  f.site_id.onchange = setSite
  setSite()
  function calc() {
    f.area.readOnly = !f.manual.checked
    if (f.area.readOnly) {
      const mm = (v) => Math.round(Number(v) * factor)
      f.area.value = f.width.value && f.height.value ? (mm(f.width.value) * mm(f.height.value)) / 1e6 : ''
    }
  }
  f.unit.onchange = () => {
    for (const el of [f.width, f.height])
      if (el.value) el.value = +((el.value * factor) / f.unit.value).toFixed(6)
    factor = Number(f.unit.value)
    calc()
  }
  f.width.oninput = f.height.oninput = f.manual.onchange = calc
  calc()
  function scheme() {
    $('#scheme').innerHTML =
      `<div class="line"><h3>Схема помещения</h3>${btn('draw', 'plan', plan.length ? 'Изменить' : 'Нарисовать')}</div>${plan.length ? planSvg(plan) : ''}`
    on('#draw', () =>
      editPlan(plan, +f.site_id.value, j.id, (p) => {
        plan = p
        scheme()
      }),
    )
  }
  scheme()
  bindForm(async (d) => {
    const mm = (v) => Math.round(Number(v) * factor)
    const data = {
      title: d.title,
      stage: d.status,
      ...passportData(d),
      location: d.location,
      description: d.description,
      version: j.version,
      width_mm: mm(d.width),
      height_mm: mm(d.height),
      area: Number(d.area),
      manual: !!d.manual,
      planned: d.planned || '',
      printed: d.printed || '',
      plan,
    }
    if (d.site_id === 'new')
      data.new_site = {
        name: d.siteName,
        address: d.address,
        project_id: f.project_id?.disabled ? pid : Number(d.project_id) || null,
      }
    else data.site_id = Number(d.site_id)
    const destination = f.project_id?.disabled ? pid : Number(d.project_id) || null
    if (
      j.id &&
      pid !== destination &&
      !confirm('Перенести рисунок со схемой и вложениями? Они станут видны получателям нового проекта.')
    )
      return
    const result = await api('jobs' + (j.id ? '/' + j.id : ''), j.id ? 'PUT' : 'POST', data)
    if ((await send(result.id, queue, refresh)) === false) return
    modal.close()
    await refresh()
    await detail(result.id, refresh)
    toast('Рисунок сохранён')
  })
}
export { dimensions, address }
