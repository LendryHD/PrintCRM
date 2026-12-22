import { crmName } from './ui.js'
import {
  $,
  $$,
  api,
  area,
  below,
  can,
  run,
  titleBar,
  toast,
  bindForm,
  btn,
  check,
  date,
  dialog,
  esc,
  footer,
  icon,
  modal,
  projectPath,
  siteOf,
  state,
  today,
} from './ui.js'

const labels = { projects: 'Проекты', sites: 'Объекты', jobs: 'Рисунки' }

export function pageActions(create) {
  if (state.share) return ''
  return `<div class="pageActions">${btn('export', 'excel', 'Экспорт в Excel', 'excel')}${create}</div>`
}

function describe(kind, row) {
  if (kind === 'projects') return [projectPath(row.id), row.description || row.author]
  if (kind === 'sites')
    return [row.name, [projectPath(row.project_id), row.address].filter(Boolean).join(' · ')]
  const site = siteOf(row)
  return [
    row.title,
    [
      projectPath(site.project_id),
      site.name,
      row.location,
      (row.printed ? 'Напечатано ' : 'В плане ') + date(row.printed || row.planned),
      area(row.area),
    ]
      .filter(Boolean)
      .join(' · '),
  ]
}

async function download(kind, ids, subtree, layout) {
  const response = await fetch('/api/' + kind + '/export', {
    method: 'POST',
    headers: { 'X-PrintCRM': '1', 'Content-Type': 'application/json' },
    body: JSON.stringify({ ids, subtree, layout }),
  })
  if (!response.ok) {
    if (response.status === 401) location.reload()
    const result = await response.json().catch(() => ({}))
    throw Error(result.error || 'Не удалось скачать отчёт')
  }
  const link = document.createElement('a')
  link.href = URL.createObjectURL(await response.blob())
  link.download = `${crmName}-${labels[kind]}-${today()}.xlsx`
  document.body.append(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(link.href), 60000)
}

export async function exportDialog(visibleJobs = state.jobs, picked = new Set()) {
  if (state.share) return
  let kind = state.page
  const source = $('#export')
  const rows = {
    projects: state.projects.filter((p) => below(p.id, state.project)),
    sites: state.sites,
    jobs: visibleJobs,
  }
  const config = await api('excel')
  if (modal.open || !source.isConnected || state.page !== kind) return
  const selected = {}
  dialog(
    'Экспорт в Excel',
    `<form id="xlsx">
    <div class="pad stack" id="rowOptions">
      <div class="tabs exportModes">${Object.entries(labels)
        .map(([k, v]) => `<button type="button" data-mode="${k}">${v}</button>`)
        .join('')}</div>
      <p id="exportScope"></p>
      <div class="search">${icon('search')}<input id="findRow" type="search" placeholder="Поиск по списку" aria-label="Поиск по списку"></div>
      <div class="line reportCount">${check('pickAll', 'Выбрать все', false)}<b id="chosen"></b></div>
      <div id="reportRows"></div>
      ${check('subtree', 'Включить все вложенные проекты, даже без галочки', true)}
      <div class="reportInfo">${icon('excel', 22)}<div class="grow"><b>Листы в файле</b><small id="sheetList"></small></div>
        ${can('admin') ? btn('customize', 'filter', 'Настроить поля') : ''}</div>
    </div>
    <div id="layoutOptions" class="pad stack" hidden>
      <p>Настройки для этого файла. Общий шаблон меняется в разделе «Администрирование системы».</p>
      <div id="layoutPanel"></div>
    </div>
    ${footer('Скачать .xlsx', can('admin') ? btn('showRows', 'list', 'К выбору записей') : '')}</form>`,
    true,
  )
  const form = $('#xlsx'),
    all = form.elements.pickAll,
    subtree = form.elements.subtree,
    query = $('#findRow')
  const submit = $('button[type=submit]', form)
  const list = $('#reportRows')
  let visible = []
  let custom
  function showSheets(layout) {
    $('#sheetList').textContent = sheetList(layout)
    submit.disabled = !chosen().length || !Object.keys(layout.sheets).length
  }
  if (can('admin')) {
    const toggleFields = (open) => {
      $('#layoutOptions').hidden = !open
      $('#rowOptions').hidden = open
      $('#showRows').hidden = !open
      modal.scrollTop = 0
    }
    $('#showRows').hidden = true
    $('#showRows').onclick = () => toggleFields(false)
    $('#customize').onclick = () => {
      if (!custom)
        layoutEditor($('#layoutPanel'), config, (value) => {
          custom = value
          showSheets(value)
        })
      toggleFields(true)
    }
  }
  const chosen = () => visible.filter((row) => selected[kind].has(row.id)).map((row) => row.id)
  function sync() {
    const ids = chosen()
    all.disabled = !visible.length
    all.checked = !!visible.length && ids.length === visible.length
    all.indeterminate = !!ids.length && !all.checked
    showSheets(custom || config.layout)
    $('#chosen').textContent = `Выбрано ${ids.length} из ${visible.length}`
  }
  function show() {
    const q = query.value.toLowerCase().trim()
    visible = []
    list.innerHTML =
      rows[kind]
        .map((row) => {
          const [title, subtitle] = describe(kind, row)
          if (q && !(title + ' ' + subtitle).toLowerCase().includes(q)) return ''
          visible.push(row)
          return `<label class="check"><input type="checkbox" value="${row.id}" ${selected[kind].has(row.id) ? 'checked' : ''}>
      <span><b>${esc(title)}</b><small>${esc(subtitle)}</small></span></label>`
        })
        .join('') ||
      `<p>${
        q
          ? 'Ничего не найдено. Измените запрос.'
          : kind === 'projects'
            ? 'Проектов пока нет. Для общего журнала выберите «Объекты» или «Рисунки».'
            : 'Нет записей для выгрузки.'
      }</p>`
    list.scrollTop = 0
    sync()
  }
  function switchTo(next) {
    kind = next
    selected[kind] ??= new Set(kind === 'projects' && picked.size ? picked : rows[kind].map((row) => row.id))
    $$('[data-mode]', form).forEach((b) => {
      b.classList.toggle('active', b.dataset.mode === kind)
      b.setAttribute('aria-pressed', b.dataset.mode === kind)
    })
    subtree.closest('label').hidden = kind !== 'projects' || !rows.projects.length
    const scope = state.project ? projectPath(state.project) + ' · ' : ''
    $('#exportScope').textContent =
      scope +
      {
        projects: 'Отметьте проекты, чтобы выгрузить их объекты и рисунки.',
        sites: 'Для каждого выбранного объекта в отчёт войдут все его рисунки.',
        jobs: 'В отчёт войдут отмеченные рисунки из текущего списка с учётом фильтров.',
      }[kind]
    query.value = ''
    query.disabled = !rows[kind].length
    show()
  }
  $$('[data-mode]', form).forEach((b) => (b.onclick = () => switchTo(b.dataset.mode)))
  query.oninput = show
  all.onchange = () => {
    for (const row of visible) selected[kind][all.checked ? 'add' : 'delete'](row.id)
    for (const item of $$('input', list)) item.checked = all.checked
    sync()
  }
  list.onchange = (e) => {
    selected[kind][e.target.checked ? 'add' : 'delete'](+e.target.value)
    sync()
  }
  switchTo(kind)
  bindForm(async () => {
    const ids = chosen()
    if (!ids.length) throw Error('Выберите записи для экспорта')
    await download(kind, ids, kind === 'projects' && subtree.checked, custom)
    if (form.isConnected) modal.close()
  }, '#xlsx')
}

function sheetList(layout) {
  return (
    Object.keys(labels)
      .filter((k) => layout.sheets[k])
      .map((k) => labels[k] + ' (' + layout.sheets[k].length + ')')
      .join(' · ') || 'Выберите хотя бы один столбец'
  )
}

function layoutEditor(mount, config, changed, shared = false) {
  let layout = structuredClone(config.layout)
  let current = layout.sheets.jobs ? 'jobs' : Object.keys(layout.sheets)[0]
  mount.innerHTML = `<div class="stack layoutBox">
    <div class="layoutButtons line"><h3>Состав отчёта</h3><div>${btn('shortLayout', '', 'Краткий')}${btn('fullLayout', '', 'Все поля')}</div></div>
    <div class="sheetSwitch"></div>
    <section class="fieldBox">
      <div class="line">${check('sheetEnabled', 'Включить лист', true)}
        <div>${btn('allFields', '', 'Все', 'ghost')}${btn('noFields', '', 'Снять все', 'ghost')}</div></div>
      <div class="columnChoices"></div>
    </section>
    ${check('summary', 'Заголовок и сводка по проектам, объектам, количеству рисунков и площади', false)}
    <div class="line saveLayout"><small></small>${shared ? btn('saveLayout', 'check', 'Сохранить для всех', 'primary') : ''}</div>
  </div>`
  const get = (sel) => $(sel, mount)
  const sheet = get('[name=sheetEnabled]'),
    summary = get('[name=summary]')
  const currentFields = () => layout.sheets[current] || []
  function sync() {
    for (const button of $$('[data-sheet]', mount)) {
      const key = button.dataset.sheet
      button.setAttribute('aria-pressed', key === current)
      $('small', button).textContent = layout.sheets[key]?.length || 'Выкл.'
    }
    sheet.checked = !!currentFields().length
    summary.checked = layout.summary
    get('.saveLayout small').textContent = sheetList(layout)
    if (shared) get('#saveLayout').disabled = !Object.keys(layout.sheets).length
    changed(layout)
  }
  function showFields() {
    get('.columnChoices').innerHTML = config.full.sheets[current]
      .map((field) => check(field, esc(config.fields[current][field]), currentFields().includes(field)))
      .join('')
    sync()
  }
  function setFields(fields) {
    if (fields.length) layout.sheets[current] = [...fields]
    else delete layout.sheets[current]
  }
  const memory = {}
  sheet.onchange = () => {
    if (!sheet.checked) memory[current] = currentFields()
    setFields(sheet.checked ? memory[current] || config.full.sheets[current] : [])
    showFields()
  }
  get('.columnChoices').onchange = () => {
    setFields($$('.columnChoices input:checked', mount).map((el) => el.name))
    sync()
  }
  get('.sheetSwitch').innerHTML = Object.entries(labels)
    .map(([k, v]) => `<button type="button" data-sheet="${k}">${v}<small></small></button>`)
    .join('')
  for (const button of $$('[data-sheet]', mount))
    button.onclick = () => {
      current = button.dataset.sheet
      showFields()
    }
  summary.onchange = () => {
    layout.summary = summary.checked
    sync()
  }
  for (const preset of ['short', 'full'])
    get('#' + preset + 'Layout').onclick = () => {
      layout = structuredClone(config[preset])
      current = 'jobs'
      showFields()
    }
  get('#allFields').onclick = () => {
    setFields(config.full.sheets[current])
    showFields()
  }
  get('#noFields').onclick = () => {
    setFields([])
    showFields()
  }
  if (shared)
    get('#saveLayout').onclick = run(async () => {
      const result = await api('excel', 'PUT', { layout, version: config.version })
      Object.assign(config, result)
      toast('Настройки Excel сохранены для всех пользователей')
    })
  showFields()
}

export async function excelSettings() {
  const config = await api('excel')
  if (state.page !== 'excel') return
  $('#main').innerHTML =
    titleBar('Настройки Excel', 'Выберите листы и столбцы для всех пользователей') +
    `<section class="panel pad stack settingsExcel">
    <p>«Краткий» оставит один лист с объектом, рисунком, описанием, размерами и площадью. Вы можете настроить каждый лист отдельно. Отключённые листы и поля не попадут в файл.</p>
    <div id="excelEditor"></div>
    </section>`
  layoutEditor($('#excelEditor'), config, () => {}, true)
}
