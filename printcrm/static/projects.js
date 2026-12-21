import {
  $,
  $$,
  api,
  area,
  below,
  bindForm,
  btn,
  check,
  dialog,
  esc,
  footer,
  icon,
  input,
  modal,
  on,
  option,
  projectBy,
  projectChoices,
  projectPath,
  run,
  small,
  state,
  submit,
  titleBar,
  toast,
} from './ui.js'

const labels = { viewer: 'Просмотр', editor: 'Редактирование', owner: 'Владелец' }
const picked = new Set(),
  folded = new Set()
function visibility(p) {
  if (p.role !== 'owner') return esc(p.author)
  if (p.link) return 'Открыт по ссылке'
  for (let parent = projectBy(p.parent_id); parent; parent = projectBy(parent.parent_id)) {
    if (parent.link?.subtree) return 'По ссылке родителя'
  }
  return 'Для участников'
}
function projectForm(project, refresh, parent = null) {
  const cur = project?.parent_id || parent
  dialog(
    project ? 'Изменить проект' : parent ? 'Вложенный проект' : 'Новый проект',
    `<form>
    <div class="pad stack">${input('Название проекта', 'name', project?.name, 'required maxlength="160" placeholder="Например, Печать" autofocus')}
    <label>Родительский проект<select name="parent_id">${projectChoices(cur, (p) => p.role === 'owner' && (!project || !below(p.id, project.id)), 'Без родителя')}</select></label>
    <small id="parentInfo"></small>
    <label>Описание<textarea rows="4" name="description" maxlength="4000" placeholder="Какие работы входят в проект">${esc(project?.description)}</textarea></label>
    </div>${footer(project ? 'Сохранить' : 'Создать проект', project ? small('delProject', 'delete', 'Удалить пустой проект') : '')}</form>`,
  )
  const parentField = $('[name=parent_id]', modal)
  function info() {
    $('#parentInfo').textContent = parentField.value
      ? 'Участники родителя получат доступ. Если родитель опубликован вместе с вложенными проектами, эта ветка тоже будет видна по его ссылке.'
      : project
        ? 'У проекта сохранятся собственные участники и ссылка.'
        : 'Доступ к новому корневому проекту есть только у вас.'
  }
  info()
  parentField.onchange = info
  bindForm(async (data) => {
    const parent_id = +data.parent_id || null
    if (
      project &&
      parent_id !== project.parent_id &&
      !confirm('Переместить проект вместе со всем содержимым? Унаследованные права изменятся.')
    )
      return
    await api('projects' + (project ? '/' + project.id : ''), project ? 'PUT' : 'POST', {
      ...data,
      parent_id,
      version: project?.version,
    })
    modal.close()
    await refresh()
    toast(project ? 'Изменения сохранены' : 'Проект создан')
  })
  on('#delProject', async () => {
    if (!confirm('Удалить проект «' + project.name + '», приглашения и ссылку доступа?')) return
    await api('projects/' + project.id, 'DELETE', { version: project.version })
    modal.close()
    await refresh()
  })
}

async function linkPanel(kind, id, refresh) {
  const route = kind + '/' + id + '/share'
  const project = kind === 'projects'
  let link = await api(route)
  const mount = $('#linkPanel')
  if (!mount) return
  function render() {
    const url = link.enabled ? location.origin + '/s/' + link.token : ''
    mount.innerHTML = `<div class="line"><h3>${icon('link')} Доступ по ссылке</h3><span class="badge ${link.enabled ? 'green' : 'mute'}">${link.enabled ? 'Открыт' : 'Закрыт'}</span></div>
      <p>Любой получатель сможет просматривать ${project ? 'объекты, карточки и схемы' : 'публикацию и все её вложения'} без входа. Изменения появятся сразу.</p>
      ${
        link.enabled
          ? `<div class="copyLine"><input aria-label="Ссылка для просмотра" id="linkValue" readonly value="${esc(url)}">${btn('copy', 'copy', 'Копировать')}</div>
      <a href="${esc(url)}" target="_blank" rel="noopener noreferrer">Открыть как гость ↗</a>`
          : ''
      }
      ${
        project
          ? `<div class="checks soft">${check('subtree', 'Включить все вложенные проекты, в том числе будущие', link.subtree)}
        ${check('attachments', 'Разрешить просмотр и скачивание вложений', link.attachments)}</div>`
          : ''
      }
      <div class="actions">${link.enabled ? btn('revoke', 'lock', 'Закрыть доступ', 'danger') + btn('rotate', '', 'Новая ссылка') : ''}
      ${!link.enabled || project ? btn('shareSave', 'link', link.enabled ? 'Сохранить настройки' : 'Создать ссылку', 'primary') : ''}</div>`
    on('#copy', async () => {
      try {
        await navigator.clipboard.writeText(url)
        toast('Ссылка скопирована')
      } catch {
        $('#linkValue').select()
        if (document.execCommand('copy')) toast('Ссылка скопирована')
        else toast('Ссылка выделена. Скопируйте её вручную.')
      }
    })
    $('#linkValue')?.addEventListener('focus', (e) => e.target.select())
    async function update(mode) {
      if (mode === 'rotate' && !confirm('Заменить ссылку? Старая перестанет работать.')) return
      if (mode === 'revoke' && !confirm('Отключить просмотр по этой ссылке?')) return
      link = await api(route, mode === 'revoke' ? 'DELETE' : 'PUT', {
        subtree: !!$('[name=subtree]', mount)?.checked,
        attachments: !!$('[name=attachments]', mount)?.checked,
        rotate: mode === 'rotate',
      })
      render()
      await refresh()
      toast(link.enabled ? 'Ссылка активна' : 'Ссылка отключена')
    }
    on('#shareSave', () => update('save'))
    on('#rotate', () => update('rotate'))
    on('#revoke', () => update('revoke'))
  }
  render()
}

export async function postSharing(post, refresh) {
  dialog(
    'Поделиться публикацией',
    `<section class="pad stack"><h3>${esc(post.title)}</h3>
   <div id="linkPanel" class="stack"></div></section>`,
    true,
  )
  await linkPanel('posts', post.id, refresh)
}

export async function projectSharing(project, refresh) {
  const route = 'projects/' + project.id + '/members'
  const source = []
  for (let p = projectBy(project.parent_id); p; p = projectBy(p.parent_id))
    if (p.link?.subtree) source.push(p.name)
  dialog(
    'Доступ к проекту',
    `<div class="pad stack"><h3>${esc(projectPath(project.id))}</h3>
    ${source.length ? `<p class="notice">Проект также открыт по ссылке родителя «${esc(source.join('», «'))}». Чтобы закрыть доступ через родителя, измените его настройки.</p>` : ''}
    <form class="inviteForm">${input('Логин участника', 'login', '', 'required autocomplete="off" placeholder="Логин в PrintCRM" maxlength="64"')}
    <label>Права<select name="role"><option value="viewer">Просмотр</option><option value="editor">Редактирование</option></select></label>${submit('Пригласить')}</form>
    <small>Приглашение появится в разделе «Проекты». Доступ распространяется на вложенные проекты с учётом системных прав пользователя.</small>
    <div id="members"></div><hr><section class="stack" id="linkPanel"></section></div>`,
    true,
  )
  async function members() {
    const list = await api(route)
    const target = $('#members')
    if (!target) return
    target.innerHTML = list
      .map(
        (
          u,
          i,
        ) => `<div class="member line"><span class="avatar">${esc(u.name[0])}</span><div class="grow"><b>${esc(u.name)}</b>
    <small>${esc(u.login)} · ${u.project_id !== project.id ? 'Из проекта «' + esc(u.source) + '»' : u.accepted ? 'Участник' : 'Приглашение отправлено'}</small></div>
    ${u.project_id === project.id ? `<select aria-label="Права участника" id="grant${i}">${option('viewer', 'Просмотр', u.role)}${option('editor', 'Редактирование', u.role)}</select>${small('remove' + i, 'close', 'Отозвать доступ')}` : labels[u.role]}</div>`,
      )
      .join('')
    list.forEach((u, i) => {
      on('#remove' + i, async () => {
        if (!confirm('Отозвать прямой доступ для ' + u.login + '?')) return
        await api(route + '/' + u.id, 'DELETE')
        await members()
      })
      on(
        '#grant' + i,
        async (e) => {
          await api(route, 'POST', { login: u.login, role: e.target.value })
          await members()
        },
        'change',
      )
    })
  }
  bindForm(async (d, f) => {
    await api(route, 'POST', d)
    f.reset()
    await members()
    toast('Права участника сохранены')
  }, '#modal .inviteForm')
  await Promise.all([members(), linkPanel('projects', project.id, refresh)])
}

function exportDialog() {
  const list = state.projects.filter((p) => picked.has(p.id))
  dialog(
    'Экспорт в Excel',
    `<form><section class="pad stack"><div class="selection">${list.map((p) => `<div>${icon('folder')} ${esc(projectPath(p.id))}</div>`).join('')}</div>
    ${check('subtree', 'Включить вложенные проекты', true)}
    <p>В книге будут листы «Проекты», «Объекты» и «Рисунки». Каждый рисунок попадёт в отчёт один раз. Файлы и изображения в книгу не добавляются.</p></section>
    ${footer('Скачать .xlsx')}</form>`,
  )
  bindForm(async (data) => {
    const response = await fetch('/api/projects/export', {
      method: 'POST',
      headers: { 'X-PrintCRM': '1', 'Content-Type': 'application/json' },
      body: JSON.stringify({ ids: list.map((p) => p.id), subtree: !!data.subtree }),
    })
    if (!response.ok) throw Error((await response.json()).error)
    const url = URL.createObjectURL(await response.blob())
    const a = document.createElement('a')
    a.href = url
    a.download = 'PrintCRM-' + new Date().toISOString().slice(0, 10) + '.xlsx'
    document.body.append(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(url), 60000)
    modal.close()
  })
}

export function projectPage(refresh, open) {
  for (const id of picked) if (!projectBy(id)) picked.delete(id)
  const nodes = state.projects
  const children = (id) => nodes.filter((p) => p.parent_id === id)
  function row(p) {
    const kids = children(p.id)
    const sites = state.allSites.filter((s) => below(s.project_id, p.id))
    const ids = new Set(sites.map((s) => s.id))
    const jobs = state.allJobs.filter((j) => ids.has(j.site_id))
    return `<div class="projectNode">
      <div class="projectRow">
        <input aria-label="Выбрать ${esc(p.name)} для экспорта" type="checkbox" data-pick="${p.id}" ${picked.has(p.id) ? 'checked' : ''}>
        ${kids.length ? `<button class="square fold ${folded.has(p.id) ? 'closed' : ''}" aria-label="Свернуть или развернуть" data-fold="${p.id}">${icon('next')}</button>` : '<span class="indent"></span>'}
        <button data-open="${p.id}" class="projectName grow"><span class="tile ${p.parent_id ? 'purple' : 'blue'}">${icon('folder', 23)}</span>
        <span class="grow"><b>${esc(p.name)}</b><small>${labels[p.role]} · ${visibility(p)}</small>
        ${p.description ? `<small class="projectDesc">${esc(p.description)}</small>` : ''}</span></button>
        <div class="projectTotals"><b>${area(jobs.reduce((sum, j) => sum + j.area, 0))}</b><small>Объекты · ${sites.length}　Рисунки · ${jobs.length}</small></div>
        <div class="rowActions">${p.role === 'owner' ? small('child' + p.id, 'plus', 'Создать вложенный проект') + small('edit' + p.id, 'edit', 'Изменить проект') + small('share' + p.id, 'users', 'Участники и ссылка') : ''}${small('go' + p.id, 'next', 'Открыть проект')}</div>
      </div>
      ${kids.length && !folded.has(p.id) ? `<div class="subtree">${kids.map(row).join('')}</div>` : ''}
    </div>`
  }
  $('#main').innerHTML =
    titleBar(
      'Проекты',
      'Собирайте объекты в проекты и работайте вместе',
      btn('newProject', 'plus', 'Новый проект', 'primary'),
    ) +
    state.invites
      .map(
        (
          inv,
        ) => `<div class="panel invitation line"><div class="grow"><b>Приглашение в «${esc(inv.name)}»</b><small>${esc(inv.author)} · ${labels[inv.role]}</small></div>
    ${btn('decline' + inv.id, '', 'Отклонить')}${btn('accept' + inv.id, 'check', 'Принять', 'primary')}</div>`,
      )
      .join('') +
    (nodes.length
      ? `<div class="line selectBar"><div>${check('all', 'Выбрать все', picked.size === nodes.length)}</div>
     ${btn('export', 'excel', 'Экспорт в Excel', 'excel')}</div>
     <section class="panel tree">${children(null).map(row).join('')}</section>
     <p class="treeHint">Нажмите на проект, чтобы открыть его рисунки. Итоги включают вложенные проекты.</p>`
      : `<section class="empty"><span class="bigIcon">${icon('folder', 42)}</span><h2>Первый проект</h2>
      <p>Например, создайте «Печать» и добавьте в него проекты «Школа» и «Молодёжный центр».</p>
      ${btn('start', 'plus', 'Создать проект', 'primary')}</section>`)
  on('#newProject', () => projectForm(null, refresh))
  on('#start', () => projectForm(null, refresh))
  for (const inv of state.invites)
    for (const mode of ['accept', 'decline'])
      on('#' + mode + inv.id, async () => {
        await api('invitations/' + inv.id, 'POST', { accept: mode === 'accept' })
        await refresh()
      })
  if (!nodes.length) return
  function sync() {
    $('#export').disabled = !picked.size
    $('#export').innerHTML = icon('excel') + 'Экспорт в Excel' + (picked.size ? ' · ' + picked.size : '')
    const all = $('[name=all]')
    all.checked = picked.size === nodes.length
    all.indeterminate = picked.size > 0 && !all.checked
  }
  sync()
  $('[name=all]').onchange = (e) => {
    picked.clear()
    if (e.target.checked) nodes.forEach((p) => picked.add(p.id))
    projectPage(refresh, open)
  }
  on('#export', exportDialog)
  $$('[data-pick]').forEach(
    (el) =>
      (el.onchange = () => {
        picked[el.checked ? 'add' : 'delete'](+el.dataset.pick)
        sync()
      }),
  )
  $$('[data-fold]').forEach(
    (el) =>
      (el.onclick = () => {
        const id = +el.dataset.fold
        folded[folded.has(id) ? 'delete' : 'add'](id)
        projectPage(refresh, open)
      }),
  )
  $$('[data-open]').forEach((el) => (el.onclick = run(() => open(+el.dataset.open))))
  nodes.forEach((p) => {
    on('#child' + p.id, () => projectForm(null, refresh, p.id))
    on('#edit' + p.id, () => projectForm(p, refresh))
    on('#share' + p.id, () => projectSharing(p, refresh))
    on('#go' + p.id, () => open(p.id))
  })
}
