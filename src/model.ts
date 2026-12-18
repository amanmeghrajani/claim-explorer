export type Claim = {
  claim_id: string
  member: string
  provider: string
  service: string
  day: string
  billed: number
  allowed: number
  median: number
  high: boolean
  repeat_of: string | null
}
export type Counts = { count: number; flagged: number; allowed: number }
export type Impact = {
  services: string[]
  checked: number
  updated: number
  entered: number
  cleared: number
  new_flags: number
}
export type Overview = {
  totals: Counts & { high: number; repeat: number }
  trend: Array<Counts & { month: number }>
  breakdown: Array<Counts & { service: string }>
  services: string[]
  results: Claim[]
  matches: number
  page: number
  reset: 'import' | 'range' | null
  batch: { revision: string; rows: number; imported_at: string; impact: Impact | null } | null
  csrf: string
}
export type Batch = {
  inserted: number
  impact?: Impact
  errors: { line: number; reason: string }[]
}
export const months = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')
export const money = (amount: number, places = 2) =>
  (amount / 100).toLocaleString('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: places,
    maximumFractionDigits: places,
  })
export const number = (n: number) => n.toLocaleString('en-US')
export const rate = ({ count, flagged }: Counts) => (count ? (flagged * 100) / count : 0)
export const initial = {
  month: '',
  service: '',
  rule: 'review',
  page: '1',
  provider: '',
  revision: '',
}
export type Scope = typeof initial
export type Choose = (value: Partial<Scope>) => void
