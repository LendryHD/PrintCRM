import { crmName } from './ui.js'
import { toolsFor } from './production.js'
import {
  $,
  $$,
  api,
  app,
  bindForm,
  brand,
  btn,
  can,
  check,
  dialog,
  esc,
  fileUrl,
  footer,
  icon,
  input,
  modal,
  on,
  run,
  size,
  small,
  stamp,
  state,
  titleBar,
  toast,
} from './ui.js'
import { postSharing } from './projects.js'

const kinds = { manual: 'Мануал', note: 'Заметка' }
const icons = { manual: 'book', note: 'note' }
const blockNames = {
  text: 'Текст',
  heading: 'Подзаголовок',
  quote: 'Выноска',
  video: 'YouTube / RUTUBE',
  file: 'Файл',
}
let activeTab = 'all',
  query = ''

function player(f, src) {
  return `<div class="movie"><video controls ${state.readonlyFiles ? 'controlslist="nodownload"' : ''} playsinline preload="metadata" src="${src}?preview=1" aria-label="${esc(f.name)}"></video>
    <div class="videoBar"><button type="button" data-seek="-10">−10 с</button><button type="button" data-seek="10">+10 с</button>
    <select aria-label="Скорость воспроизведения">${[0.5, 0.75, 1, 1.25, 1.5, 1.75, 2].map((rate) => `<option value="${rate}" ${rate === 1 ? 'selected' : ''}>${rate}×</option>`).join('')}</select>
    ${state.readonlyFiles ? '' : `<a download href="${src}" title="Скачать видео">${icon('download')} ${size(f.size)}</a>`}</div></div>`
}
function media(f) {
  const src = fileUrl(f.id)
  if (f.mime?.startsWith('video/')) return player(f, src)
  if (f.mime?.startsWith('image/'))
    return `<a href="${src}?preview=1" rel="noopener" target="_blank"><img loading="lazy" src="${src}?preview=1" alt="${esc(f.name)}"></a>`
  if (state.readonlyFiles) return `<span>${esc(f.name)} · скачивание закрыто</span>`
  return `<a class="docItem" href="${src}" download>${icon('attach', 24)}<div class="grow"><b>${esc(f.name)}</b><small>${size(f.size)}</small></div>${icon('download')}</a>`
}
function blockHTML(b, files) {
  if (b.type === 'heading') return `<h2>${esc(b.text)}</h2>`
  if (b.type === 'quote') return `<blockquote>${esc(b.text)}</blockquote>`
  if (b.type === 'text') return `<p>${esc(b.text)}</p>`
  const caption = b.text ? `<figcaption>${esc(b.text)}</figcaption>` : ''
  if (b.type === 'video') {
    const yt = b.url.startsWith('https://www.youtube-nocookie.com/')
    const source =
      (yt ? 'https://www.youtube.com/watch?v=' : 'https://rutube.ru/video/') + b.url.split('/').pop()
    return `<figure><iframe loading="lazy" src="${esc(b.url)}" title="${esc(b.text || 'Видеоплеер')}" referrerpolicy="strict-origin"
      allow="autoplay; encrypted-media; picture-in-picture; fullscreen"></iframe>
      ${caption}<a href="${esc(source)}" rel="noopener noreferrer" target="_blank" class="watch">Открыть на ${yt ? 'YouTube' : 'RUTUBE'} ↗</a></figure>`
  }
  const f = files.find((item) => item.id === b.file_id)
  if (f) return `<figure>${media(f)}${caption}</figure>`
  return ''
}

export function article(post) {
  return `<article class="article">
    <span class="articleType">${icon(icons[post.kind])}${kinds[post.kind]}</span>
    <h1>${esc(post.title)}</h1>
    ${post.blocks.map((b) => blockHTML(b, post.files)).join('')}
    <div class="byline"><span class="avatar">${esc(post.author[0].toUpperCase())}</span>
      <div><b>${esc(post.author)}</b><small>${stamp(post.created)}${stamp(post.created) !== stamp(post.updated) ? ' · Изменено ' + stamp(post.updated) : ''}</small></div></div></article>`
}
function players(root) {
  $$('.movie', root).forEach((movie) => {
    const v = $('video', movie)
    $$('[data-seek]', movie).forEach(
      (btn) =>
        (btn.onclick = () => {
          v.currentTime = Math.max(
            0,
            Math.min(v.duration || Infinity, v.currentTime + Number(btn.dataset.seek)),
          )
        }),
    )
    $('select', movie).onchange = (e) => (v.playbackRate = Number(e.target.value))
    v.onerror = () => {
      if (!$('.formatError', movie))
        movie.insertAdjacentHTML(
          'beforeend',
          '<small class="formatError">Браузер не смог воспроизвести это видео. Попробуйте скачать файл.</small>',
        )
    }
  })
}
export function publicPost(post) {
  document.title = post.title + ' · ' + crmName
  app.innerHTML = `<div class="guestHeader">${brand}<span>Только просмотр</span></div><main class="panel reader">${article(post)}</main>`
  players(app)
}

export async function viewPost(id) {
  const post = await api('posts/' + id)
  dialog(
    kinds[post.kind],
    article(post) +
      '<div id="postTools" class="pad"></div>' +
      (post.mine
        ? `<footer>${small('removePost', 'delete', 'Удалить публикацию')}<span class="spacer"></span>
    ${btn('sharePost', 'link', 'Поделиться')}${btn('editPost', 'edit', 'Изменить', 'primary')}</footer>`
        : ''),
    true,
  )
  modal.classList.add('readerDialog')
  modal.onclose = () => {
    $$('video,iframe', modal).forEach((v) => v.remove())
    modal.onclose = null
  }
  players(modal)
  toolsFor('#postTools', 'posts', id)
  on('#sharePost', () => postSharing(post, postsPage))
  on('#editPost', () => compose(post))
  on('#removePost', async () => {
    if (!confirm('Удалить публикацию вместе с файлами и отключить ссылку?')) return
    await api('posts/' + id, 'DELETE', { version: post.version })
    modal.close()
    await postsPage()
    toast('Публикация удалена')
  })
}

function upload(file, progress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('PUT', '/api/posts/uploads?name=' + encodeURIComponent(file.name))
    xhr.setRequestHeader('X-PrintCRM', '1')
    xhr.responseType = 'json'
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) progress.value = (100 * e.loaded) / e.total
    }
    xhr.onload = () =>
      xhr.status === 200
        ? resolve(xhr.response)
        : reject(Error(xhr.response?.error || 'Не удалось загрузить файл'))
    xhr.onerror = () => reject(Error('Загрузка прервалась'))
    xhr.send(file)
  })
}

function compose(post) {
  const blocks = post.id ? structuredClone(post.blocks) : [{ type: 'text', text: '' }]
  const files = [...(post.files || [])]
  const isManual = post.kind === 'manual'
  const title = post.id ? 'Редактирование' : isManual ? 'Новый мануал' : 'Новая заметка'
  let insertAt = null,
    loading = false,
    saved = false,
    dirty = false
  dialog(
    title,
    `<form id="composer"><div class="pad stack">
     ${input('Название', 'title', post.title, `required maxlength="200" placeholder="${isManual ? 'Например, Печать белым цветом' : 'Заголовок заметки'}"`)}
     <div id="blocks"></div>
     <div class="blockTools">
       ${btn('addText', 'note', 'Текст')}${btn('addHeading', 'label', 'Подзаголовок')}${btn('addQuote', 'quote', 'Выноска')}
       ${btn('addVideo', 'video', 'YouTube / RUTUBE')}
       ${can('upload') ? btn('pickFiles', 'attach', 'Видео и файлы') + '<input type="file" id="postFiles" hidden multiple>' : ''}
     </div>
     <section id="fileProgress" hidden><small></small><progress max="100"></progress></section>
     <small>Порядок блоков меняется стрелками. ${can('upload') ? 'Для своего видео выберите MP4 или WebM. Можно вставить скриншот из буфера обмена. Предел на файл — ' + size(state.me.file_limit) + '.' : ''}</small>
     ${check('team', 'Показывать всем пользователям CRM', post.team)}
     <small>Доступ без входа настраивается отдельно через «Поделиться».${post.id ? ' Изменения будут видны и по уже выданной ссылке.' : ''}</small>
    </div>${footer('Сохранить', btn('previewPost', 'eye', 'Просмотр'))}</form>`,
    true,
  )
  modal.classList.add('composer')
  const form = $('#composer')
  form.oninput = () => (dirty = true)
  function leave() {
    if (!loading && (!dirty || confirm('Закрыть без сохранения изменений?'))) modal.close()
  }
  modal.oncancel = (e) => {
    e.preventDefault()
    leave()
  }
  modal.onclose = () => {
    modal.onclose = null
    modal.onpaste = null
    if (!saved) for (const f of files.filter((f) => f.staged)) api('files/' + f.id, 'DELETE').catch(() => {})
  }
  function block(b, i) {
    let content = ''
    if (b.type === 'video') {
      content = input(
        'Ссылка на ролик',
        'url' + i,
        b.url,
        'required maxlength="1500" placeholder="https://…" data-field="url"',
      )
    } else if (b.type === 'file') {
      const f = files.find((f) => f.id === b.file_id)
      content = `<div class="fileSummary">${icon(f.mime?.startsWith('video/') ? 'video' : 'attach')}<b>${esc(f.name)}</b> · ${size(f.size)}</div>`
    }
    if (['video', 'file'].includes(b.type)) {
      content += input(
        'Подпись',
        'caption' + i,
        b.text,
        'maxlength="500" placeholder="Необязательно" data-field="text"',
      )
    } else if (b.type === 'heading') {
      content = input('Подзаголовок', 'heading' + i, b.text, 'required maxlength="200" data-field="text"')
    } else
      content = `<textarea aria-label="${blockNames[b.type]}" placeholder="${b.type === 'quote' ? 'Важная мысль' : 'Введите текст…'}" data-field="text" rows="${b.type === 'quote' ? 2 : 5}" maxlength="30000">${esc(b.text)}</textarea>`
    return `<section class="block" data-index="${i}"><div class="line"><small>${i + 1} · ${blockNames[b.type]}</small>
      <div class="rowActions">${i ? small('raise' + i, 'up', 'Переместить выше') : ''}${i < blocks.length - 1 ? small('lower' + i, 'down', 'Переместить ниже') : ''}
      ${small('insert' + i, 'plus', 'Вставить блок ниже')}${small('cut' + i, 'close', 'Убрать блок')}</div></div>
      ${content}<div id="after${i}" class="blockTools" hidden></div></section>`
  }
  function draw(focusIndex) {
    $('#blocks').innerHTML = blocks.map(block).join('')
    $$('.block', form).forEach((el, i) => {
      $$('[data-field]', el).forEach(
        (inp) => (inp.oninput = () => (blocks[i][inp.dataset.field] = inp.value)),
      )
      function move(to) {
        dirty = true
        blocks.splice(to, 0, blocks.splice(i, 1)[0])
        draw(to)
      }
      on('#raise' + i, () => move(i - 1))
      on('#lower' + i, () => move(i + 1))
      on('#cut' + i, () => {
        dirty = true
        blocks.splice(i, 1)
        draw()
      })
      on('#insert' + i, () => {
        const t = $('#after' + i)
        t.hidden = !t.hidden
        t.innerHTML = Object.entries(blockNames)
          .filter(([k]) => k !== 'file' || can('upload'))
          .map(([k, v]) => btn('insert' + i + k, 'plus', v))
          .join('')
        Object.keys(blockNames).forEach((k) => on('#insert' + i + k, () => add(k, i + 1)))
      })
    })
    if (focusIndex !== undefined) {
      const el = $('[data-index="' + focusIndex + '"]', form)
      el?.scrollIntoView({ block: 'center' })
      $('[data-field]', el || form)?.focus({ preventScroll: true })
    }
  }
  function add(type, i = blocks.length) {
    if (loading) return
    if (type === 'file') {
      insertAt = i
      $('#postFiles').click()
      return
    }
    dirty = true
    blocks.splice(i, 0, { type, text: '' })
    draw(i)
  }
  for (const name of ['Text', 'Heading', 'Quote', 'Video']) on('#add' + name, () => add(name.toLowerCase()))
  on('#pickFiles', () => add('file'))
  async function attach(list, position) {
    if (loading) return
    const box = $('#fileProgress')
    loading = true
    box.hidden = false
    $$('button,input,textarea', modal).forEach((el) => (el.disabled = true))
    try {
      for (const file of list) {
        if (!file.size || file.size > state.me.file_limit) throw Error('Проверьте размер файла ' + file.name)
        $('small', box).textContent = 'Загрузка · ' + file.name
        const progress = $('progress', box)
        progress.value = 0
        box.scrollIntoView({ block: 'center' })
        const f = await upload(file, progress)
        files.push({ ...f, staged: true })
        blocks.splice(position++, 0, { type: 'file', file_id: f.id, text: '' })
        dirty = true
      }
    } catch (error) {
      toast(error.message, true)
    } finally {
      loading = false
      box.hidden = true
      $$('button,input,textarea', modal).forEach((el) => (el.disabled = false))
      draw(Math.max(0, position - 1))
    }
  }
  if (can('upload')) {
    $('#postFiles').onchange = (e) => {
      const list = [...e.target.files]
      e.target.value = ''
      attach(list, insertAt ?? blocks.length)
    }
    modal.onpaste = (e) => {
      if (!e.clipboardData.files.length) return
      e.preventDefault()
      const current = e.target.closest('.block')
      attach([...e.clipboardData.files], current ? Number(current.dataset.index) + 1 : blocks.length)
    }
  }
  draw()
  const prepared = () => blocks.filter((b) => !['text', 'quote'].includes(b.type) || b.text.trim())
  on('#previewPost', async () => {
    if (loading || !form.reportValidity()) return
    const draft = await api('posts/preview', 'POST', { id: post.id, blocks: prepared() })
    const now = Math.floor(Date.now() / 1000)
    const preview = {
      ...post,
      blocks: draft.blocks,
      files,
      title: form.elements.title.value,
      author: state.me.name,
      created: post.created || now,
      updated: now,
    }
    const ed = $('#editor')
    ed.innerHTML = `<header><h2>Предпросмотр</h2>${small('endPreview', 'close', 'Вернуться к тексту')}</header>${article(preview)}`
    ed.onclose = () => {
      ed.innerHTML = ''
      ed.onclose = null
    }
    ed.showModal()
    ed.scrollTop = 0
    players(ed)
    on('#endPreview', () => ed.close())
  })
  bindForm(async (d) => {
    if (loading) return
    const useful = prepared()
    const r = await api('posts' + (post.id ? '/' + post.id : ''), post.id ? 'PUT' : 'POST', {
      title: d.title,
      kind: post.kind,
      blocks: useful,
      team: !!d.team,
      version: post.version,
    })
    saved = true
    modal.onclose = null
    for (const f of files)
      if (f.staged && !useful.some((b) => b.file_id === f.id)) api('files/' + f.id, 'DELETE').catch(() => {})
    activeTab = 'all'
    query = ''
    await postsPage()
    await viewPost(r.id)
    toast('Сохранено')
  })
  on('#cancel', leave)
  on('#close', leave)
}

export async function postsPage() {
  const page = state.page,
    manual = page === 'manuals',
    kind = manual ? 'manual' : 'note'
  const posts = (await api('posts')).filter((p) => p.kind === kind)
  if (state.page !== page) return
  const text = manual ? 'Новый мануал' : 'Новая заметка'
  $('#main').innerHTML =
    titleBar(
      manual ? 'Мануалы' : 'Заметки',
      manual ? 'Инструкции, видео и файлы для работы' : 'Личные записи и материалы команды',
      btn('newPost', 'plus', text, 'primary'),
    ) +
    `<div class="controls postFilters"><div class="tabs">${[
      ['all', 'Все'],
      ['mine', 'Мои'],
      ['team', 'Команда'],
    ]
      .map(([id, t]) => `<button data-tab="${id}">${t}</button>`)
      .join('')}</div>
    <div class="search">${icon('search')}<input type="search" placeholder="Название или автор" id="findPosts" value="${esc(query)}"></div></div><section id="postList"></section>`
  const create = () => compose({ kind })
  function render() {
    $$('[data-tab]').forEach((t) => t.classList.toggle('active', t.dataset.tab === activeTab))
    const list = posts.filter(
      (p) =>
        (activeTab === 'all' || p[activeTab]) &&
        (p.title + ' ' + p.author).toLowerCase().includes(query.toLowerCase().trim()),
    )
    $('#postList').innerHTML = list.length
      ? `<div class="gallery grid">${list
          .map(
            (
              p,
            ) => `<section class="panel postCard"><div class="line"><span class="tile ${manual ? 'blue' : 'gold'}">${icon(icons[kind], 24)}</span>
      ${p.mine ? small('link' + p.id, 'link', 'Поделиться') : ''}</div>
      <button class="postName" data-post="${p.id}">${esc(p.title)}</button>
      <div class="postFlags">${p.team ? '<span class="badge green">Команда</span>' : ''}${p.shared ? '<span class="badge blue">По ссылке</span>' : ''}${!p.shared && !p.team ? '<span class="badge mute">Личная запись</span>' : ''}
      ${p.file_count ? `<small>${icon('attach', 15)} ${p.file_count}</small>` : ''}</div>
      <div class="postMeta"><b>${esc(p.author)}</b><small>${stamp(p.created)}</small></div></section>`,
          )
          .join('')}</div>`
      : `<section class="empty"><span class="bigIcon">${icon(icons[kind], 42)}</span><h2>${posts.length ? 'Ничего не найдено' : manual ? 'Создайте первый мануал' : 'Запишите важное'}</h2>
      <p>${posts.length ? 'Поменяйте запрос или фильтр.' : manual ? 'Чередуйте текст, фотографии и видео. Например, опишите печать белым цветом.' : 'Соберите текст и вложения в одной записи.'}</p>${btn('start', 'plus', text, 'primary')}</section>`
    on('#start', create)
    $$('[data-post]').forEach((b) => (b.onclick = run(() => viewPost(+b.dataset.post))))
    list.filter((p) => p.mine).forEach((p) => on('#link' + p.id, () => postSharing(p, postsPage)))
  }
  on('#newPost', create)
  $$('[data-tab]').forEach(
    (b) =>
      (b.onclick = () => {
        activeTab = b.dataset.tab
        render()
      }),
  )
  $('#findPosts').oninput = (e) => {
    query = e.target.value
    render()
  }
  render()
}
