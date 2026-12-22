import {
  $,
  esc,
  icon,
  state,
  api,
  input,
  btn,
  check,
  submit,
  bindForm,
  on,
  toast,
  titleBar,
  logoURL,
} from './ui.js'

export const sections = {
  branding: ['edit', 'Название и логотип'],
  yandex: ['lock', 'Яндекс ID'],
  users: ['users', 'Пользователи'],
  storage: ['cloud', 'Хранилище и копии'],
  excel: ['excel', 'Настройки Excel'],
  pdfSettings: ['note', 'Настройки PDF'],
}

export function adminMenu(page, navigate) {
  const container = $('#adminMenu')
  container.hidden = !Object.hasOwn(sections, page)
  if (container.hidden) {
    container.replaceChildren()
    return
  }
  container.innerHTML = `<div class="adminTitle">${icon('shield', 18)} Администрирование системы</div>
 <div class="adminTabs" role="navigation" aria-label="Администрирование системы">${Object.entries(sections)
   .map(
     ([id, [key, label]]) =>
       `<button type="button" data-admin="${id}" ${id === page ? 'aria-current="page"' : ''}>${icon(key, 17)}${label}</button>`,
   )
   .join('')}</div>`
  for (const key of Object.keys(sections)) on('[data-admin="' + key + '"]', () => navigate(key))
}
function applied(page) {
  location.replace('/?admin=' + page)
}
export async function branding() {
  const config = await api('admin/branding')
  if (state.page !== 'branding') return
  $('#main').innerHTML =
    titleBar('Название и логотип', 'Оформление CRM для всей команды') +
    `<div class="adminPair"><form class="panel pad stack" id="brandingForm">
 ${input('Название CRM', 'name', config.name, 'required maxlength="64" autocomplete="off"')}
 <label>Логотип<input name="logo" type="file" accept="image/png,image/jpeg,image/webp"></label>
 <small>PNG, JPEG или WebP до 4 МБ. Для значка приложения лучше выбрать квадратный логотип.</small>
 ${config.custom ? check('remove', 'Вернуть стандартный логотип', false) : ''}
 <div class="actions">${btn('standard', '', 'По умолчанию')}${submit('Сохранить')}</div></form>
 <section class="panel pad stack"><h2>Предпросмотр</h2>
 <div class="brandSample"><div class="brand"><img width="40" height="40" alt=""><span></span></div></div>
 <small>Название и логотип видны на странице входа, в меню и по гостевым ссылкам. Для документов используется отдельный логотип в настройках PDF.</small></section></div>`
  const f = $('#brandingForm').elements
  let preview
  function update() {
    $('.brandSample span').textContent = f.name.value.trim() || 'Название CRM'
    $('.brandSample img').src = f.remove?.checked ? '/static/mark.svg' : preview || logoURL
  }
  f.name.oninput = update
  if (f.remove) f.remove.onchange = update
  f.logo.onchange = () => {
    if (preview) URL.revokeObjectURL(preview)
    preview = null
    const file = f.logo.files[0]
    if (file) {
      if (file.size > 4194304) {
        f.logo.value = ''
        toast('Логотип должен весить до 4 МБ', true)
      } else {
        preview = URL.createObjectURL(file)
        if (f.remove) f.remove.checked = false
      }
    }
    update()
  }
  on('#standard', () => {
    f.name.value = 'PrintCRM'
    f.logo.value = ''
    if (f.remove) f.remove.checked = true
    f.logo.onchange()
  })
  update()
  bindForm(async (d, form) => {
    const data = new FormData(form)
    data.set('version', config.version)
    if (f.remove?.checked) {
      data.set('remove', '1')
      data.delete('logo')
    }
    if (!f.logo.files.length) data.delete('logo')
    const response = await fetch('/api/admin/branding', {
      method: 'PUT',
      body: data,
      headers: { 'X-PrintCRM': '1' },
    })
    if (!response.ok) throw Error((await response.json()).error)
    applied('branding')
  }, '#brandingForm')
}
export async function yandex() {
  const config = await api('admin/yandex')
  if (state.page !== 'yandex') return
  const secure = location.protocol === 'https:' || ['localhost', '127.0.0.1'].includes(location.hostname)
  const base = config.origin || (secure ? location.origin : '')
  $('#main').innerHTML =
    titleBar('Вход через Яндекс ID', 'Вход по логину и паролю доступен всегда') +
    `<div class="adminPair"><form class="panel pad stack" id="yandexForm">
 <div class="line"><h2><b class="yaLogo">Я</b> Яндекс ID</h2><span class="badge ${config.enabled ? 'green' : 'mute'}">${config.enabled ? 'Включён' : 'Выключен'}</span></div>
 ${check('enabled', 'Разрешить вход через Яндекс', config.enabled)}
 ${input('Адрес CRM', 'origin', base, 'type="url" autocomplete="off" placeholder="https://print.example.ru"')}
 <label>Redirect URI для Яндекса<div class="copyLine"><input readonly id="redirectURI"><button type="button" id="copyURI" aria-label="Копировать адрес">${icon('copy')}</button></div></label>
 ${input('Client ID приложения', 'client_id', config.client_id, 'autocomplete="off" maxlength="128"')}
 <small id="yaOrigin"></small>
 <small>При выключении входа сеансы Яндекс ID завершатся. Привязки сохранятся.</small>
 ${submit('Сохранить')}</form>
 <section class="panel pad stack"><h2>Как подключить</h2>
 <ol><li>Укажите адрес CRM с HTTPS без пути и скопируйте Redirect URI.</li>
 <li>Создайте <a href="https://oauth.yandex.ru/client/new/id/" target="_blank" rel="noopener noreferrer">приложение Яндекс ID ↗</a> для веб-сервиса и вставьте Redirect URI. Достаточно доступа к профилю. Если HTTPS обслуживает прокси, установите PRINTCRM_SECURE=1 на сервере.</li>
 <li>Перенесите Client ID в форму и включите вход. Для обмена кодом используется PKCE.</li>
 <li>Войдите по паролю и откройте «Мой профиль → Яндекс ID». Привяжите свой аккаунт. Каждый сотрудник делает это самостоятельно.</li></ol>
 <p>Новые пользователи автоматически не создаются. Проверка TOTP и права доступа сохраняются.</p></section></div>`
  const f = $('#yandexForm').elements
  function update() {
    const origin = f.origin.value.trim().replace(/\/+$/, '')
    $('#redirectURI').value = origin ? origin + '/auth/yandex/callback' : ''
    $('#copyURI').disabled = !origin
    f.origin.required = f.client_id.required = f.enabled.checked
    $('#yaOrigin').textContent = !secure
      ? 'На этом HTTP-адресе кнопка входа не появится. Для сети настройте HTTPS и PRINTCRM_SECURE=1.'
      : origin !== location.origin
        ? 'Кнопка входа появится только по указанному адресу.'
        : ''
  }
  f.enabled.onchange = f.origin.oninput = update
  update()
  on('#copyURI', async () => {
    try {
      await navigator.clipboard.writeText($('#redirectURI').value)
      toast('Адрес скопирован')
    } catch {
      $('#redirectURI').select()
      if (document.execCommand('copy')) toast('Адрес скопирован')
    }
  })
  bindForm(async (d) => {
    await api('admin/yandex', 'PUT', {
      enabled: !!d.enabled,
      origin: d.origin,
      client_id: d.client_id,
      version: config.version,
    })
    applied('yandex')
  }, '#yandexForm')
}
