import { $, $$, btn, icon, esc, small, option, api, state, on, toast } from './ui.js'

const editor = $('#editor')
const tools = {
  room: 'Комната',
  wall: 'Стена',
  pen: 'Карандаш',
  label: 'Подпись',
  pin: 'Рисунок',
  erase: 'Ластик',
}
const tips = {
  room: 'Потяните от одного угла до противоположного.',
  wall: 'Проведите линию между двумя точками.',
  pen: 'Рисуйте пальцем или мышью.',
  label: 'Введите подпись и коснитесь нужного места.',
  pin: 'Коснитесь стены, чтобы поставить или перенести метку рисунка.',
  erase: 'Коснитесь элемента, чтобы удалить его.',
}

function shape({ kind, p, text }, index) {
  const [[x, y], [a, b] = [x, y]] = p
  let content
  if (kind === 'room')
    content = `<rect x="${Math.min(x, a)}" y="${Math.min(y, b)}" width="${Math.abs(x - a)}" height="${Math.abs(y - b)}" fill="none"/>`
  if (kind === 'wall') content = `<path d="M${x} ${y}L${a} ${b}"/>`
  if (kind === 'pen') content = `<polyline points="${p.join(' ')}" fill="none" stroke-width="3"/>`
  if (kind === 'label')
    content = `<text x="${x}" y="${y}" font-size="21" stroke="none" fill="#192d4a">${esc(text)}</text>`
  if (kind === 'pin')
    content = `<g transform="translate(${x} ${y})" stroke-width="2" stroke="white" fill="#3155eb"><circle r="8"/><path d="M0 -3C-26 -28 -15 -44 0 -44S26 -28 0 -3Z"/><circle cy="-28" r="5" fill="white"/></g>`
  return `<g data-index="${index}">${content}</g>`
}
export function planSvg(plan, gridId = 'dots') {
  return `<svg class="plan" viewBox="0 0 800 480" xmlns="http://www.w3.org/2000/svg"><defs><pattern id="${gridId}" width="20" height="20" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="1.25" fill="#b9c9de"/></pattern></defs><rect width="800" height="480" fill="url(#${gridId})"/><g class="strokes" fill="none" stroke="#304462" stroke-width="5" stroke-linecap="round" stroke-linejoin="round">${plan.map(shape).join('')}</g></svg>`
}
export function editPlan(initial, siteId, jobId, save) {
  const choices = state.jobs.filter((j) => j.has_plan && j.site_id === siteId && j.id !== jobId)
  let shapes = structuredClone(initial),
    past = [],
    future = [],
    tool = 'room',
    draft = null,
    pointer
  editor.innerHTML = `<header><h2>Схема помещения</h2>${small('planClose', 'close', 'Закрыть без сохранения')}</header>
    <div class="planArea"><div class="tools">${Object.entries(tools)
      .map(([k, v]) => btn('tool-' + k, k === 'pen' ? 'edit' : k, v))
      .join('')}
    <span class="spacer"></span>${small('undo', 'undo', 'Отменить действие')}${small('redo', 'redo', 'Повторить')}${small('clear', 'delete', 'Очистить')}</div>
    <div class="tip"><span id="tip"></span><input aria-label="Текст подписи" maxlength="60" placeholder="Например, вход" id="caption" hidden></div>
    ${planSvg(shapes, 'editorDots')}
    <div class="line"><span class="sub" id="pinStatus"></span>${choices.length ? `<select aria-label="Копировать схему" id="copyPlan"><option value="">Взять схему из…</option>${choices.map((j) => option(j.id, j.title)).join('')}</select>` : ''}</div></div>
    <footer>${btn('planCancel', '', 'Отмена')}${btn('planSave', 'check', 'Вставить схему', 'primary')}</footer>`
  editor.showModal()
  const svg = $('.plan', editor),
    group = $('.strokes', svg)
  function paint() {
    group.innerHTML = shapes.map(shape).join('') + (draft ? shape(draft, -1) : '')
    $('#undo').disabled = !past.length
    $('#redo').disabled = !future.length
    $('#clear').disabled = !shapes.length
    $('#pinStatus').textContent = shapes.some((s) => s.kind === 'pin')
      ? 'Место рисунка отмечено'
      : 'Добавьте метку инструментом «Рисунок»'
  }
  function change(next) {
    if (next.length > 400 || next.reduce((n, s) => n + s.p.length, 0) > 16000)
      return toast('Достигнут лимит элементов схемы', true)
    past.push(shapes)
    if (past.length > 60) past.shift()
    shapes = next
    future = []
    paint()
  }
  function choose(k) {
    tool = k
    $$('.tools button', editor).forEach((b) => b.classList.toggle('selected', b.id === 'tool-' + k))
    $('#tip').textContent = tips[k]
    $('#caption').hidden = k !== 'label'
    if (k === 'label') $('#caption').focus()
    svg.classList.toggle('erasing', k === 'erase')
  }
  for (const k of Object.keys(tools)) on('#tool-' + k, () => choose(k))
  on('#undo', () => {
    if (past.length) {
      future.push(shapes)
      shapes = past.pop()
      paint()
    }
  })
  on('#redo', () => {
    if (future.length) {
      past.push(shapes)
      shapes = future.pop()
      paint()
    }
  })
  on('#clear', () => change([]))
  on(
    '#copyPlan',
    async (e) => {
      const id = Number(e.target.value)
      e.target.value = ''
      if (!id || (shapes.length && !confirm('Заменить текущую схему?'))) return
      const job = await api('jobs/' + id)
      change(job.plan.filter((s) => s.kind !== 'pin'))
      choose('pin')
    },
    'change',
  )
  function point(e) {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse())
    const step = ['pen', 'label', 'pin'].includes(tool) ? 1 : 10
    return [p.x, p.y].map((n, i) => Math.min(i ? 480 : 800, Math.max(0, Math.round(n / step) * step)))
  }
  svg.onpointerdown = (e) => {
    if (!e.isPrimary || e.button !== 0) return
    e.preventDefault()
    const pt = point(e)
    if (tool === 'erase') {
      const hit = e.target.closest('[data-index]')
      if (hit) change(shapes.filter((_, i) => i !== Number(hit.dataset.index)))
      return
    }
    if (tool === 'pin') return change([...shapes.filter((s) => s.kind !== 'pin'), { kind: tool, p: [pt] }])
    if (tool === 'label') {
      const text = $('#caption').value.trim()
      if (!text) return toast('Сначала введите подпись', true)
      change([...shapes, { kind: tool, p: [pt], text }])
      $('#caption').value = ''
      return
    }
    pointer = e.pointerId
    svg.setPointerCapture(pointer)
    draft = { kind: tool, p: [pt, pt] }
  }
  svg.onpointermove = (e) => {
    if (!draft || pointer !== e.pointerId) return
    const next = point(e)
    if (tool === 'pen') {
      const [x, y] = draft.p.at(-1)
      if (Math.hypot(x - next[0], y - next[1]) >= 2 && draft.p.length < 16000) draft.p.push(next)
    } else draft.p[1] = next
    paint()
  }
  svg.onpointerup = (e) => {
    if (!draft || pointer !== e.pointerId) return
    svg.onpointermove(e)
    const s = draft
    draft = null
    if (s.p[0].join() === s.p.at(-1).join() && s.p.length === 2) return paint()
    change([...shapes, s])
  }
  svg.onpointercancel = () => {
    draft = null
    paint()
  }
  on('#planClose', () => editor.close())
  on('#planCancel', () => editor.close())
  on('#planSave', () => {
    save(shapes)
    editor.close()
  })
  paint()
  choose(tool)
}
