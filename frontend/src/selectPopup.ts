// Thay popup mặc định của <select> (Safari vẽ đè lên ô) bằng danh sách xổ ngay dưới ô, cách 4px.
// Giữ nguyên <select> gốc nên v-model, form và bàn phím vẫn hoạt động như cũ.

const GAP = 4

const enhanced = (t: EventTarget | null): t is HTMLSelectElement =>
  t instanceof HTMLSelectElement && !t.multiple && t.size <= 1 && !t.disabled

export function installSelectPopup(doc: Document = document): () => void {
  let state: { sel: HTMLSelectElement; list: HTMLDivElement; idx: number } | null = null

  const items = () => [...state!.list.querySelectorAll<HTMLElement>('[role=option]')]

  const paint = () => {
    items().forEach((el, i) => {
      const on = i === state!.idx
      el.classList.toggle('bg-brand-50', on)
      el.classList.toggle('text-brand-700', on)
      if (on) el.scrollIntoView?.({ block: 'nearest' })
    })
  }

  const close = (focus = true) => {
    if (!state) return
    const { sel, list } = state
    state = null
    list.remove()
    sel.setAttribute('aria-expanded', 'false')
    window.removeEventListener('scroll', onScroll, true)
    window.removeEventListener('resize', onResize)
    if (focus) sel.focus({ preventScroll: true })
  }

  const choose = (i: number) => {
    const sel = state!.sel
    const opt = sel.options[i]
    if (!opt || opt.disabled) return
    if (sel.selectedIndex !== i) {
      sel.selectedIndex = i
      sel.dispatchEvent(new Event('input', { bubbles: true }))
      sel.dispatchEvent(new Event('change', { bubbles: true }))
    }
    close()
  }

  const move = (step: number) => {
    const opts = state!.sel.options
    let i = state!.idx
    for (let n = 0; n < opts.length; n++) {
      i = (i + step + opts.length) % opts.length
      if (!opts[i].disabled) break
    }
    state!.idx = i
    paint()
  }

  const open = (sel: HTMLSelectElement) => {
    close(false)
    const list = doc.createElement('div')
    list.setAttribute('role', 'listbox')
    list.className =
      'fixed z-[100] max-h-64 overflow-y-auto rounded-xl border border-slate-200 bg-white p-1 shadow-xl ring-1 ring-black/5 text-sm'
    ;[...sel.options].forEach((opt, i) => {
      const el = doc.createElement('div')
      el.setAttribute('role', 'option')
      el.setAttribute('aria-selected', String(opt.selected))
      el.className = `flex items-center gap-2 rounded-lg px-3 py-2 ${opt.disabled ? 'text-slate-300 cursor-not-allowed' : 'text-slate-700 cursor-pointer'} ${opt.selected ? 'font-semibold' : ''}`
      const label = doc.createElement('span')
      label.className = 'flex-1 truncate'
      label.textContent = opt.text
      el.append(label)
      if (opt.selected) {
        const check = doc.createElement('i')
        check.className = 'fa-solid fa-check text-xs text-brand-600'
        el.append(check)
      }
      el.addEventListener('mousemove', () => { if (state && state.idx !== i && !opt.disabled) { state.idx = i; paint() } })
      el.addEventListener('mousedown', (e) => e.preventDefault()) // giữ focus trên select
      el.addEventListener('click', () => choose(i))
      list.append(el)
    })
    doc.body.append(list)

    const r = sel.getBoundingClientRect()
    list.style.left = `${r.left}px`
    list.style.minWidth = `${r.width}px`
    list.style.maxWidth = `${Math.max(r.width, window.innerWidth - r.left - 8)}px`
    const below = window.innerHeight - r.bottom - GAP - 8
    const h = list.offsetHeight
    // Không đủ chỗ phía dưới thì lật lên trên ô
    if (h > below && r.top > below) list.style.bottom = `${window.innerHeight - r.top + GAP}px`
    else list.style.top = `${r.bottom + GAP}px`

    state = { sel, list, idx: Math.max(sel.selectedIndex, 0) }
    sel.setAttribute('aria-expanded', 'true')
    paint()
    window.addEventListener('scroll', onScroll, true)
    window.addEventListener('resize', onResize)
  }

  const onScroll = (e: Event) => { if (state && !state.list.contains(e.target as Node)) close(false) }
  const onResize = () => close(false)

  const onMouseDown = (e: MouseEvent) => {
    if (state && state.list.contains(e.target as Node)) return
    if (enhanced(e.target) && e.button === 0) {
      e.preventDefault() // chặn popup mặc định
      const sel = e.target
      if (state?.sel === sel) return close()
      sel.focus({ preventScroll: true })
      open(sel)
    } else close(false)
  }

  const onKeyDown = (e: KeyboardEvent) => {
    if (state && e.target === state.sel) {
      if (e.key === 'ArrowDown') move(1)
      else if (e.key === 'ArrowUp') move(-1)
      else if (e.key === 'Enter' || e.key === ' ') choose(state.idx)
      else if (e.key === 'Escape') close()
      else if (e.key === 'Tab') return close(false)
      else return
      e.preventDefault()
      e.stopPropagation() // Esc không đóng luôn modal chứa select
    } else if (enhanced(e.target) && (e.key === ' ' || e.key === 'Enter' || (e.altKey && e.key === 'ArrowDown'))) {
      e.preventDefault()
      open(e.target)
    }
  }

  doc.addEventListener('mousedown', onMouseDown, true)
  doc.addEventListener('keydown', onKeyDown, true)
  return () => {
    close(false)
    doc.removeEventListener('mousedown', onMouseDown, true)
    doc.removeEventListener('keydown', onKeyDown, true)
  }
}
