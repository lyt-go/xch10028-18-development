import { fetchJson, request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ---- cross-module APIs ----
export function fetchTrenchGrid(siteCode = '') {
  return fetchJson<{ ok: boolean; grid: any[]; count: number }>(
    `/api/trench-grid?site_code=${encodeURIComponent(siteCode)}`,
  )
}

export function fetchStratumProfile(trenchCode = '') {
  return fetchJson<{ ok: boolean; profile: any[]; count: number }>(
    `/api/stratum-profile?trench_code=${encodeURIComponent(trenchCode)}`,
  )
}

export function fetchRestorationProgress() {
  return fetchJson<{ ok: boolean; total: number; completed: number; in_progress: number; pending: number; redo: number; completion_rate: number; env_issues: number; items: any[] }>(
    '/api/restoration-progress',
  )
}

// ---- 外审标本收件凭据 ----

function postJson(path: string, body: Record<string, unknown> = {}) {
  return request(path, { method: 'POST', body: JSON.stringify(body) }).then((r) => r.json())
}

export type ActionReply = { ok: boolean; message: string; entry?: any }

export function exportReviewReceipt(payload: {
  code: string
  reviewer: string
  group?: string
  sent_date?: string
  artifact_ids: number[]
  remark?: string
}): Promise<ActionReply> {
  return postJson('/api/external-review/receipts/export', payload)
}

export function checkinReceipt(receiptId: number): Promise<ActionReply> {
  return postJson(`/api/external-review/receipts/${receiptId}/checkin`)
}

export function submitReviewOpinion(
  receiptId: number,
  payload: {
    artifact_id: number
    submitted_code: string
    conclusion: string
    period?: string
    reviewer?: string
    opinion_date?: string
  },
): Promise<ActionReply> {
  return postJson(`/api/external-review/receipts/${receiptId}/opinions`, payload)
}

export function acknowledgeReceipt(receiptId: number): Promise<ActionReply> {
  return postJson(`/api/external-review/receipts/${receiptId}/acknowledge`)
}

export function renumberReviewSpecimen(
  receiptId: number,
  artifactId: number,
  newCode: string,
): Promise<ActionReply> {
  return postJson(`/api/external-review/receipts/${receiptId}/renumber`, {
    artifact_id: artifactId,
    new_code: newCode,
  })
}

export function issueCrossReference(
  receiptId: number,
  artifactId: number,
  newReceiptCode: string,
): Promise<ActionReply> {
  return postJson(`/api/external-review/receipts/${receiptId}/cross-reference`, {
    artifact_id: artifactId,
    new_receipt_code: newReceiptCode,
  })
}

export function signCrossReference(receiptId: number, artifactId: number): Promise<ActionReply> {
  return postJson(`/api/external-review/receipts/${receiptId}/cross-reference/sign`, {
    artifact_id: artifactId,
  })
}

export function fetchEligibility(receiptId: number, artifactId: number): Promise<any> {
  return fetchJson(`/api/external-review/receipts/${receiptId}/eligibility/${artifactId}`)
}

export function adoptReviewOpinion(receiptId: number, artifactId: number): Promise<ActionReply> {
  return postJson(`/api/external-review/receipts/${receiptId}/adopt`, { artifact_id: artifactId })
}

export function reopenReviewReceipt(code: string): Promise<ActionReply> {
  return postJson('/api/external-review/receipts/reopen', { code })
}
