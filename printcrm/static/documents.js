import {
  $,
  api,
  option,
  input,
  esc,
  on,
  state,
  toast,
  bindForm,
  titleBar,
  today,
  projectChoices,
  below,
  check,
  submit,
  projectPath,
} from './ui.js'

const kinds = {
  offer: 'Коммерческое предложение',
  estimate: 'Смета проекта',
  report: 'Отчёт о выполненных работах',
  act: 'Акт выполненных работ',
  photos: 'Фотоотчёт до и после',
  passport: 'Паспорт объекта',
}
const flags = {
  address: 'Адрес',
  description: 'Описания',
  sizes: 'Размеры',
  location: 'Место печати',
  dates: 'Даты печати',
  sign: 'Подписи сторон',
}

export async function documents() {
  if (state.page !== 'documents') return
  $('#main').innerHTML =
    titleBar('PDF-документы', 'Для проекта с подпроектами или одного объекта') +
    `<div class="settings">
 <form class="panel pad stack" id="pdf"><h2>Подготовить документ</h2>
 <label>Документ<select name="kind">${Object.entries(kinds)
   .map(([v, t]) => option(v, t))
   .join('')}</select></label>
 <label>Проект<select name="project">${projectChoices(+state.project || '')}</select></label><label>Объект<select name="site"></select></label>
 ${input('Заказчик', 'client', '', 'maxlength="300"')}${input('Дата документа', 'date', today(), 'type="date" required')}${input('Цена, ₽/м²', 'rate', '', 'type=number required min=0 step=0.01')}
 <small id="pdfHint"></small>${submit('Скачать PDF')}</form>
 </div>`
  const f = $('#pdf').elements
  f.project.onchange = () => {
    f.site.innerHTML =
      option('', 'Все объекты') +
      state.allSites
        .filter((s) => below(s.project_id, f.project.value || 'common'))
        .map((s) => option(s.id, s.name + ' · ' + projectPath(s.project_id)))
        .join('')
  }
  f.project.onchange()
  f.kind.onchange = () => {
    const k = f.kind.value
    f.rate.closest('label').hidden = f.rate.disabled = !['offer', 'estimate', 'act'].includes(k)
    $('#pdfHint').textContent = ['act', 'report'].includes(k)
      ? 'Только напечатанные рисунки.'
      : k === 'photos'
        ? 'Используются вложения с пометками «Фото до печати» и «Фото результата».'
        : k === 'passport'
          ? 'Включены схемы этажей, метки и индивидуальные планы.'
          : 'Учитываются все рисунки.'
  }
  f.kind.onchange()
  bindForm(async (d) => {
    const r = await fetch('/api/documents', {
      method: 'POST',
      headers: { 'X-PrintCRM': '1', 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...d, project_id: +d.project || null, site_id: +d.site || null }),
    })
    if (!r.ok) throw Error((await r.json()).error)
    const link = document.createElement('a')
    link.download = kinds[d.kind] + ' ' + d.date + '.pdf'
    link.href = URL.createObjectURL(await r.blob())
    link.click()
    setTimeout(() => URL.revokeObjectURL(link.href), 30000)
  }, '#pdf')
}
export async function documentSettings() {
  const config = await api('documents/settings')
  if (state.page !== 'pdfSettings') return
  $('#main').innerHTML =
    titleBar('Настройки PDF', 'Логотип и реквизиты для всех документов') +
    `<form class="panel pad stack" id="company"><h2>Оформление документов</h2>
 ${config.logo ? `<img width="112" alt="Логотип" src="data:image/jpeg;base64,${config.logo}">${check('remove', 'Убрать логотип', false)}` : ''}
 <label>Логотип<input name="logo" type="file" accept="image/*"></label>
 ${input('Организация', 'company', config.company, 'maxlength="200"')}
 <label>Реквизиты<textarea maxlength="2500" name="details">${esc(config.details)}</textarea></label>
 <label>Дополнительные условия<textarea maxlength="1500" name="footer">${esc(config.footer)}</textarea></label>
 <div class="fieldGrid">${Object.entries(flags)
   .map(([k, v]) => check(k, v, config[k] !== false))
   .join('')}</div>
 ${submit('Сохранить для всех')}</form>`
  bindForm(async (d) => {
    const { logo, remove, ...rest } = d
    await api('documents/settings', 'PUT', {
      ...rest,
      remove: !!remove,
      ...Object.fromEntries(Object.keys(flags).map((k) => [k, !!d[k]])),
    })
    if (logo.size) {
      const r = await fetch('/api/documents/logo', {
        method: 'PUT',
        body: logo,
        headers: { 'X-PrintCRM': '1' },
      })
      if (!r.ok) throw Error((await r.json()).error)
    }
    await documentSettings()
    toast('Оформление сохранено')
  }, '#company')
}
