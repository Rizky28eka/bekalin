const DAYS = ['Min', 'Sen', 'Sel', 'Rab', 'Kam', 'Jum', 'Sab']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des']

/** Rupiah bilangan bulat, mis. 12500 -> "Rp 12.500". Uang tidak pernah dipecah ke desimal. */
export function rupiah(amount: number): string {
  const sign = amount < 0 ? '-' : ''
  return `${sign}Rp ${Math.abs(Math.trunc(amount)).toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.')}`
}

/** "2026-12-11" -> "Jum, 11 Des 2026". Memecah teks, bukan Date, agar zona waktu tidak menggeser hari. */
export function dateID(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  const weekday = new Date(Date.UTC(y, m - 1, d)).getUTCDay()
  return `${DAYS[weekday]}, ${d} ${MONTHS[m - 1]} ${y}`
}

export function dateTimeID(iso: string): string {
  const date = new Date(iso)
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getDate()} ${MONTHS[date.getMonth()]} ${date.getFullYear()} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function isoDate(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

export const STATUS_LABEL: Record<string, string> = {
  placed: 'Menunggu penagihan',
  confirmed: 'Terkonfirmasi',
  held: 'Ditahan',
  released: 'Dilepas',
  skipped: 'Dilewati',
  cancelled: 'Dibatalkan',
}

export const MEAL_LABEL: Record<string, string> = {
  breakfast: 'Sarapan',
  lunch_box: 'Bekal siang',
  both: 'Sarapan dan bekal',
}

export const KIND_LABEL: Record<string, string> = { topup: 'Isi saldo', charge: 'Tagihan pesanan', refund: 'Pengembalian' }

export const SUB_STATUS_LABEL: Record<string, string> = { active: 'Aktif', paused: 'Dijeda', stopped: 'Berhenti' }

/** Hari ISO: Senin = 1 ... Minggu = 7. */
export const WEEKDAYS = [
  { value: 1, label: 'Sen' },
  { value: 2, label: 'Sel' },
  { value: 3, label: 'Rab' },
  { value: 4, label: 'Kam' },
  { value: 5, label: 'Jum' },
  { value: 6, label: 'Sab' },
  { value: 7, label: 'Min' },
]
