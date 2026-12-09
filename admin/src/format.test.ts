import { describe, expect, it } from 'vitest'
import { dateID, isoDate, rupiah } from './format'

describe('rupiah', () => {
  it('memberi titik ribuan', () => {
    expect(rupiah(12500)).toBe('Rp 12.500')
    expect(rupiah(0)).toBe('Rp 0')
    expect(rupiah(1234567)).toBe('Rp 1.234.567')
  })
  it('mempertahankan tanda negatif', () => expect(rupiah(-5000)).toBe('-Rp 5.000'))
})

describe('tanggal', () => {
  it('menulis hari yang benar tanpa tergeser zona waktu', () => {
    expect(dateID('2026-12-11')).toBe('Jum, 11 Des 2026')
    expect(dateID('2026-01-01T23:30:00+07:00')).toBe('Kam, 1 Jan 2026')
  })
  it('isoDate memakai tanggal lokal', () => expect(isoDate(new Date(2026, 11, 9, 23, 59))).toBe('2026-12-09'))
})
