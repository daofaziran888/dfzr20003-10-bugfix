import { fetchJson, request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  EvaluationOwnership,
  EntryRow,
  OverviewResult,
  PageResult,
  RescueArrangementResult,
  RescueBasesResult,
  RescueConfirmResult,
  RescueRestoreResult,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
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

/** 评估归属：当前归属、归属版本和已发布依据。 */
export async function loadEvaluationOwnership(evaluationId: number): Promise<EvaluationOwnership> {
  return await fetchJson<EvaluationOwnership>(`/api/cross/evaluation/${evaluationId}/ownership`)
}

/** 评估改派：整笔校验，任一归属不合法则整笔拒绝（不会半截写入）。 */
export async function reassignEvaluation(
  evaluationId: number,
  values: { artisanId?: number; craftCategoryId?: number; expectedVersion?: number },
): Promise<ActionResult & { version?: number }> {
  const params = new URLSearchParams()
  if (values.artisanId !== undefined) params.set('artisan_id', String(values.artisanId))
  if (values.craftCategoryId !== undefined) params.set('craft_category_id', String(values.craftCategoryId))
  if (values.expectedVersion !== undefined) params.set('expected_version', String(values.expectedVersion))
  return await readResult(`/api/cross/evaluation/relations?${params.toString()}`, '改派评估归属失败')
}

/** 发布评估；带归属版本时做乐观并发控制。 */
export async function publishEvaluation(
  evaluationId: number,
  expectedVersion?: number,
): Promise<ActionResult> {
  const query = expectedVersion === undefined ? '' : `?expected_version=${expectedVersion}`
  return await readResult(`/api/cross/evaluation/${evaluationId}/publish${query}`, '发布评估失败')
}

/** 列出门类下可用于编排的已发布评分依据，同时记录当时的归属版本。 */
export async function loadRescueBases(craftCategoryId: number): Promise<RescueBasesResult> {
  return await fetchJson<RescueBasesResult>(
    `/api/cross/emer_rescue/bases?craft_category_id=${craftCategoryId}`,
  )
}

/** 按门类编排抢救优先项目。 */
export async function arrangeRescue(
  rescueId: number,
  craftCategoryId: number,
  expectedVersions: Record<number, number> = {},
): Promise<RescueArrangementResult> {
  const params = new URLSearchParams({
    emer_rescue_id: String(rescueId),
    craft_category_id: String(craftCategoryId),
  })
  const versionText = Object.entries(expectedVersions)
    .map(([id, version]) => `${id}:${version}`)
    .join(',')
  if (versionText) params.set('expected_versions', versionText)
  return await readResult(`/api/cross/emer_rescue/arrange?${params.toString()}`, '抢救编排失败')
}

/** 确认抢救，生成可还原评分依据的回执。 */
export async function confirmRescue(
  rescueId: number,
  arrangementId: number,
  priority?: number,
): Promise<RescueConfirmResult> {
  const params = new URLSearchParams({
    emer_rescue_id: String(rescueId),
    arrangement_id: String(arrangementId),
  })
  if (priority !== undefined) params.set('priority', String(priority))
  return await readResult(`/api/cross/emer_rescue/confirm?${params.toString()}`, '抢救确认失败')
}

/** 凭回执还原抢救确认时的评分依据。 */
export async function restoreRescueBasis(rescueId: number): Promise<RescueRestoreResult> {
  return await fetchJson<RescueRestoreResult>(`/api/cross/emer_rescue/${rescueId}/restore`)
}

async function readResult<T>(path: string, fallback: string): Promise<T> {
  const response = await request(path, { method: 'POST' })
  const payload = await response.json().catch(() => ({}))
  if (!response.ok) {
    // 冲突用 409，其余业务拒绝用 400，detail 里带可读原因。
    throw new Error(payload.detail || fallback)
  }
  return payload as T
}
