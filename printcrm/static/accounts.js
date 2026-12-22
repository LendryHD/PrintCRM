import { clearDevice } from './device.js'
import {
  $,
  $$,
  app,
  api,
  bindForm,
  brand,
  crmName,
  yandexEnabled,
  btn,
  can,
  check,
  codeInput,
  dialog,
  esc,
  footer,
  icon,
  input,
  modal,
  on,
  option,
  pass,
  rights,
  roles,
  state,
  submit,
  titleBar,
  toast,
  values,
} from './ui.js'

const newPass = () =>
  pass(
    'Новый пароль',
    'new',
    'required minlength="12" placeholder="Не короче 12 символов" autocomplete="new-password"',
  ) + pass('Повторите пароль', 'repeat', 'required minlength="12" autocomplete="new-password"')
const loginLayout = (body) => `<main class="login">
  <div class="cover"><div>${brand}</div><img class="mural" src="/static/wall.svg" alt="">
  <div class="coverCopy"><strong>Настенная печать</strong><p>Планы, макеты и фотографии готовых работ</p></div></div>
  <div class="sign"><section>${brand}${body}</section></div></main>`
const logoutButton = () => btn('logout', 'exit', 'Выйти', 'ghost')
export async function logout() {
  await clearDevice()
  await api('logout', 'POST', {})
  location.reload()
}
export function login(message = '') {
  clearDevice().catch(() => {})
  state.me = null
  modal.close()
  app.innerHTML =
    loginLayout(`<h1>Вход в ${esc(crmName)}</h1>${message ? `<p role="alert" class="red">${esc(message)}</p>` : ''}<p>Введите данные своей учётной записи</p>
  <form class="stack" id="login">${input('Логин', 'login', '', 'required autofocus maxlength="64" autocomplete="username" autocapitalize="off" placeholder="Ваш логин"')}
  ${pass('Пароль', 'password', 'required placeholder="Введите пароль" autocomplete="current-password"')}
  <div id="step" hidden></div>${submit('Войти')}</form>
  ${yandexEnabled ? `<div class="loginExtra"><span>или</span></div><button id="yaLogin" type="button"><b class="yaLogo">Я</b>Войти с Яндекс ID</button>` : ''}`)
  on('#yaLogin', async () => location.assign((await api('yandex/start', 'POST', {})).url))
  on(
    '#login',
    async (e) => {
      const f = e.currentTarget,
        result = await api('login', 'POST', values(f))
      if (result.need_totp) {
        $('#step').hidden = false
        $('#step').innerHTML = codeInput()
        $('[name=code]', f).focus()
        $('button', f).textContent = 'Подтвердить вход'
        return
      }
      location.reload()
    },
    'submit',
  )
}
export function yandexCode() {
  app.innerHTML = loginLayout(
    `<h1>Подтвердите вход</h1><p>Введите код второго фактора из приложения для ${esc(crmName)}.</p><form class="stack" id="yaCode">${codeInput()}${submit('Войти')}</form>${btn('normalLogin', '', 'Войти по паролю', 'ghost')}`,
  )
  bindForm(async (d) => {
    await api('yandex/finish', 'POST', d)
    location.replace('/')
  }, '#yaCode')
  on('#normalLogin', () => location.replace('/'))
}
function changeForm() {
  return `<form id="change" class="stack">${pass('Текущий пароль')}${newPass()}${submit('Сменить пароль')}</form>`
}
function bindPassword() {
  bindForm(async (data) => {
    if (data.new !== data.repeat) throw Error('Пароли не совпадают')
    await api('password', 'POST', data)
    location.reload()
  }, '#change')
}
const startSetup = `<p>Для подключения приложения-аутентификатора подтвердите пароль.</p>
  <form id="start" class="stack">${pass()}${submit('Показать QR-код')}</form>`
function bindSetup() {
  bindForm(async (data) => {
    const result = await api('totp/setup', 'POST', data)
    $('#setup').innerHTML = `<div class="qr"><img src="${result.qr}" alt="QR-код TOTP">
    <p>Отсканируйте код в приложении или введите ключ вручную. Не передавайте его другим людям.</p>
    <code>${esc(result.key)}</code></div>
    <form class="stack" id="enable">${codeInput()}${submit('Подключить TOTP')}</form>`
    bindForm(async (d) => {
      await api('totp/enable', 'POST', d)
      location.reload()
    }, '#enable')
  }, '#start')
}
export function gate() {
  const m = state.me
  if (m.change_password) {
    app.innerHTML = loginLayout(
      `<h1>Смена пароля</h1><p>Замените временный пароль для продолжения.</p>${changeForm()}${logoutButton()}`,
    )
    bindPassword()
  } else if (m.require_totp && !m.totp) {
    app.innerHTML = loginLayout(
      `<h1>Двухфакторный вход</h1><section id="setup">${startSetup}</section>${logoutButton()}`,
    )
    bindSetup()
  } else return false
  on('#logout', logout)
  return true
}
export function profile() {
  const m = state.me
  dialog(
    'Мой профиль',
    `<section class="pad stack"><div class="line"><div><h3>${esc(m.name)}</h3><p>${esc(m.login)} · ${roles[m.role]}</p></div>${logoutButton()}</div>
    ${
      yandexEnabled || m.yandex_linked
        ? `<details id="yaProfile"><summary><b class="yaLogo">Я</b> Яндекс ID · ${m.yandex_linked ? 'привязан' : 'привязать'}</summary>
    <form class="stack" id="yaLink"><p>${m.yandex_linked ? 'При отвязке сеансы, открытые через Яндекс, завершатся.' : 'Введите пароль CRM, затем подтвердите свой аккаунт в Яндексе. Вход по паролю сохранится.'}</p>${pass('Текущий пароль CRM')}${submit(m.yandex_linked ? 'Отвязать Яндекс ID' : 'Привязать Яндекс ID')}</form></details>`
        : ''
    }
    <details open><summary>${icon('shield')} Второй фактор · ${m.totp ? 'подключён' : 'выключен'}</summary>
    <section id="setup">${
      !m.totp
        ? startSetup
        : m.require_totp
          ? '<p>Администратор включил обязательный вход с TOTP.</p>'
          : `<form id="disable" class="stack">${pass()}${codeInput()}<button type="submit" class="danger">Отключить TOTP</button></form>`
    }</section></details>
    <details><summary>Сменить пароль</summary>${changeForm()}</details></section>`,
  )
  bindForm(async (d) => {
    const result = await api('yandex/link', m.yandex_linked ? 'DELETE' : 'POST', d)
    location.assign(result.url || '/')
  }, '#yaLink')
  bindPassword()
  bindSetup()
  bindForm(async (data) => {
    await api('totp/disable', 'POST', data)
    location.reload()
  }, '#disable')
  on('#logout', logout)
}
export async function users() {
  const list = await api('users')
  if (state.page !== 'users') return
  $('#main').innerHTML =
    titleBar(
      'Пользователи',
      'Учётные записи, роли и права доступа',
      btn('addUser', 'plus', 'Добавить пользователя', 'primary'),
    ) +
    `<section class="panel rows">${list
      .map(
        (u, i) => `<button data-user="${i}" class="row">
      <span class="avatar">${esc(u.name[0])}</span><span class="grow"><b>${esc(u.name)}</b><small>${esc(u.login)}${u.id === state.me.id ? ' · Вы' : ''}</small></span>
      <span class="statusText">${roles[u.role]}<small>${u.totp ? 'TOTP включён' : u.require_totp ? 'Требуется TOTP' : 'Без TOTP'}</small></span>
      <span class="badge ${u.active ? 'green' : 'mute'}">${u.active ? 'Активен' : 'Отключён'}</span>${icon('next')}</button>`,
      )
      .join('')}</section>`
  on('#addUser', () => userForm())
  $$('[data-user]').forEach((b) => (b.onclick = () => userForm(list[+b.dataset.user])))
}
function userForm(u = {}) {
  if (u.id === state.me.id) return profile()
  const main = u.login === 'admin',
    role = u.role || 'operator'
  dialog(
    u.id ? 'Учётная запись' : 'Новый пользователь',
    `<form><section class="pad stack">
    ${input('Имя', 'name', u.name, 'required maxlength="100"')}
    ${input('Логин', 'login', u.login, 'required autocomplete="off" maxlength="64" ' + (u.id ? 'readonly' : ''))}
    ${pass(
      u.id ? 'Новый временный пароль (если нужен)' : 'Временный пароль',
      'password',
      'minlength="12" autocomplete="new-password" placeholder="От 12 символов" ' + (u.id ? '' : 'required'),
    )}
    <label>Роль<select name="role">${Object.entries(roles)
      .filter(([k]) => !main || k === 'admin')
      .map(([k, t]) => option(k, t, role))
      .join('')}</select></label>
    <div class="soft stack"><b>Права сверх просмотра</b><div class="checks" id="rights"></div></div>
    ${check('require_totp', 'Требовать двухфакторный вход', u.require_totp)}
    ${u.yandex_linked ? check('reset_yandex', 'Отвязать Яндекс ID', false) : ''}
    ${u.totp ? check('reset_totp', 'Сбросить привязку TOTP', false) : ''}
    ${main ? '' : check('active', 'Разрешить вход', u.id ? u.active : true)}
    <small>При изменении учётной записи её открытые сеансы завершаются.</small>
    </section>${footer()}</form>`,
  )
  function show(role, perms) {
    $('#rights').innerHTML =
      role === 'admin'
        ? 'Полный доступ, включая настройки'
        : Object.entries(rights)
            .map(([k, v]) => check(k, v, perms.includes(k)))
            .join('')
  }
  show(role, u.permissions || state.me.roles[role])
  $('[name=role]').onchange = (e) => show(e.target.value, state.me.roles[e.target.value])
  bindForm(async (d) => {
    await api('users' + (u.id ? '/' + u.id : ''), u.id ? 'PUT' : 'POST', {
      ...d,
      active: main || !!d.active,
      permissions: Object.keys(rights).filter((k) => d[k]),
      require_totp: !!d.require_totp,
      reset_totp: !!d.reset_totp,
      reset_yandex: !!d.reset_yandex,
    })
    modal.close()
    await users()
    toast('Пользователь сохранён')
  })
}
export async function storage() {
  const s = await api('storage'),
    backup = await api('backup')
  if (state.page !== 'storage') return
  $('#main').innerHTML =
    titleBar('Хранилище', 'Где сохранять новые вложения') +
    `<section class="panel settings"><div class="pad stack">
    <div class="line"><h2>${icon('cloud', 24)} MinIO / S3</h2><span class="badge ${s.enabled ? 'green' : 'mute'}">${s.enabled ? 'Подключено' : 'Локально'}</span></div>
    <p>Файлы остальных типов сохраняются на сервере. Смена настроек не переносит существующие вложения.</p>
    <form class="stack" id="storageForm">
    ${check('enabled', 'Сохранять выбранные типы файлов в MinIO', s.enabled)}
    <fieldset id="cloudFields" class="stack">
    ${input('Адрес API', 'endpoint', s.endpoint, 'required type="url" placeholder="https://s3.example.org"')}
    <div class="pair">${input('Бакет', 'bucket', s.bucket, 'required placeholder="printcrm"')}${input('Регион', 'region', s.region || 'us-east-1', 'required')}</div>
    ${input('Расширения файлов', 'extensions', s.extensions, 'required placeholder="tif, tiff"')}
    ${input('Ключ доступа', 'access', '', 'autocomplete="off"')}
    ${pass('Секретный ключ', 'secret', 'autocomplete="new-password"')}
    <small>${s.store_id ? 'Оставьте оба ключа пустыми, чтобы сохранить текущие для этого адреса и бакета. ' : ''}Перед сохранением PrintCRM запишет, прочитает и удалит тестовый объект в папке printcrm/.</small>
    </fieldset>
    ${submit('Сохранить настройки')}</form></div></section>
    <section class="panel pad settings stack"><h2>Копирование базы в MinIO</h2><p>Ежедневно в 03:15 по времени сервера. Без файлов и ключа master.key. Храните ключ отдельно.</p>
    <small>${backup.backup_store ? esc(backup.endpoint) + ' / ' + esc(backup.bucket) + ' · ' + (backup.last_backup ? new Date(backup.last_backup).toLocaleString('ru-RU') : 'Ожидается первая копия') : 'Выключено'}</small>
    <div class="actions">${backup.backup_store ? btn('backupNow', 'cloud', 'Создать сейчас') : ''}${btn('enableBackup', '', '' + (backup.backup_store ? 'Выключить' : 'Включить для текущего бакета'))}</div></section>
    ${s.pending ? `<section class="panel pad settings"><p>Отложено удаление файлов: ${s.pending}</p>${btn('cleanup', 'delete', 'Повторить удаление')}</section>` : ''}`
  on('#enableBackup', async () => {
    await api('backup', 'PUT', { enabled: !backup.backup_store })
    await storage()
  })
  on('#backupNow', async () => {
    await api('backup', 'POST')
    await storage()
    toast('Копия сохранена')
  })
  function toggle() {
    const enabled = $('[name=enabled]').checked
    $('#cloudFields').disabled = $('#cloudFields').hidden = !enabled
    $('#storageForm button').textContent = enabled ? 'Проверить и сохранить' : 'Сохранить локально'
  }
  toggle()
  $('[name=enabled]').onchange = toggle
  bindForm(async (d) => {
    await api('storage', 'PUT', { ...d, enabled: !!d.enabled })
    await storage()
    toast('Настройки сохранены')
  }, '#storageForm')
  on('#cleanup', async () => {
    await api('storage/cleanup', 'POST', {})
    await storage()
  })
}
