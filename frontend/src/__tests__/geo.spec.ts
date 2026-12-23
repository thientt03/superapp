import { describe, expect, it } from 'vitest'
import { isShortMapsLink, parseCoords, placeName } from '../geo'

describe('parseCoords', () => {
  it.each([
    ['21.0204, 105.7639', '21.0204', '105.7639'],
    ['https://www.google.com/maps/place/S%C3%A2n+v%E1%BA%ADn+%C4%91%E1%BB%99ng/@21.02,105.76,17z/data=!3m1!4b1!4m6!3m5!1s0x1!8m2!3d21.0203882!4d105.7639711!16s', '21.0203882', '105.7639711'],
    ['https://www.google.com/maps/@10.7769,106.7009,15z', '10.7769', '106.7009'],
    ['https://maps.google.com/?q=10.7769,106.7009', '10.7769', '106.7009'],
    ['https://www.google.com/maps/search/?api=1&query=-33.86,151.2', '-33.86', '151.2'],
  ])('%s', (text, lat, lng) => expect(parseCoords(text)).toEqual({ lat, lng }))

  it('bỏ qua chuỗi không có toạ độ hợp lệ', () => {
    expect(parseCoords('Sân vận động Mỹ Đình')).toBeNull()
    expect(parseCoords('200, 300')).toBeNull()
  })

  it('nhận ra link rút gọn', () => {
    expect(isShortMapsLink('https://maps.app.goo.gl/abc123')).toBe(true)
    expect(isShortMapsLink('https://www.google.com/maps/@1,2')).toBe(false)
  })
})

describe('placeName', () => {
  it('lấy tên địa điểm từ link /maps/place/', () => {
    expect(placeName('https://www.google.com/maps/place/S%C3%A2n+v%E1%BA%ADn+%C4%91%E1%BB%99ng+M%E1%BB%B9+%C4%90%C3%ACnh/@21.02,105.76,17z')).toBe('Sân vận động Mỹ Đình')
    expect(placeName('https://www.google.com/maps/@21.02,105.76,17z')).toBe('')
  })
})
