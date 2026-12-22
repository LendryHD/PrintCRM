import {
  $,
  $$,
  api,
  btn,
  option,
  input,
  esc,
  canHere,
  on,
  state,
  toast,
  check,
  fileUrl,
  stamp,
  siteOf,
  dialog,
  footer,
  bindForm,
} from './ui.js'

export const fields = {
  printer: 'Модель принтера',
  operator: 'Оператор',
  dpi: 'Разрешение, dpi',
  passes: 'PASS',
  profile: 'ICC-профиль',
  mode: 'Цветовой режим',
  white: 'Белая подложка',
  uv: 'Настройки УФ',
  surface: 'Поверхность',
  color: 'Цвет стены',
  height: 'От пола, мм',
  minutes: 'Время печати, мин',
}
export const checks = ['Поверхность подготовлена', 'Макет проверен', 'Оборудование готово']
export function prep(j) {
  return `<details class="soft spec"><summary>Паспорт печати и подготовка</summary><div class="fieldGrid">${Object.entries(
    fields,
  )
    .map(([k, label]) =>
      k === 'mode'
        ? `<label>${label}<select name="p_mode">${['', 'CMYK', 'CMYK+W', 'W'].map((v) => option(v, v || 'Выберите режим', j.passport?.mode)).join('')}</select></label>`
        : input(
            label,
            'p_' + k,
            j.passport?.[k] || '',
            ['passes', 'minutes', 'height'].includes(k)
              ? 'type="number" min="0" max="1000000"'
              : 'maxlength="200"',
          ),
    )
    .join('')}</div>${checks.map((v, i) => check('prep' + i, v, j.checklist?.[i])).join('')}</details>`
}
export function passportData(d) {
  return {
    passport: Object.fromEntries(Object.keys(fields).map((k) => [k, d['p_' + k] || ''])),
    checklist: checks.map((_, i) => !!d['prep' + i]),
  }
}
export const previewable = (f) => f.mime?.startsWith('image/') || /\.(tiff?|psd|pdf|bmp)$/i.test(f.name)
export function versions(j) {
  const canEdit = canHere('edit', siteOf(j).project_id)
  return `<section class="stack">
 <div class="actions">${btn('building', 'sites', 'Найти в 3D')}${btn('spec', 'note', 'Паспорт печати')}${btn('versions', 'copy', 'Макеты · ' + j.editions.length)}</div><div id="jobTools"></div>
 <details class="spec soft"><summary>Подготовка · ${j.checklist.filter(Boolean).length} / ${checks.length}</summary>${checks.map((v, i) => check('ready' + i, v, j.checklist[i])).join('')}${canEdit ? btn('ready', 'check', 'Сохранить готовность') : ''}</details>
 <details class="spec"><summary>Комментарии · ${j.comments.length}</summary>${j.comments.map((c) => `<p class="notes"><b>${esc(c.name)}</b> · ${esc(new Date(c.created * 1000).toLocaleString('ru-RU'))}<br>${esc(c.content)}</p>`).join('')}${canEdit ? `<textarea maxlength="4000" id="commentText" placeholder="Написать комментарий"></textarea>${btn('comment', 'plus', 'Добавить')}` : ''}</details></section>`
}
export function toolsFor(selector, kind, id) {
  const box = $(selector)
  if (!box || state.share) return
  const path = kind + '/' + id
  const saved = () => state.favorites?.some((f) => f.entity === id && f.kind === kind)
  function render() {
    box.className = 'actions recordTools'
    box.innerHTML =
      btn('star', '', saved() ? '★ В избранном' : '☆ В избранное') +
      btn('timeline', 'date', 'История') +
      btn('showQR', '', 'QR-код') +
      '<div class="output"></div>'
    on(
      '#star',
      async () => {
        await api(path + '/favorite', saved() ? 'DELETE' : 'PUT')
        state.favorites = await api('favorites')
        render()
      },
      'click',
      box,
    )
    on(
      '#timeline',
      async () => {
        const entries = await api(path + '/history')
        $('.output', box).innerHTML =
          entries
            .map(
              (e) =>
                `<p><b>${esc(e.name)}</b> · ${esc(new Date(e.created * 1000).toLocaleString('ru-RU'))}<br>${esc(e.action)}</p>`,
            )
            .join('') || 'Пока нет изменений'
      },
      'click',
      box,
    )
    on(
      '#showQR',
      () => {
        $('.output', box).innerHTML =
          `<a href="/api/${path}/qr" download="PrintCRM-${kind}-${id}.png"><img width="180" alt="QR-код" src="/api/${path}/qr">Скачать PNG</a><small>Для открытия нужны учётная запись и доступ к записи.</small>`
      },
      'click',
      box,
    )
  }
  render()
}
export function jobTools(j, reopen, refresh) {
  const path = 'jobs/' + j.id
  const edit = canHere('edit', siteOf(j).project_id)
  toolsFor('#jobTools', 'jobs', j.id)
  if (!edit) $$('[name^=ready]').forEach((n) => (n.disabled = true))
  on('#comment', async () => {
    await api(path + '/comments', 'POST', { text: $('#commentText').value })
    await reopen()
    $('#commentText').closest('details').open = true
  })
  on('#ready', async () => {
    await api(path, 'PUT', {
      ...j,
      files: undefined,
      comments: undefined,
      editions: undefined,
      manual: !!j.manual,
      planned: j.planned || '',
      printed: j.printed || '',
      checklist: checks.map((_, i) => $('[name=ready' + i + ']').checked),
    })
    await refresh()
    await reopen()
    toast('Сохранено')
  })
  on('#spec', () => {
    dialog(
      'Паспорт печати',
      `<div class="pad stack"><h3>${esc(j.title)}</h3><div class="fieldGrid">${Object.entries(fields)
        .map(([k, label]) => `<div><small>${label}</small><b>${esc(j.passport[k] || '—')}</b></div>`)
        .join('')}</div><small>Параметры заполняются при редактировании рисунка.</small>${j.files
        .filter((f) => f.purpose && f.mime?.startsWith('image/'))
        .map(
          (f) =>
            `<div><b>${f.purpose === 'before' ? 'До' : 'После'}</b><img class="editionPic" src="${fileUrl(f.id)}?preview=1"></div>`,
        )
        .join('')}${btn('backJob', '', 'К рисунку')}</div>`,
    )
    on('#backJob', reopen)
  })
  function archive() {
    const choices = j.files.filter(previewable).sort((a, b) => (b.edition_id || 0) - (a.edition_id || 0))
    const edition = (f) => j.editions.find((v) => v.id === f.edition_id)
    const panel = (index) =>
      `<div><select aria-label="Макет ${index + 1}">${choices.map((f) => option(f.id, 'v' + (edition(f)?.number || '—') + ' · ' + f.name, choices[index]?.id)).join('')}</select><img class="editionPic" alt="Не удалось построить превью"><p class="notes"></p></div>`
    dialog(
      'Архив макетов',
      `<div class="pad stack"><div class="actions">${btn('backJob', '', 'К рисунку')}${edit ? btn('newEdition', 'plus', 'Новая версия', 'primary') : ''}</div><small>Загрузите исходники PSD, TIFF, PRN и другие файлы в карточке, выбрав версию перед загрузкой.</small>
  ${choices.length ? `<h3>Сравнение макетов</h3><div class="fieldGrid" id="compare">${panel(0)}${choices.length > 1 ? panel(1) : ''}</div>` : ''}
  ${j.editions
    .map(
      (v) =>
        `<div class="soft spec"><div class="actions"><b>Версия ${v.number} ${v.approved ? '· Утверждена ✓' : ''}</b>${edit ? btn('editEd' + v.id, 'edit', 'Изменить') : ''}</div><small>${esc(v.name)} · ${stamp(v.created)}</small><p class="notes">${esc(v.note)}</p>${j.files
          .filter((f) => f.edition_id === v.id)
          .map((f) => `<p><a download href="${fileUrl(f.id)}">${esc(f.name)}</a></p>`)
          .join('')}</div>`,
    )
    .join('')}</div>`,
      true,
    )
    for (const select of $$('#compare select')) {
      select.onchange = () => {
        const f = choices.find((f) => f.id === +select.value)
        $('img', select.parentElement).src = fileUrl(f.id) + '/thumbnail'
        $('p', select.parentElement).textContent = edition(f)?.note || ''
      }
      select.onchange()
    }
    on('#backJob', reopen)
    function form(v) {
      dialog(
        v ? 'Версия ' + v.number : 'Новая версия',
        `<form><div class="pad stack"><label>Что изменилось<textarea name="note" maxlength="2000">${esc(v?.note)}</textarea></label>${v ? check('approved', 'Утверждённая версия', v.approved) : ''}</div>${footer()}</form>`,
      )
      bindForm(async (d) => {
        const result = await api(path + '/editions' + (v ? '/' + v.id : ''), v ? 'PUT' : 'POST', {
          note: d.note,
          approved: !!d.approved,
        })
        await reopen()
        if ($('#edition')) {
          $('#edition').value = result.id
          $('#edition').scrollIntoView({ block: 'center' })
        }
      })
      on('#cancel', archive)
    }
    on('#newEdition', () => form())
    for (const v of j.editions) on('#editEd' + v.id, () => form(v))
  }
  on('#versions', archive)
}
