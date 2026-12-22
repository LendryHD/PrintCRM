import { $, $$, btn, icon, esc, small, option, api, state, on, toast } from './ui.js'

const editor = $('#editor')
const tools = {
  select: ['Выбор', 'V', 'Тяните за элемент, чтобы сдвинуть, или за точку на конце, чтобы изменить размер.'],
  room: ['Комната', 'R', 'Потяните от одного угла до противоположного.'],
  wall: ['Стена', 'W', 'Проведите линию. Зажмите Shift для прямой стены по горизонтали или вертикали.'],
  window: ['Окно', 'O', 'Проведите вдоль стены от одного края окна до другого.'],
  door: ['Дверь', 'D', 'Тяните от петель вдоль стены. Сторону открывания можно изменить клавишей F.'],
  opening: ['Проём', 'G', 'Проведите вдоль стены на ширину прохода.'],
  stairs: ['Лестница', 'S', 'Проведите по центру марша в сторону подъёма.'],
  column: ['Колонна', 'C', 'Задайте два противоположных угла опоры.'],
  arrow: ['Стрелка', 'A', 'Проведите от начала в сторону указателя.'],
  pen: ['Карандаш', 'P', 'Рисуйте пальцем или мышью.'],
  label: ['Подпись', 'T', 'Введите подпись и коснитесь нужного места.'],
  pin: ['Рисунок', 'M', 'Коснитесь стены, чтобы поставить или перенести метку рисунка.'],
  erase: ['Ластик', 'E', 'Коснитесь элемента, чтобы удалить его.'],
}
const shortcuts = [
  ['Ctrl + Z', 'Отменить'],
  ['Ctrl + Y', 'Повторить'],
  ['Ctrl + Shift + Z', 'Повторить'],
  ['Ctrl + D', 'Дублировать'],
  ['Del', 'Удалить'],
  ['F', 'Открывание двери'],
  ['X', 'Обратить направление'],
  ['Shift', 'Выровнять линию'],
  ['← ↑ ↓ →', 'Сдвинуть на 1 шаг'],
  ['Shift + стрелки', 'Сдвинуть на 10 шагов'],
  ['Esc', 'Отменить жест или снять выбор'],
  ['Ctrl + Enter', 'Вставить схему'],
]

const presets = {
  window: [80, 0],
  door: [50, 0],
  opening: [60, 0],
  stairs: [0, -100],
  column: [30, 30],
  arrow: [60, 0],
}
const ends = new Set(['wall', 'room', ...Object.keys(presets)])
const directed = new Set(['door', 'stairs', 'arrow'])
const axis = new Set(['wall', 'window', 'door', 'opening', 'stairs', 'arrow'])

function symbol(kind, w) {
  const jambs = `<path d="M0 -6V6M${w} -6V6" stroke-width="3"/>`
  // Mask just the opening, leaving the underlying wall intact for later edits.
  const gap = `<path d="M0 0H${w}" stroke="#fbfdff" stroke-width="9" stroke-linecap="butt"/>`
  if (kind === 'opening') return gap + jambs
  if (kind === 'window')
    return `<rect y="-5" width="${w}" height="10" fill="#d9f1ff" stroke="#367caa" stroke-width="2"/>
    <path d="M0 0H${w}M${w / 2} -5V5" stroke="#367caa" stroke-width="1.7"/>${jambs}`
  if (kind === 'door')
    return (
      gap +
      jambs +
      `<path d="M${w} 0A${w} ${w} 0 0 0 0 -${w}" stroke="#7186a4" stroke-width="2" stroke-dasharray="5 4"/>
    <path d="M0 0V-${w}" stroke="#304462" stroke-width="4"/><circle r="3" stroke="none" fill="#304462"/>`
    )
  if (kind === 'arrow') {
    const head = Math.min(w / 2, 13)
    return `<path d="M0 0H${w}m-${head} -${head * 0.65}L${w} 0l-${head} ${head * 0.65}" stroke-width="3.5" stroke="#335cf3"/>`
  }
  if (kind === 'stairs') {
    const half = Math.min(52, Math.max(12, w * 0.27))
    const steps = Math.max(3, Math.round(w / 10))
    return `<rect y="-${half}" width="${w}" height="${2 * half}" fill="#f3f6fb" stroke-width="2.5"/>
      <path d="${Array.from({ length: steps - 1 }, (_, i) => `M${(w * (i + 1)) / steps} -${half}V${half}`).join('')}" stroke="#91a4bc" stroke-width="1.5"/>
      <path d="M${w * 0.12} 0H${w * 0.88}" stroke="white" stroke-width="6"/>
      <path d="M${w * 0.12} 0H${w * 0.88}l-${Math.min(w / 4, 9)} -6M${w * 0.88} 0l-${Math.min(w / 4, 9)} 6" stroke="#335cf3" stroke-width="2.8"/>`
  }
  return ''
}

function shape({ kind, p, text, flip }, index) {
  const [[x, y], [a, b] = [x, y]] = p
  let content
  if (kind === 'room' || kind === 'column')
    content = `<rect x="${Math.min(x, a)}" y="${Math.min(y, b)}" width="${Math.abs(x - a)}" height="${Math.abs(y - b)}" fill="${kind === 'room' ? 'none' : '#657994'}"/>`
  else if (kind === 'wall') content = `<path d="M${x} ${y}L${a} ${b}"/>`
  else if (kind === 'pen') content = `<polyline points="${p.join(' ')}" fill="none" stroke-width="3"/>`
  else if (kind === 'label')
    content = `<text x="${x}" y="${y}" font-size="21" stroke="none" fill="#192d4a">${esc(text)}</text>`
  else if (kind === 'pin') {
    const dir = y < 45 ? -1 : 1
    content = `<g transform="translate(${x} ${y}) scale(1 ${dir})" stroke-width="2" stroke="white" fill="#3155eb"><circle r="8"/><path d="M0 -3C-26 -28 -15 -44 0 -44S26 -28 0 -3Z"/><circle cy="-28" r="5" fill="white"/></g>`
  } else {
    const angle = (Math.atan2(b - y, a - x) * 180) / Math.PI
    content = `<g transform="translate(${x} ${y}) rotate(${angle}) scale(1 ${flip ? -1 : 1})">${symbol(kind, Math.hypot(a - x, b - y))}</g>`
  }
  return `<g data-index="${index}" data-shape="${kind}">${content}</g>`
}

function strokes(shapes) {
  // Always place openings above walls, and the print marker above the geometry.
  const layers = ['', '', '']
  shapes.forEach((s, i) => {
    const layer = ['wall', 'room'].includes(s.kind) ? 0 : s.kind === 'pin' ? 2 : 1
    layers[layer] += shape(s, i)
  })
  return layers.join('')
}

export function planSvg(plan, gridId = 'dots') {
  return `<svg class="plan" viewBox="0 0 800 480" xmlns="http://www.w3.org/2000/svg"><defs><pattern id="${gridId}" width="20" height="20" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="1.25" fill="#b9c9de"/></pattern></defs>
    <rect width="800" height="480" fill="url(#${gridId})"/>
    <g class="strokes" fill="none" stroke="#304462" stroke-width="5" stroke-linecap="round" stroke-linejoin="round">${strokes(plan)}</g><g class="handles"></g></svg>`
}

function move(s, dx, dy) {
  const delta = [dx, dy]
  for (const [x, y] of s.p) {
    delta[0] = Math.max(-x, Math.min(800 - x, delta[0]))
    delta[1] = Math.max(-y, Math.min(480 - y, delta[1]))
  }
  return { ...s, p: s.p.map(([x, y]) => [x + delta[0], y + delta[1]]) }
}
function valid(s) {
  if (!ends.has(s.kind)) return true
  const [[x, y], [a, b]] = s.p
  return ['room', 'column'].includes(s.kind) ? x !== a && y !== b : x !== a || y !== b
}
function straight([x, y], [a, b]) {
  return Math.abs(a - x) >= Math.abs(b - y) ? [a, y] : [x, b]
}

export function editPlan(initial, siteId, jobId, save, floor = null) {
  const choices = state.allJobs.filter((j) => j.has_plan && j.site_id === siteId && j.id !== jobId)
  let shapes = structuredClone(initial),
    past = [],
    future = [],
    tool = 'room',
    selected = -1,
    drag = null
  const controls = Object.entries(tools)
    .filter(([k]) => !floor || k !== 'pin')
    .map(
      ([k, [name, key]]) =>
        `<button type="button" id="tool-${k}" title="${name} (${key})" aria-keyshortcuts="${key}">${icon(k === 'pen' ? 'edit' : k)}${name}<kbd>${key}</kbd></button>`,
    )
    .join('')
  editor.innerHTML = `<div id="planner">
    <header><h2>Схема помещения</h2><span class="spacer"></span>
      ${small('undo', 'undo', 'Отменить (Ctrl + Z)')}${small('redo', 'redo', 'Повторить (Ctrl + Y)')}
      ${small('clear', 'delete', 'Очистить схему')}${small('showKeys', 'keyboard', 'Горячие клавиши')}
      ${small('planClose', 'close', 'Закрыть без сохранения')}</header>
    <section id="keyGuide" hidden><div class="line"><h3>Горячие клавиши</h3>${small('hideKeys', 'close', 'Скрыть подсказку')}</div>
    <div>${shortcuts.map(([key, name]) => `<div><kbd>${key}</kbd> ${name}</div>`).join('')}</div>
    <small>На Mac вместо Ctrl можно использовать ⌘. Буквы на кнопках работают и в русской раскладке.</small></section>
    <div class="planArea">
      <div class="tools" role="group" aria-label="Инструменты">${controls}</div>
      <div class="drawing">
        <div class="tip"><span id="tip"></span><input aria-label="Текст подписи" maxlength="60" placeholder="Например, вход" id="caption" hidden></div>
        ${planSvg(shapes, 'editorDots')}
        <div class="line editStrip">
          <button type="button" id="wallSize" hidden>Размеры стены</button><small id="pinStatus"></small><span class="spacer"></span>
          ${small('flipDoor', 'flip', 'Сменить сторону открывания (F)')}
          ${small('reverse', 'reverse', 'Обратить направление (X)')}
          ${small('duplicate', 'copy', 'Дублировать (Ctrl + D)')}
          ${small('deleteShape', 'delete', 'Удалить элемент (Del)')}
        </div>
      </div>
    </div>
    <footer>${choices.length ? `<select aria-label="Копировать схему" id="copyPlan"><option value="">Взять схему из…</option>${choices.map((j) => option(j.id, j.title)).join('')}</select>` : ''}
      <span class="spacer"></span>${btn('planCancel', '', 'Отмена')}${btn('planSave', 'check', 'Вставить схему', 'primary')}</footer></div>`
  const root = $('#planner', editor),
    svg = $('.plan', root),
    group = $('.strokes', svg),
    handles = $('.handles', svg)
  if (floor?.image) {
    const bg = document.createElementNS(svg.namespaceURI, 'image')
    bg.setAttribute('href', '/api/floors/' + floor.id + '/image')
    bg.setAttribute('width', 800)
    bg.setAttribute('height', 480)
    bg.setAttribute('opacity', 0.65)
    svg.insertBefore(bg, group)
  }
  $('#wallSize').onclick = () => {
    let shape = shapes[selected]
    const length = prompt('Длина стены, мм', shape.length || '')
    if (length === null) return
    const height = prompt('Высота стены, мм', shape.height || '')
    if (height === null) return
    if ([length, height].some((v) => v && (!Number.isInteger(+v) || +v < 1 || +v > 1000000)))
      return toast('Укажите размеры в миллиметрах', true)
    replace({ ...shape, length: +length || undefined, height: +height || undefined })
  }
  const caption = $('#caption', root)
  svg.setAttribute('tabindex', '0')
  svg.setAttribute('aria-label', 'Поле схемы помещения')
  editor.showModal()
  editor.scrollTop = 0

  function paint() {
    group.innerHTML = strokes(shapes)
    handles.replaceChildren()
    const active = shapes[selected]
    if (active && tool === 'select') {
      const hit = $(`[data-index="${selected}"]`, group)
      const box = hit.getBBox()
      handles.innerHTML =
        `<rect x="${box.x - 5}" y="${box.y - 5}" width="${box.width + 10}" height="${box.height + 10}" rx="4" fill="none" stroke="#4167f4" stroke-dasharray="5 4" stroke-width="1.5" pointer-events="none"/>` +
        (ends.has(active.kind)
          ? active.p
              .map(
                ([x, y], i) =>
                  `<circle data-end="${i}" cx="${x}" cy="${y}" r="7" stroke-width="2.5" stroke="#335cf3" fill="white"/>`,
              )
              .join('')
          : '')
    }
    $('#undo').disabled = !past.length
    $('#redo').disabled = !future.length
    $('#clear').disabled = !shapes.length
    $('#flipDoor').hidden = active?.kind !== 'door'
    $('#reverse').hidden = !directed.has(active?.kind)
    $('#duplicate').hidden = !active || active.kind === 'pin'
    $('#wallSize').hidden = active?.kind !== 'wall'
    $('#wallSize').textContent = active?.length
      ? `${active.length} × ${active.height || '…'} мм`
      : 'Размеры стены'
    $('#deleteShape').hidden = !active
    $('#pinStatus').textContent = active
      ? tools[active.kind][0] +
        (active.kind === 'door' ? ' · Смена открывания' : tool === 'select' ? ' · Выделено' : ' · На схеме')
      : shapes.some((s) => s.kind === 'pin')
        ? 'Место рисунка отмечено'
        : floor
          ? 'Поставьте метки после сохранения этажа'
          : 'Отметьте место инструментом «Рисунок»'
  }
  function change(next, index = -1) {
    if (next.length > 400 || next.reduce((n, s) => n + s.p.length, 0) > 16000) {
      paint()
      toast('Достигнут лимит элементов схемы', true)
      return
    }
    past.push({ shapes, selected })
    if (past.length > 60) past.shift()
    shapes = next
    selected = index
    future = []
    paint()
  }
  function cancelDrag() {
    if (!drag) return
    if (svg.hasPointerCapture(drag.pointer)) svg.releasePointerCapture(drag.pointer)
    drag = null
    paint()
  }
  function history(from, to) {
    if (drag) return cancelDrag()
    if (!from.length) return
    to.push({ shapes, selected })
    const previous = from.pop()
    shapes = previous.shapes
    selected = previous.selected
    paint()
  }
  function choose(k) {
    if (floor && k === 'pin') k = 'select'
    cancelDrag()
    if (k !== 'select') selected = -1
    tool = k
    $$('.tools button', root).forEach((b) => {
      const active = b.id === 'tool-' + k
      b.classList.toggle('selected', active)
      b.setAttribute('aria-pressed', active)
    })
    $('#tip').textContent = tools[k][2]
    caption.hidden = k !== 'label'
    if (k === 'label') caption.focus()
    svg.classList.toggle('erasing', k === 'erase')
    svg.classList.toggle('selecting', k === 'select')
    paint()
  }
  function replace(s) {
    if (!valid(s)) return paint()
    const next = shapes.slice()
    next[selected] = s
    change(next, selected)
  }
  function remove() {
    if (selected >= 0) change(shapes.filter((_, i) => i !== selected))
  }
  function duplicate() {
    const s = shapes[selected]
    if (!s || s.kind === 'pin') return
    const copy = move(s, s.p.some(([x]) => x > 780) ? -20 : 20, s.p.some(([, y]) => y > 460) ? -20 : 20)
    change([...shapes, copy], shapes.length)
    choose('select')
  }
  function reverse() {
    const s = shapes[selected]
    if (!directed.has(s?.kind)) return
    const changed = { ...s, p: [s.p[1], s.p[0]] }
    if (s.kind === 'door') changed.flip = !s.flip
    replace(changed)
  }
  function flip() {
    const s = shapes[selected]
    if (s?.kind === 'door') replace({ ...s, flip: !s.flip })
  }
  for (const k of Object.keys(tools)) if ($('#tool-' + k)) $('#tool-' + k).onclick = () => choose(k)
  $('#undo').onclick = () => history(past, future)
  $('#redo').onclick = () => history(future, past)
  $('#clear').onclick = () => {
    if (shapes.length) change([])
  }
  $('#flipDoor').onclick = flip
  $('#reverse').onclick = reverse
  $('#duplicate').onclick = duplicate
  $('#deleteShape').onclick = remove
  const guide = $('#keyGuide')
  $('#showKeys').onclick = () => {
    guide.hidden = !guide.hidden
  }
  $('#hideKeys').onclick = () => {
    guide.hidden = true
    svg.focus({ preventScroll: true })
  }
  on(
    '#copyPlan',
    async (e) => {
      const id = Number(e.target.value)
      e.target.value = ''
      if (!id || (shapes.length && !confirm('Заменить текущую схему?'))) return
      const job = await api('jobs/' + id)
      if (!editor.open || !root.isConnected) return
      change(job.plan.filter((s) => s.kind !== 'pin'))
      choose('pin')
    },
    'change',
  )

  function point(e, step = 1) {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse())
    return [p.x, p.y].map((n, i) => Math.min(i ? 480 : 800, Math.max(0, Math.round(n / step) * step)))
  }
  function insert(item) {
    const next = item.kind === 'pin' ? shapes.filter((s) => s.kind !== 'pin') : shapes.slice()
    change([...next, item], next.length)
  }
  svg.onpointerdown = (e) => {
    if (!e.isPrimary || e.button !== 0 || drag) return
    e.preventDefault()
    svg.focus({ preventScroll: true })
    let hit = e.target.closest('[data-index]')
    const endpoint = e.target.closest('[data-end]')
    // Thin walls can be less than three screen pixels wide on a phone.
    if (!hit && !endpoint && e.pointerType === 'touch' && (tool === 'select' || tool === 'erase')) {
      for (const distance of [2, 4, 6, 8]) {
        for (const [dx, dy] of [
          [0, 1],
          [1, 0],
          [0, -1],
          [-1, 0],
        ]) {
          const item = document
            .elementFromPoint(e.clientX + dx * distance, e.clientY + dy * distance)
            ?.closest('[data-index]')
          if (item && group.contains(item)) {
            hit = item
            break
          }
        }
        if (hit) break
      }
    }
    const pos = point(e)
    if (tool === 'erase') {
      if (hit) change(shapes.filter((_, i) => i !== Number(hit.dataset.index)))
      return
    }
    if (tool === 'pin') return insert({ kind: tool, p: [pos] })
    if (tool === 'label') {
      const text = caption.value.trim()
      if (!text) {
        caption.focus()
        return toast('Сначала введите подпись', true)
      }
      insert({ kind: tool, p: [pos], text })
      caption.value = ''
      return
    }
    if (tool === 'select') {
      if (!endpoint) selected = hit ? Number(hit.dataset.index) : -1
      paint()
      if (selected < 0) return
      drag = {
        mode: endpoint ? 'resize' : 'move',
        end: endpoint ? Number(endpoint.dataset.end) : null,
        start: pos,
        shape: shapes[selected],
      }
    } else {
      const start = point(e, tool === 'pen' ? 1 : 10)
      drag = { mode: 'draw', start, shape: { kind: tool, p: [start, start] } }
    }
    drag.pointer = e.pointerId
    svg.setPointerCapture(e.pointerId)
  }
  function update(e) {
    const { mode, shape: s, start, end } = drag
    const [x, y] = point(e)
    if (mode === 'move') return move(s, x - start[0], y - start[1])
    if (mode === 'resize') {
      const p = s.p.slice()
      p[end] = e.shiftKey && axis.has(s.kind) ? straight(p[1 - end], [x, y]) : [x, y]
      return { ...s, p }
    }
    if (tool === 'pen') {
      const [a, b] = s.p.at(-1)
      if (Math.hypot(x - a, y - b) >= 2 && s.p.length < 16000) s.p.push([x, y])
    } else {
      const dest = point(e, 10)
      s.p[1] = e.shiftKey && axis.has(s.kind) ? straight(start, dest) : dest
    }
    return s
  }
  svg.onpointermove = (e) => {
    if (!drag || drag.pointer !== e.pointerId) return
    const draft = update(e)
    handles.replaceChildren()
    const preview = shapes.slice()
    preview[drag.mode === 'draw' ? preview.length : selected] = draft
    group.innerHTML = strokes(preview)
  }
  svg.onpointerup = (e) => {
    if (!drag || drag.pointer !== e.pointerId) return
    const s = update(e)
    const {
      mode,
      start: [x, y],
    } = drag
    drag = null
    if (mode !== 'draw') {
      if (JSON.stringify(s.p) === JSON.stringify(shapes[selected].p)) return paint()
      return replace(s)
    }
    if (s.p.length === 2 && x === s.p[1][0] && y === s.p[1][1]) {
      if (!presets[tool]) return paint()
      const [dx, dy] = presets[tool]
      s.p[1] = [x + dx > 800 ? x - dx : x + dx, y + dy > 480 || y + dy < 0 ? y - dy : y + dy]
    }
    if (!valid(s)) return paint()
    insert(s)
  }
  svg.onpointercancel = svg.onlostpointercapture = cancelDrag

  function close() {
    cancelDrag()
    if (
      JSON.stringify(shapes) === JSON.stringify(initial) ||
      confirm('Закрыть схему без сохранения изменений?')
    )
      editor.close()
  }
  function apply() {
    cancelDrag()
    save(shapes)
    editor.close()
  }
  $('#planClose').onclick = $('#planCancel').onclick = close
  $('#planSave').onclick = apply
  const bindings = new AbortController()
  const options = { signal: bindings.signal }
  editor.addEventListener('close', () => bindings.abort(), { once: true })
  editor.addEventListener(
    'cancel',
    (e) => {
      e.preventDefault()
      close()
    },
    options,
  )
  document.addEventListener(
    'keydown',
    (e) => {
      if (!editor.open || !root.isConnected || e.isComposing || e.altKey || e.defaultPrevented) return
      const key = e.code || e.key
      if (key === 'Escape') {
        e.preventDefault()
        if (!guide.hidden) guide.hidden = true
        else if (drag) cancelDrag()
        else if (selected >= 0) {
          selected = -1
          paint()
        } else if (tool !== 'select') choose('select')
        else close()
        return
      }
      if (e.target.closest('input, textarea, select, [contenteditable]')) return
      const modifier = e.ctrlKey || e.metaKey
      if (modifier) {
        const redo = key === 'KeyY' || (key === 'KeyZ' && e.shiftKey)
        if (redo) history(future, past)
        else if (key === 'KeyZ') history(past, future)
        else if (key === 'KeyD') {
          if (!drag && !e.repeat) duplicate()
        } else if (key === 'Enter') {
          if (!drag && !e.repeat) apply()
        } else return
        e.preventDefault()
        return
      }
      if (drag) return
      const shortcut = Object.keys(tools).find((k) => key === 'Key' + tools[k][1])
      const arrows = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }
      if (shortcut) choose(shortcut)
      else if (key === 'Delete' || key === 'Backspace') remove()
      else if (key === 'KeyF') flip()
      else if (key === 'KeyX') reverse()
      else if (arrows[key] && selected >= 0) {
        const [dx, dy] = arrows[key],
          step = e.shiftKey ? 10 : 1
        replace(move(shapes[selected], dx * step, dy * step))
      } else return
      e.preventDefault()
    },
    options,
  )
  choose(tool)
}
