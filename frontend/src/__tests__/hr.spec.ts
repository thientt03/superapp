import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { employeeRepo, formulaRepo, lateMinutes, leaveDays, leaveRepo, netSalary, otHours, overtimeRepo, payrollRepo } from '../data'
import { toasts } from '../toast'
import HrLeavesView from '../views/hr/HrLeavesView.vue'
import HrPayrollView from '../views/hr/HrPayrollView.vue'
import HrShiftsView from '../views/hr/HrShiftsView.vue'
import HrTimekeepingView from '../views/hr/HrTimekeepingView.vue'
import HrEmployeesView from '../views/hr/HrEmployeesView.vue'
import HrWorkSitesView from '../views/hr/HrWorkSitesView.vue'
import { setToken } from '../auth'
import { calls, emp, mockFetch, res, testRouter } from './helpers'

beforeEach(() => {
  toasts.value = []
})
afterEach(() => {
  document.body.innerHTML = ''
  vi.unstubAllGlobals()
})

const mountView = async (c: Parameters<typeof mount>[0], start = '/') => mount(c, { attachTo: document.body, global: { plugins: [await testRouter(start)] } })
async function setVal(sel: string, v: string) {
  const el = document.body.querySelector<HTMLInputElement>(sel)!
  el.value = v
  el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input'))
}
const submit = async () => {
  document.body.querySelector('form')!.dispatchEvent(new Event('submit'))
  await flushPromises()
}

describe('netSalary', () => {
  it('22tr lương + 14.2tr thưởng', () => {
    expect(netSalary(22_000_000, 14_200_000)).toEqual({ insurance: 2_310_000, net: 33_890_000 })
  })
  it('làm tròn BHXH, không tính thuế TNCN', () => {
    expect(netSalary(10_000_001, 0)).toEqual({ insurance: 1_050_000, net: 8_950_001 })
    expect(netSalary(0, 5_000_000)).toEqual({ insurance: 0, net: 5_000_000 })
  })
})

describe('hàm tính HR', () => {
  it('đi muộn, giờ OT, số ngày phép', () => {
    expect(lateMinutes('07:52:14')).toBe(0)
    expect(lateMinutes('08:15:02')).toBe(15)
    expect(otHours('18:00', '21:30')).toBe(3.5)
    expect(otHours('08:00', '17:00')).toBe(8)
    expect(leaveDays('2026-11-01', '2026-11-02')).toBe(2)
    expect(leaveDays('2026-11-05', '2026-11-05')).toBe(1)
  })
})

describe('đơn nghỉ phép', () => {
  it('repo: end < start thì báo lỗi, không lưu; hợp lệ thì tự tính số ngày', async () => {
    const n = (await leaveRepo.list()).length
    const base = { emp_code: 'NV-0012', full_name: 'A', type: 'sick', reason: 'x', status: 'pending' }
    await expect(leaveRepo.create({ ...base, start: '2026-11-10', end: '2026-11-09' })).rejects.toThrow('Ngày kết thúc phải sau hoặc bằng ngày bắt đầu')
    expect((await leaveRepo.list()).length).toBe(n)
    const ok = await leaveRepo.create({ ...base, start: '2026-11-10', end: '2026-11-12' })
    expect(ok.days).toBe(3)
    await expect(leaveRepo.update(ok.id, { end: '2026-11-01' })).rejects.toThrow('Ngày kết thúc')
    expect((await leaveRepo.update(ok.id, { end: '2026-11-10' })).days).toBe(1)
  })

  it('màn: end < start hiện lỗi và không thêm dòng; sau đó nhập đúng thì lưu với số ngày', async () => {
    const w = await mountView(HrLeavesView)
    await flushPromises()
    const before = (await leaveRepo.list()).length
    await w.findAll('button').find((b) => b.text().includes('Tạo Đơn Xin Nghỉ Phép'))!.trigger('click')
    await setVal('#f-emp_code', 'NV-0015')
    await setVal('#f-full_name', 'Phạm Minh')
    await setVal('#f-type', 'sick')
    await setVal('#f-start', '2026-11-20')
    await setVal('#f-end', '2026-11-18')
    await setVal('#f-reason', 'Việc gia đình')
    await setVal('#f-status', 'pending')
    await submit()
    expect(toasts.value.map((t) => t.msg)).toContain('Ngày kết thúc phải sau hoặc bằng ngày bắt đầu')
    expect((await leaveRepo.list()).length).toBe(before)
    await setVal('#f-end', '2026-11-22')
    await submit()
    expect((await leaveRepo.list()).length).toBe(before + 1)
    expect(w.text()).toContain('(3 Ngày)')
    w.unmount()
  })

  it('Duyệt đổi trạng thái đơn chờ duyệt', async () => {
    const w = await mountView(HrLeavesView)
    await flushPromises()
    await w.findAll('button').find((b) => b.text() === 'Duyệt')!.trigger('click')
    await flushPromises()
    expect((await leaveRepo.get('1')).status).toBe('approved')
    w.unmount()
  })
})

describe('bảng lương', () => {
  it('tháng mặc định là tháng mới nhất có dữ liệu', async () => {
    await payrollRepo.create({ code: 'BL-LATEST', emp_code: 'NV-0098', month: '2027-03', full_name: 'L', base: 1, bonus: 0 })
    const w = await mountView(HrPayrollView)
    await flushPromises()
    expect((w.get('#payroll-month').element as HTMLInputElement).value).toBe('2027-03')
  })
  it('hiện BHXH, thực lĩnh và tổng chi = Σ net theo tháng đang chọn', async () => {
    const w = await mountView(HrPayrollView)
    await w.get('#payroll-month').setValue('2026-10')
    await flushPromises()
    expect(w.text()).toContain('-2.310.000 ₫')
    expect(w.text()).toContain('33.890.000 ₫')
    expect(w.get('[data-testid="payroll-total"]').text()).toContain('33.890.000 ₫')
    await payrollRepo.create({ code: 'BL-X', emp_code: 'NV-0099', month: '2026-10', full_name: 'B', base: 10_000_000, bonus: 0 })
    await w.get('#payroll-month').setValue('2026-09')
    await w.get('#payroll-month').setValue('2026-10')
    await flushPromises()
    expect(w.get('[data-testid="payroll-total"]').text()).toContain('42.840.000 ₫') // 33.890.000 + 8.950.000
    w.unmount()
  })

  it('nút Tính Lương Tháng sinh dòng cho nhân viên đang làm việc và không nhân đôi khi chạy lại', async () => {
    const w = await mountView(HrPayrollView)
    await w.get('#payroll-month').setValue('2026-11')
    await flushPromises()
    const run = () => w.findAll('button').find((b) => b.text().includes('Tính Lương Tháng'))!.trigger('click')
    await run()
    await flushPromises()
    const n = (await payrollRepo.list({ filters: { month: '2026-11' } })).length
    expect(n).toBe(3)
    expect(w.text()).toContain('555.288 ₫')
    await run()
    await flushPromises()
    expect((await payrollRepo.list({ filters: { month: '2026-11' } })).length).toBe(3)
    w.unmount()
  })
})

describe('chấm công, tăng ca, nhân viên', () => {
  it('chấm công: tải bảng từ API, hiện đi muộn/tăng ca, xem ảnh', async () => {
    setToken('t')
    const log = (id: number, at: string) => ({ id, at, site_name: 'Công trình A', distance_m: 35 })
    const fn = mockFetch((u) => {
      if (u.includes('/api/attendance/photos/')) return { ok: true, status: 200, blob: async () => new Blob(['x']) }
      if (u.includes('/api/attendance/explanations')) return res(200, [])
      return res(200, [
        { date: '2026-11-02', employee: emp('u2', 'Trần Thị Hoa'), check_in: log(1, '08:15'), check_out: log(2, '18:30'), late_minutes: 15, overtime_minutes: 90 },
        { date: '2026-11-02', employee: emp('u3', 'Lê Văn Tùng'), check_in: log(3, '07:52'), check_out: null, late_minutes: 0, overtime_minutes: 0 },
      ])
    })
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: () => 'blob:x', revokeObjectURL: () => {} }))
    const w = await mountView(HrTimekeepingView)
    await flushPromises()
    expect(calls(fn, 'GET', '/api/attendance?date_from=')).toHaveLength(1)
    expect(w.text()).toContain('Đi muộn 15p')
    expect(w.text()).toContain('Tăng ca 1.5h')
    expect(w.text()).toContain('Đúng giờ')
    expect(w.text()).toContain('Chưa chấm ra')
    expect(w.text()).toContain('Công trình A · cách 35 m')
    await w.find('[aria-label="Xem ảnh lúc 08:15"]').trigger('click')
    await flushPromises()
    expect(calls(fn, 'GET', '/api/attendance/photos/1')).toHaveLength(1)
    expect(w.find('img[alt="Ảnh chấm công"]').attributes('src')).toBe('blob:x')
    w.unmount()
  })

  it('giải trình công: xem ảnh bằng chứng, duyệt, từ chối cần lý do, nhãn Giải trình trong bảng', async () => {
    setToken('t')
    const x = {
      id: 5, employee: emp('u2', 'Trần Thị Hoa'), work_date: '2026-11-01', kind: 'both', check_in: '08:10', check_out: '17:20',
      location: 'field', site_id: 1, site_name: 'Công trình A', reason: 'Điện thoại hỏng', photo_count: 2, status: 'pending',
      review_note: null, reviewer_name: null, reviewed_at: null, created_at: '2026-11-02T09:00:00+07:00',
    }
    const explained = { id: 9, at: '08:10', site_name: 'Công trình A', distance_m: null, explained: true }
    const fn = mockFetch((u, i) => {
      if (u.includes('/photos/')) return { ok: true, status: 200, blob: async () => new Blob(['x']) }
      if (i.method === 'POST') return res(200, { ...x, status: u.endsWith('/approve') ? 'approved' : 'rejected' })
      if (u.includes('/api/attendance/explanations')) return res(200, [x])
      return res(200, [{ date: '2026-11-01', employee: emp('u2', 'Trần Thị Hoa'), check_in: explained, check_out: null, late_minutes: 10, overtime_minutes: 0 }])
    })
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: () => 'blob:x', revokeObjectURL: () => {} }))
    const ok = vi.spyOn(window, 'confirm').mockReturnValue(true)
    const w = await mountView(HrTimekeepingView)
    await flushPromises()
    expect(w.text()).toContain('Điện thoại hỏng')
    expect(w.text()).toContain('Vào 08:10 · Ra 17:20')
    expect(w.text()).toContain('Ngoài công ty · Công trình A')
    expect(w.text()).toContain('Giải trình') // nhãn trong bảng chấm công
    expect(w.find('[aria-label="Xem ảnh lúc 08:10"]').exists()).toBe(false) // lượt giải trình không có ảnh selfie

    await w.find('[aria-label="Xem ảnh bằng chứng 2"]').trigger('click')
    await flushPromises()
    expect(calls(fn, 'GET', '/api/attendance/explanations/5/photos/1')).toHaveLength(1)
    expect(w.find('img[alt="Ảnh bằng chứng"]').exists()).toBe(true)

    await w.findAll('button').find((b) => b.text() === 'Duyệt')!.trigger('click')
    await flushPromises()
    expect(calls(fn, 'POST', '/api/attendance/explanations/5/approve')).toHaveLength(1)

    await w.findAll('button').find((b) => b.text() === 'Từ chối')!.trigger('click')
    await flushPromises()
    await submit()
    expect(calls(fn, 'POST', '/api/attendance/explanations/5/reject')).toHaveLength(0) // thiếu lý do
    await setVal('textarea[name="note"]', 'Ảnh mờ')
    await submit()
    expect(JSON.parse(String(calls(fn, 'POST', '/api/attendance/explanations/5/reject')[0]?.[1]?.body))).toEqual({ note: 'Ảnh mờ' })
    ok.mockRestore()
    w.unmount()
  })

  it('giải trình trên web: nhân viên thường (403) chỉ thấy của mình, gửi tại công ty không cần ảnh, ngoài công ty bắt buộc ảnh', async () => {
    setToken('t')
    const p2 = (n: number) => String(n).padStart(2, '0')
    const d = new Date(Date.now() - 86400000)
    const yesterday = `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`
    const mine = {
      id: 3, employee: emp('u2', 'Trần Thị Hoa'), work_date: yesterday, kind: 'in', check_in: '08:30', check_out: null,
      location: 'office', site_id: null, site_name: null, reason: 'Quên chấm sáng', photo_count: 0, status: 'pending',
      review_note: null, reviewer_name: null, reviewed_at: null, created_at: '2026-11-02T09:00:00+07:00',
    }
    const fn = mockFetch((u, i) => {
      if (i.method === 'POST') return res(201, mine)
      if (u.includes('/api/attendance/explanations')) return res(200, [mine])
      if (u.includes('/api/site-assignments')) return res(200, [])
      if (u.includes('/api/attendance?')) return res(403, { detail: 'Chỉ quản trị viên được thực hiện thao tác này' })
      return res(200, [])
    })
    const w = await mountView(HrTimekeepingView)
    await flushPromises()
    expect(calls(fn, 'GET', '/api/attendance/explanations?status=pending&mine=true')).toHaveLength(1)
    expect(w.text()).toContain('Quên chấm sáng')
    expect(w.text()).toContain('Tại công ty')
    expect(w.findAll('button').some((b) => b.text() === 'Duyệt')).toBe(false)
    expect(w.text()).not.toContain('Không có lượt chấm công nào') // bảng admin bị ẩn

    await w.findAll('button').find((b) => b.text().includes('Gửi giải trình'))!.trigger('click')
    await flushPromises()
    expect(calls(fn, 'GET', '/api/site-assignments?mine=true')).toHaveLength(1)
    await setVal('input[name="work_date"]', yesterday)
    await setVal('select[name="kind"]', 'in')
    await setVal('textarea[name="reason"]', 'Quên chấm công buổi sáng')
    expect(document.body.querySelector('input[name="photos"]')).toBeNull() // tại công ty: ẩn ảnh
    await setVal('select[name="location"]', 'field')
    expect(document.body.querySelector('input[name="photos"]')).not.toBeNull()
    await submit()
    expect(calls(fn, 'POST', '/api/attendance/explanations')).toHaveLength(0) // ngoài công ty chưa có ảnh
    await setVal('select[name="location"]', 'office')
    await submit()
    expect(JSON.parse(String(calls(fn, 'POST', '/api/attendance/explanations')[0]?.[1]?.body))).toEqual({
      work_date: yesterday, kind: 'in', check_in: '08:00', location: 'office', reason: 'Quên chấm công buổi sáng', photos: [],
    })
    w.unmount()
  })

  it('điện thoại chấm công: hiện máy đã gắn và gỡ gắn', async () => {
    setToken('t')
    const dev = { employee: emp('u2', 'Trần Thị Hoa'), device_name: 'ios 18.1', bound_at: '2026-12-23T08:00:00+07:00' }
    const fn = mockFetch((u, i) => {
      if (i.method === 'DELETE') return res(204, null)
      if (u.includes('/api/employee-devices')) return res(200, [dev])
      return res(200, [])
    })
    const ok = vi.spyOn(window, 'confirm').mockReturnValue(true)
    const w = await mountView(HrWorkSitesView)
    await flushPromises()
    expect(w.text()).toContain('Trần Thị Hoa')
    expect(w.text()).toContain('ios 18.1')
    await w.findAll('button').find((b) => b.text() === 'Gỡ gắn')!.trigger('click')
    await flushPromises()
    expect(calls(fn, 'DELETE', '/api/employee-devices/u2')).toHaveLength(1)
    ok.mockRestore()
    w.unmount()
  })

  it('điểm chấm công: xoá sau khi xác nhận', async () => {
    setToken('t')
    const site = { id: 7, name: 'Điểm tạm', address: null, lat: 11, lng: 106, radius_m: 200, active: true }
    const fn = mockFetch((u, i) => {
      if (i.method === 'DELETE') return res(204, null)
      if (u.includes('/api/work-sites')) return res(200, [site])
      if (u.includes('/api/site-assignments')) return res(200, [])
      if (u.includes('/api/employee-devices')) return res(200, [])
      return res(200, [])
    })
    const ok = vi.spyOn(window, 'confirm').mockReturnValue(true)
    const w = await mountView(HrWorkSitesView)
    await flushPromises()
    await w.findAll('button').find((b) => b.text() === 'Xoá')!.trigger('click')
    await flushPromises()
    expect(ok).toHaveBeenCalled()
    expect(calls(fn, 'DELETE', '/api/work-sites/7')).toHaveLength(1)
    ok.mockRestore()
    w.unmount()
  })

  it('điểm chấm công: dán link Google Maps rút gọn tự điền toạ độ + tên, lưu điểm và phân công KTV', async () => {
    setToken('t')
    const site = { id: 1, name: 'Công trình A', address: null, map_url: 'https://maps.app.goo.gl/old', lat: 10.7769, lng: 106.7009, radius_m: 200, active: true }
    const fn = mockFetch((u, i) => {
      if (i.method === 'POST') return res(201, {})
      if (u.includes('/api/maps/resolve')) return res(200, { url: 'https://www.google.com/maps/place/Nh%C3%A0+m%C3%A1y+B/@11,106,17z/data=!3d11.05!4d106.66' })
      if (u.includes('/api/work-sites')) return res(200, [site])
      if (u.includes('/api/site-assignments')) return res(200, [])
      if (u.includes('/api/employee-devices')) return res(200, [])
      return res(200, [emp('u2', 'Trần Thị Hoa')])
    })
    const w = await mountView(HrWorkSitesView)
    await flushPromises()
    expect(w.text()).toContain('Công trình A')
    await w.findAll('button').find((b) => b.text() === 'Sửa')!.trigger('click')
    await flushPromises()
    expect(document.body.querySelector<HTMLInputElement>('input[name="map_link"]')!.value).toBe('https://maps.app.goo.gl/old')
    expect(document.body.querySelector('input[name="address"]')).not.toBeNull()
    document.body.querySelectorAll<HTMLButtonElement>('button').forEach((b) => { if (b.textContent?.trim() === 'Hủy') b.click() })
    await flushPromises()
    await w.findAll('button').find((b) => b.text().includes('Thêm Điểm'))!.trigger('click')
    const link = document.body.querySelector<HTMLInputElement>('input[name="map_link"]')!
    const ev = new Event('paste', { cancelable: true }) as Event & { clipboardData: unknown }
    ev.clipboardData = { getData: () => 'https://maps.app.goo.gl/abc' }
    link.dispatchEvent(ev)
    await flushPromises()
    expect(calls(fn, 'GET', '/api/maps/resolve')).toHaveLength(1)
    await submit()
    const posted = JSON.parse(String(calls(fn, 'POST', '/api/work-sites')[0]?.[1]?.body))
    expect(posted).toMatchObject({ name: 'Nhà máy B', map_url: 'https://maps.app.goo.gl/abc', lat: 11.05, lng: 106.66, radius_m: 200 })

    await w.findAll('button').find((b) => b.text().includes('Phân Công KTV'))!.trigger('click')
    await flushPromises()
    await setVal('select[name="employee_id"]', 'u2')
    await setVal('select[name="site_id"]', '1')
    await setVal('input[name="start_time"]', '13:00')
    await submit()
    expect(calls(fn, 'POST', '/api/site-assignments')).toHaveLength(0) // thiếu giờ ra
    await setVal('input[name="end_time"]', '21:00')
    await submit()
    const a = JSON.parse(String(calls(fn, 'POST', '/api/site-assignments')[0]?.[1]?.body))
    expect(a).toMatchObject({ employee_id: 'u2', site_id: 1, date_to: null, start_time: '13:00', end_time: '21:00' })
    w.unmount()
  })

  it('tăng ca: tính giờ, hệ số, KPI; giờ kết thúc ≤ bắt đầu bị từ chối; Duyệt', async () => {
    const w = await mountView(HrShiftsView)
    await flushPromises()
    expect(w.text()).toContain('3.5 Giờ')
    expect(w.text()).toContain('x 2.0 (200%)')
    expect(w.text()).toContain('11.5 Giờ')
    await expect(overtimeRepo.create({ emp_code: 'NV-0012', full_name: 'A', type: 'weekday', date: '2026-11-03', from: '20:00', to: '19:00', status: 'pending' })).rejects.toThrow('Giờ kết thúc')
    await w.findAll('button').find((b) => b.text() === 'Duyệt')!.trigger('click')
    await flushPromises()
    expect((await overtimeRepo.get('2')).status).toBe('approved')
    w.unmount()
  })

  it('nhân viên: thêm mới sinh mã NV-xxxx sau số lớn nhất', async () => {
    const w = await mountView(HrEmployeesView)
    await flushPromises()
    await w.findAll('button').find((b) => b.text().includes('Thêm Nhân Viên Mới'))!.trigger('click')
    await setVal('#f-full_name', 'Võ Thị Lan')
    await setVal('#f-base_salary', '10000000')
    await setVal('#f-leave_days', '12')
    await setVal('#f-department', 'PB-0003')
    await setVal('#f-start_date', '2026-11-03')
    await setVal('#f-status', 'active')
    await submit()
    expect((await employeeRepo.list()).map((e) => e.code)).toContain('NV-0022')
    w.unmount()
  })

  it('repo nhân viên: vị trí phải thuộc phòng ban đã chọn', async () => {
    const base = { base_salary: 1, leave_days: 1, full_name: 'X', phone: '', email: '', start_date: '2026-11-03', status: 'active' }
    await expect(employeeRepo.create({ ...base, department: 'PB-0001', position: 'VT-0004' })).rejects.toThrow('Vị trí không thuộc phòng ban đã chọn')
    await expect(employeeRepo.create({ ...base, department: 'PB-9999', position: '' })).rejects.toThrow('Phòng ban không tồn tại')
    await expect(employeeRepo.update('2', { position: 'VT-0004' })).rejects.toThrow('Vị trí không thuộc phòng ban đã chọn')
  })

  it('form nhân viên: ô vị trí lọc theo phòng ban và tự xoá khi đổi phòng ban', async () => {
    const w = await mountView(HrEmployeesView)
    await flushPromises()
    await w.findAll('button').find((b) => b.text().includes('Thêm Nhân Viên Mới'))!.trigger('click')
    await setVal('#f-department', 'PB-0002')
    await flushPromises()
    const opts = () => [...document.body.querySelectorAll<HTMLOptionElement>('#f-position option')].map((o) => o.value)
    expect(opts()).toEqual(['', 'VT-0004'])
    await setVal('#f-position', 'VT-0004')
    await flushPromises()
    expect(document.body.querySelector<HTMLSelectElement>('#f-position')!.value).toBe('VT-0004')
    await setVal('#f-department', 'PB-0001')
    await flushPromises()
    expect(document.body.querySelector<HTMLSelectElement>('#f-position')!.value).toBe('')
    w.unmount()
  })

  it('không xoá/đổi mã nhân viên đang là trưởng phòng hoặc quản lý chi nhánh', async () => {
    await expect(employeeRepo.remove('1')).rejects.toThrow('trưởng phòng')
    await expect(employeeRepo.remove('3')).rejects.toThrow('trưởng phòng')
    await expect(employeeRepo.update('1', { code: 'NV-9999' })).rejects.toThrow('Không thể đổi mã đang được sử dụng')
  })

  it('repo công thức lương: phòng ban áp dụng phải có trong danh mục', async () => {
    const base = { name: 'x', structure: 'y', status: 'active' }
    await expect(formulaRepo.create({ ...base, departments: 'PB-9999' })).rejects.toThrow('Phòng ban áp dụng không hợp lệ')
    await expect(formulaRepo.create({ ...base, departments: '' })).rejects.toThrow('Phòng ban áp dụng không hợp lệ')
  })
})
