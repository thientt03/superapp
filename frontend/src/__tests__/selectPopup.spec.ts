import { afterEach, describe, expect, it } from 'vitest'
import { installSelectPopup } from '../selectPopup'

describe('selectPopup', () => {
  let uninstall = () => {}
  afterEach(() => { uninstall(); document.body.innerHTML = '' })

  const setup = () => {
    document.body.innerHTML = '<select id="s"><option value="office">Tại công ty</option><option value="x" disabled>X</option><option value="field">Ngoài công ty</option></select>'
    uninstall = installSelectPopup()
    return document.getElementById('s') as HTMLSelectElement
  }
  const list = () => document.querySelector('[role=listbox]')

  it('mở danh sách dưới ô khi bấm, chọn thì đổi giá trị và phát change', () => {
    const sel = setup()
    let changed = ''
    sel.addEventListener('change', () => (changed = sel.value))
    const down = new MouseEvent('mousedown', { bubbles: true, cancelable: true })
    sel.dispatchEvent(down)
    expect(down.defaultPrevented).toBe(true)
    expect(list()).not.toBeNull()
    expect((list() as HTMLElement).style.top).toBe('4px') // jsdom: rect.bottom=0 + khoảng cách 4px
    const opts = list()!.querySelectorAll<HTMLElement>('[role=option]')
    opts[1].click() // disabled: bỏ qua
    expect(list()).not.toBeNull()
    opts[2].click()
    expect(changed).toBe('field')
    expect(list()).toBeNull()
  })

  it('bàn phím: Enter mở, mũi tên bỏ qua mục disabled, Esc đóng không lan ra ngoài', () => {
    const sel = setup()
    const key = (k: string) => sel.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true }))
    key('Enter')
    expect(list()).not.toBeNull()
    key('ArrowDown')
    key('Enter')
    expect(sel.value).toBe('field')
    key(' ')
    let escaped = false
    document.body.addEventListener('keydown', () => (escaped = true))
    key('Escape')
    expect(list()).toBeNull()
    expect(escaped).toBe(false)
  })

  it('bấm ra ngoài thì đóng', () => {
    const sel = setup()
    sel.dispatchEvent(new MouseEvent('mousedown', { bubbles: true, cancelable: true }))
    document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    expect(list()).toBeNull()
  })
})
