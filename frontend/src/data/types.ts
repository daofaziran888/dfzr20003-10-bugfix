/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 一笔评估当前的归属、归属版本和已发布依据。 */
export type EvaluationOwnership = {
  ok: boolean
  归属版本: number
  当前归属: {
    传承人ID: number | null
    传承人姓名: string | null
    门类ID: number | null
    门类名称: string | null
  }
  已发布依据: Record<string, unknown> | null
  发布版本: number
}

export type RescueBasis = {
  评估ID: number
  评分结果: string | number | null
  评估对象: string | null
  传承人ID: number | null
  传承人姓名: string | null
  门类ID: number | null
  门类名称: string | null
  归属版本: number
}

export type RescueBasesResult = {
  ok?: boolean
  total: number
  bases: RescueBasis[]
}

export type RescueArrangementItem = RescueBasis & {
  优先级: number
  评分依据: RescueBasis
}

export type RescueArrangement = {
  编排ID: number
  抢救项目ID: number
  门类ID: number
  门类名称: string
  items: RescueArrangementItem[]
}

export type RescueArrangementResult = {
  ok?: boolean
  message?: string
  arrangement: RescueArrangement
}

export type RescueReceipt = {
  回执号: string
  抢救项目ID: number
  编排ID: number
  评估ID: number
  传承人ID: number
  门类ID: number
  评分依据: RescueBasis
  评分依据指纹: string
}

export type RescueConfirmResult = {
  ok?: boolean
  message?: string
  receipt: RescueReceipt
}

export type RescueRestoreResult = {
  ok?: boolean
  评分依据: RescueBasis
  评分依据指纹: string
  指纹一致: boolean
  传承人ID: number
  门类ID: number
  评估ID: number
  回执号: string
}
