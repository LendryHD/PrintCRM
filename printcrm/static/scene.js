import { planSvg } from './plan.js'
import { colors } from './ui.js'

// Orthographic projection. Each floor has its own textured plane and vertical faces.
export function scene(canvas, floors, jobs, pick) {
  const ctx = canvas.getContext('2d')
  let yaw = -0.48,
    pitch = 0.72,
    zoom = 1,
    panX = 0,
    panY = 0,
    mode = true,
    shown = floors,
    focus = 0,
    drag,
    markers = [],
    scale = 1,
    frame
  const textures = new Map(),
    art = new Map()
  let highlighted = ''
  const drawSoon = () => {
    cancelAnimationFrame(frame)
    frame = requestAnimationFrame(draw)
  }
  for (const f of floors) {
    const line = new Image(),
      bg = new Image()
    line.onload = bg.onload = drawSoon
    line.src =
      'data:image/svg+xml;charset=utf-8,' +
      encodeURIComponent(planSvg(f.plan).replace('<svg ', '<svg width="1600" height="960" '))
    if (f.image) bg.src = '/api/floors/' + f.id + '/image?v=' + f.version
    textures.set(f, { line, bg })
  }
  function draw() {
    if (!canvas.isConnected) return
    ctx.textAlign = 'left'
    const w = canvas.clientWidth,
      h = canvas.clientHeight,
      d = Math.min(devicePixelRatio, 2)
    canvas.width = w * d
    canvas.height = h * d
    ctx.scale(d, d)
    const c = Math.cos(mode ? yaw : 0),
      s = Math.sin(mode ? yaw : 0),
      v = mode ? Math.sin(pitch) : 1,
      u = mode ? Math.cos(pitch) : 0
    const gap = 220
    scale =
      Math.min(
        (w - 42) / (Math.abs(c) * 800 + Math.abs(s) * 480),
        (h - 54) / (v * (Math.abs(s) * 800 + Math.abs(c) * 480) + u * (92 + (shown.length - 1) * gap)),
      ) * zoom
    if (scale <= 0) return
    const cx = w / 2 + panX,
      cy = h / 2 + panY + u * 35 * scale
    const project = (x, y, z) => [
      cx + scale * ((x - 400) * c - (y - 240) * s),
      cy + scale * (((x - 400) * s + (y - 240) * c) * v - z * u),
    ]
    markers = []
    shown.forEach((f, i) => {
      const z = (i - (shown.length - 1) / 2) * gap
      const pt = (x, y, dz = 0) => project(x, y, z + dz)
      ctx.save()
      ctx.translate(...pt(0, 0))
      ctx.transform(c * scale, s * v * scale, -s * scale, c * v * scale, 0, 0)
      ctx.fillStyle = shown.length > 1 ? '#ffffffb5' : '#ffffff'
      ctx.shadowBlur = 15
      ctx.shadowColor = '#26497635'
      ctx.fillRect(0, 0, 800, 480)
      ctx.shadowBlur = 0
      ctx.strokeStyle = '#9fbbd6'
      ctx.lineWidth = 2
      ctx.strokeRect(0, 0, 800, 480)
      const { line, bg } = textures.get(f)
      if (bg.naturalWidth) {
        const k = Math.min(800 / bg.naturalWidth, 480 / bg.naturalHeight),
          a = bg.naturalWidth * k,
          b = bg.naturalHeight * k
        ctx.globalAlpha = 0.78
        ctx.drawImage(bg, (800 - a) / 2, (480 - b) / 2, a, b)
        ctx.globalAlpha = 1
      }
      if (line.naturalWidth) ctx.drawImage(line, 0, 0, 800, 480)
      ctx.restore()
      if (!mode && highlighted !== '') {
        const wall = f.plan[+highlighted]
        if (wall?.kind === 'wall') {
          ctx.beginPath()
          ctx.moveTo(...pt(...wall.p[0]))
          ctx.lineTo(...pt(...wall.p[1]))
          ctx.strokeStyle = '#315de1'
          ctx.lineWidth = 7
          ctx.stroke()
        }
      }
      if (mode) {
        const faces = []
        function face(x, y, a, b, height, fill, low = 0) {
          faces.push({
            depth: (x + a) * s + (y + b) * c,
            fill,
            points: [pt(x, y, low), pt(a, b, low), pt(a, b, height), pt(x, y, height)],
          })
        }
        for (const shape of f.plan) {
          const [[x, y], [a, b] = []] = shape.p
          const height = Math.min(155, Math.max(12, (shape.height || 2800) * 0.021))
          if (shape.kind === 'wall') face(x, y, a, b, height, '#6085af9c')
          if (['room', 'column'].includes(shape.kind)) {
            const color = shape.kind === 'room' ? '#86a6c76b' : '#345376ce'
            face(x, y, a, y, height, color)
            face(a, y, a, b, height, color)
            face(a, b, x, b, height, color)
            face(x, b, x, y, height, color)
          }
          if (shape.kind === 'window') face(x, y, a, b, 50, '#73def7d9', 18)
          if (shape.kind === 'door') face(x, y, a, b, 45, '#e5af6acc')
        }
        for (const face of faces.sort((a, b) => a.depth - b.depth)) {
          ctx.beginPath()
          for (const p of face.points) ctx.lineTo(...p)
          ctx.closePath()
          ctx.strokeStyle = '#426387'
          ctx.fillStyle = face.fill
          ctx.fill()
          ctx.stroke()
        }
        ctx.fillStyle = '#21395f'
        ctx.font = 'bold 13px system-ui'
        ctx.fillText(f.name, ...pt(6, 24, 12))
      }
      for (const p of f.pins) {
        const job = jobs.find((j) => j.id === p.job_id)
        if (!job) continue
        const wall = f.plan[p.wall]
        if (mode && wall?.kind === 'wall' && job.id === focus) {
          // Place the selected artwork on a vertical plane aligned with its wall.
          const [[a, b], [r, t]] = wall.p,
            span = Math.hypot(r - a, t - b) || 1
          const width = Math.min(span, job.width_mm * (wall.length ? span / wall.length : 0.021))
          const height = Math.min(155, job.height_mm * 0.021)
          const dx = ((r - a) * width) / span,
            dy = ((t - b) * width) / span
          const [left, top] = pt(p.x - dx / 2, p.y - dy / 2, height + 5)
          const [right, end] = pt(p.x + dx / 2, p.y + dy / 2, height + 5)
          const vertical = height * scale * u
          ctx.save()
          ctx.transform(right - left, end - top, 0, vertical, left, top)
          ctx.fillStyle = colors[job.stage]
          ctx.fillRect(0, 0, 1, 1)
          if (!art.has(job.id)) {
            const img = new Image()
            img.onload = drawSoon
            art.set(job.id, img)
            img.src = '/api/jobs/' + job.id + '/artwork'
          }
          if (art.get(job.id).naturalWidth) ctx.drawImage(art.get(job.id), 0, 0, 1, 1)
          ctx.restore()
        }
        const [x, y] = pt(p.x, p.y)
        markers.push({ x, y: y - (mode ? Math.max(18, scale * 38) : 0), base: y, job })
      }
    })
    markers.sort((a, b) => Number(a.job.id === focus) - Number(b.job.id === focus))
    for (const { x, y, base, job } of markers) {
      const active = focus === job.id
      ctx.strokeStyle = colors[job.stage]
      ctx.lineWidth = 2
      ctx.beginPath()
      ctx.moveTo(x, base)
      ctx.lineTo(x, y)
      ctx.stroke()
      ctx.beginPath()
      ctx.arc(x, y, active ? 17 : 12, 0, Math.PI * 2)
      ctx.fillStyle = colors[job.stage]
      ctx.fill()
      ctx.strokeStyle = active ? '#152b4f' : 'white'
      ctx.lineWidth = active ? 4 : 2
      ctx.stroke()
      ctx.font = 'bold 12px system-ui'
      ctx.textAlign = 'center'
      ctx.fillStyle = 'white'
      ctx.fillText(jobs.indexOf(job) + 1, x, y + 4, 20)
      if (active) {
        const width = Math.min(w - 16, ctx.measureText(job.title).width + 18, 245)
        const left = Math.max(8, Math.min(w - 8 - width, x - width / 2)),
          top = y > 52 ? y - 49 : y + 22
        ctx.fillStyle = '#162d4d'
        ctx.fillRect(left, top, width, 24)
        ctx.fillStyle = 'white'
        ctx.fillText(job.title, left + width / 2, top + 16, width - 10)
      }
    }
  }
  const magnify = (k) => {
    zoom = Math.min(8, Math.max(0.35, zoom * k))
    drawSoon()
  }
  canvas.onwheel = (e) => {
    e.preventDefault()
    magnify(e.deltaY < 0 ? 1.13 : 1 / 1.13)
  }
  canvas.oncontextmenu = (e) => e.preventDefault()
  canvas.onpointerdown = (e) => {
    canvas.setPointerCapture(e.pointerId)
    drag = {
      id: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      yaw,
      pitch,
      panX,
      panY,
      rotate: mode && !e.shiftKey && !e.button,
    }
  }
  canvas.onpointermove = (e) => {
    if (e.pointerId !== drag?.id) return
    const dx = e.clientX - drag.x,
      dy = e.clientY - drag.y
    if (drag.rotate) {
      yaw = drag.yaw + dx * 0.009
      pitch = Math.min(1.54, Math.max(0.16, drag.pitch + dy * 0.007))
    } else {
      panX = drag.panX + dx
      panY = drag.panY + dy
    }
    drawSoon()
  }
  canvas.onpointercancel = () => (drag = null)
  canvas.onpointerup = (e) => {
    if (e.pointerId !== drag?.id) return
    const click = Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 6
    drag = null
    if (!click) return
    const rect = canvas.getBoundingClientRect(),
      x = e.clientX - rect.left,
      y = e.clientY - rect.top
    const marker = [...markers].reverse().find((p) => Math.hypot(p.x - x, p.y - y) < 17)
    pick(
      marker?.job,
      mode
        ? null
        : [
            Math.round((x - rect.width / 2 - panX) / scale + 400),
            Math.round((y - rect.height / 2 - panY) / scale + 240),
          ],
    )
  }
  const observer = new ResizeObserver(() => {
    if (!canvas.isConnected) observer.disconnect()
    else drawSoon()
  })
  observer.observe(canvas)
  return {
    magnify,
    highlight(index) {
      highlighted = index
      drawSoon()
    },
    reset() {
      yaw = -0.48
      pitch = 0.72
      zoom = 1
      panX = panY = 0
      drawSoon()
    },
    show(list, is3d, id) {
      shown = list
      mode = is3d
      focus = id
      highlighted = ''
      drawSoon()
    },
  }
}
