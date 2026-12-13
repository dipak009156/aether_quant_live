/**
 * utils/format.ts
 * Safe formatting utilities that guarantee no undefined/null pointer exceptions
 * when converting numbers to fixed decimal strings.
 */

export function safeFixed(val: any, decimals: number = 2, fallback: string = '0.00'): string {
  if (val === undefined || val === null || val === '') return fallback
  const num = typeof val === 'number' ? val : Number(val)
  if (isNaN(num)) return fallback
  return num.toFixed(decimals)
}

export function safeNum(val: any, fallback: number = 0): number {
  if (val === undefined || val === null || val === '') return fallback
  const num = typeof val === 'number' ? val : Number(val)
  return isNaN(num) ? fallback : num
}
