<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
        <button v-if="showHeritageChainButton" class="btn accent" data-testid="heritage-chain" type="button" @click="loadHeritageChain">
          传承链追溯
        </button>
        <button v-if="meta.key === 'evaluation'" class="btn accent" data-testid="open-evaluation" type="button" @click="openEvaluationPanel">
          归属改派
        </button>
        <button v-if="meta.key === 'emer_rescue'" class="btn accent" data-testid="open-rescue" type="button" @click="openRescuePanel">
          抢救编排
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
      <span v-if="crossRefInfo" class="cross-ref-info">{{ crossRefInfo }}</span>
    </footer>

    <!-- 跨模块传承链面板 -->
    <aside v-if="showHeritagePanel" class="heritage-panel" data-testid="heritage-panel">
      <div class="panel-head">
        <h3>技艺传承链</h3>
        <button class="link" type="button" @click="showHeritagePanel = false">收起</button>
      </div>
      <div v-if="chainLoading" class="panel-loading">加载传承链中…</div>
      <div v-else-if="chainError" class="error-text">{{ chainError }}</div>
      <div v-else class="chain-display">
        <div class="chain-section" v-for="node in chainNodes" :key="node.id">
          <span class="chain-type-badge" :data-type="node.type">{{ node.type === 'craft_category' ? '门类' : node.type === 'artisan' ? '传承人' : node.type === 'apprentice' ? '学徒' : node.type === 'skill_card' ? '技艺' : node.type === 'creation_work' ? '作品' : node.type }}</span>
          <span class="chain-label">{{ node.label }}</span>
          <span v-if="node.data && node.data.status" class="chain-status" :data-status="node.data.status">{{ node.data.status }}</span>
        </div>
        <div v-if="!chainNodes.length" class="empty-state">暂无传承链数据，请先建立跨模块引用</div>
        <div class="chain-edges" v-if="chainEdges.length">
          <div class="edge-item" v-for="(edge, idx) in chainEdges" :key="idx">
            {{ edge.from }} → {{ edge.to }}: {{ edge.label }}
          </div>
        </div>
      </div>
    </aside>

    <!-- 传承评估：归属改派 + 已发布依据核对 -->
    <aside v-if="showEvaluationPanel" class="heritage-panel" data-testid="evaluation-panel">
      <div class="panel-head">
        <h3>评估归属改派</h3>
        <button class="link" type="button" @click="closeEvaluationPanel">收起</button>
      </div>
      <div v-if="evaluationLoading" class="panel-loading">加载评估归属中…</div>
      <div v-else-if="evaluationError" class="error-text">{{ evaluationError }}</div>
      <div v-else-if="evaluationOwnership" class="chain-display">
        <div class="chain-section">
          <span class="chain-type-badge" data-type="artisan">当前归属</span>
          <span class="chain-label">
            传承人 {{ evaluationOwnership.当前归属.传承人ID ?? '—' }}
            {{ evaluationOwnership.当前归属.传承人姓名 ?? '' }} ·
            门类 {{ evaluationOwnership.当前归属.门类ID ?? '—' }}
            {{ evaluationOwnership.当前归属.门类名称 ?? '' }}
          </span>
          <span class="chain-status" data-status="已确认">归属版本 {{ evaluationOwnership.归属版本 }}</span>
        </div>
        <div class="chain-section">
          <span class="chain-type-badge" data-type="craft_category">已发布依据</span>
          <span class="chain-label">
            <template v-if="evaluationOwnership.已发布依据">
              评分 {{ evaluationOwnership.已发布依据['评分结果'] ?? '—' }} ·
              传承人 {{ evaluationOwnership.已发布依据['传承人ID'] ?? '—' }} ·
              门类 {{ evaluationOwnership.已发布依据['门类ID'] ?? '—' }}
              （版本 {{ evaluationOwnership.已发布依据['归属版本'] }}）
            </template>
            <template v-else>尚无已发布依据</template>
          </span>
        </div>
        <form class="filter-bar" @submit.prevent="submitReassign">
          <label class="filter-item">
            <span>传承人ID</span>
            <input v-model="reassignValues.artisanId" data-testid="reassign-artisan" placeholder="留空表示不改" />
          </label>
          <label class="filter-item">
            <span>门类ID</span>
            <input v-model="reassignValues.craftCategoryId" data-testid="reassign-category" placeholder="留空表示不改" />
          </label>
          <button class="btn primary" data-testid="reassign-submit" type="submit" :disabled="reassigning">
            {{ reassigning ? '提交中…' : '提交改派' }}
          </button>
          <button class="btn" data-testid="publish-submit" type="button" :disabled="publishing" @click="submitPublish">
            {{ publishing ? '发布中…' : '发布当前归属' }}
          </button>
        </form>
        <p v-if="evaluationNotice" class="cross-ref-info" data-testid="evaluation-notice">{{ evaluationNotice }}</p>
      </div>
    </aside>

    <!-- 濒危抢救：按已发布评分依据编排并生成回执 -->
    <aside v-if="showRescuePanel" class="heritage-panel" data-testid="rescue-panel">
      <div class="panel-head">
        <h3>抢救优先项目编排</h3>
        <button class="link" type="button" @click="closeRescuePanel">收起</button>
      </div>
      <form class="filter-bar" @submit.prevent="submitArrange">
        <label class="filter-item">
          <span>抢救项目ID</span>
          <input v-model="rescueValues.rescueId" data-testid="rescue-id" required />
        </label>
        <label class="filter-item">
          <span>门类ID</span>
          <input v-model="rescueValues.categoryId" data-testid="rescue-category" required />
        </label>
        <button class="btn" data-testid="rescue-load-bases" type="button" :disabled="loadingBases" @click="loadBases">
          {{ loadingBases ? '读取中…' : '读取门类依据' }}
        </button>
        <button class="btn primary" data-testid="rescue-arrange" type="submit" :disabled="arranging">
          {{ arranging ? '编排中…' : '按门类编排' }}
        </button>
      </form>
      <div v-if="basisPreview.length" class="chain-edges" data-testid="rescue-bases">
        <div class="edge-item" v-for="basis in basisPreview" :key="basis.评估ID">
          评估 {{ basis.评估ID }} · 评分 {{ basis.评分结果 }} · {{ basis.评估对象 }} ·
          传承人 {{ basis.传承人ID }} · 门类 {{ basis.门类ID }} · 归属版本 {{ basis.归属版本 }}
        </div>
      </div>
      <div v-if="arrangeError" class="error-text" data-testid="rescue-error">{{ arrangeError }}</div>
      <div v-else-if="arrangement" class="chain-display">
        <div class="chain-section" v-for="item in arrangement.items" :key="item.评估ID">
          <span class="chain-type-badge" data-type="craft_category">P{{ item.优先级 }}</span>
          <span class="chain-label">
            评分 {{ item.评分结果 }} · {{ item.评估对象 }} ·
            传承人 {{ item.传承人ID }}（{{ item.传承人姓名 }}）·
            门类 {{ item.门类ID }}（{{ item.门类名称 }}）
          </span>
          <span class="chain-status" data-status="待确认">评估 {{ item.评估ID }} / v{{ item.归属版本 }}</span>
          <button class="link" data-testid="rescue-confirm" type="button" @click="submitConfirm(item.优先级)">
            确认抢救
          </button>
        </div>
      </div>
      <div v-if="receipt" class="chain-edges" data-testid="rescue-receipt">
        <div class="edge-item">回执号 {{ receipt.回执号 }} · 指纹 {{ receipt.评分依据指纹.slice(0, 12) }}…</div>
        <div class="edge-item">
          回执依据：评分 {{ receipt.评分依据.评分结果 }} · 传承人 {{ receipt.传承人ID }} · 门类 {{ receipt.门类ID }}
        </div>
        <button class="link" data-testid="rescue-restore" type="button" @click="loadRestore">
          凭回执还原依据
        </button>
      </div>
      <div v-if="restored" class="chain-edges" data-testid="rescue-restored">
        <div class="edge-item">
          还原依据：评分 {{ restored.评分依据.评分结果 }} · 传承人 {{ restored.传承人ID }} ·
          门类 {{ restored.门类ID }} · 指纹一致 {{ restored.指纹一致 ? '是' : '否' }}
        </div>
      </div>
    </aside>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  arrangeRescue,
  confirmRescue,
  createEntry,
  downloadEntries,
  listEntries,
  loadEvaluationOwnership,
  loadRescueBases,
  moduleMeta,
  publishEvaluation,
  reassignEvaluation,
  restoreRescueBasis,
  runAction as applyAction,
} from '@/api/backend-service'
import { fetchJson } from '@/api/client'
import type {
  EntryRow,
  EvaluationOwnership,
  RescueArrangement,
  RescueBasis,
  RescueReceipt,
  RescueRestoreResult,
} from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})

// 跨模块显示
const crossRefInfo = ref('')
const showHeritagePanel = ref(false)
const chainLoading = ref(false)
const chainError = ref('')
const chainNodes = ref<any[]>([])
const chainEdges = ref<any[]>([])

const showHeritageChainButton = computed(() =>
  ['skill_card', 'artisan'].includes(meta.key)
)

// 评估归属改派
const showEvaluationPanel = ref(false)
const evaluationLoading = ref(false)
const evaluationError = ref('')
const evaluationNotice = ref('')
const evaluationOwnership = ref<EvaluationOwnership | null>(null)
const evaluationRowId = ref<number | null>(null)
const reassignValues = ref<{ artisanId: string; craftCategoryId: string }>({
  artisanId: '',
  craftCategoryId: '',
})
const reassigning = ref(false)
const publishing = ref(false)

// 抢救编排
const showRescuePanel = ref(false)
const rescueValues = ref<{ rescueId: string; categoryId: string }>({
  rescueId: '',
  categoryId: '',
})
const arranging = ref(false)
const loadingBases = ref(false)
const arrangeError = ref('')
const arrangement = ref<RescueArrangement | null>(null)
const basisPreview = ref<RescueBasis[]>([])
const viewedVersions = ref<Record<number, number>>({})
const receipt = ref<RescueReceipt | null>(null)
const restored = ref<RescueRestoreResult | null>(null)
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function loadHeritageChain() {
  showHeritagePanel.value = !showHeritagePanel.value
  if (!showHeritagePanel.value) return
  chainLoading.value = true
  chainError.value = ''
  try {
    const params = new URLSearchParams()
    if (meta.key === 'skill_card' && rows.value.length > 0) {
      params.set('skill_card_id', String((rows.value[0] as any).id || 1))
    } else if (meta.key === 'artisan' && rows.value.length > 0) {
      params.set('artisan_id', String((rows.value[0] as any).id || 1))
    }
    const data = await fetchJson<any>(`/api/cross/heritage-chain?${params.toString()}`)
    const chain = data.chain || data
    chainNodes.value = chain.nodes || []
    chainEdges.value = chain.edges || []
  } catch (e: any) {
    chainError.value = e?.message || '传承链加载失败'
  } finally {
    chainLoading.value = false
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
    // 显示跨模块引用提示
    loadCrossRefInfo()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

function currentRowId(): number | null {
  const first = rows.value[0]
  return first ? Number(first.id) : null
}

async function openEvaluationPanel() {
  showEvaluationPanel.value = true
  evaluationNotice.value = ''
  const id = evaluationRowId.value ?? currentRowId()
  if (id === null) {
    evaluationError.value = '暂无可改派的评估报告'
    return
  }
  evaluationRowId.value = id
  await refreshOwnership()
}

function closeEvaluationPanel() {
  showEvaluationPanel.value = false
}

async function refreshOwnership() {
  if (evaluationRowId.value === null) return
  evaluationLoading.value = true
  evaluationError.value = ''
  try {
    evaluationOwnership.value = await loadEvaluationOwnership(evaluationRowId.value)
  } catch (error) {
    evaluationError.value = error instanceof Error ? error.message : '评估归属读取失败'
  } finally {
    evaluationLoading.value = false
  }
}

async function submitReassign() {
  if (evaluationRowId.value === null) return
  reassigning.value = true
  evaluationNotice.value = ''
  evaluationError.value = ''
  try {
    const result = await reassignEvaluation(evaluationRowId.value, {
      artisanId: reassignValues.value.artisanId ? Number(reassignValues.value.artisanId) : undefined,
      craftCategoryId: reassignValues.value.craftCategoryId
        ? Number(reassignValues.value.craftCategoryId)
        : undefined,
      // 带上打开面板时看到的版本：期间若被别的评估员改派，整笔拒绝。
      expectedVersion: evaluationOwnership.value?.归属版本,
    })
    evaluationNotice.value = result.message || '改派已生效'
  } catch (error) {
    // 拒绝时提示原因，并重新读取归属，确认没有残留写入。
    evaluationError.value = error instanceof Error ? error.message : '改派失败'
  } finally {
    reassigning.value = false
    await refreshOwnership()
    await reload()
  }
}

async function submitPublish() {
  if (evaluationRowId.value === null) return
  publishing.value = true
  evaluationNotice.value = ''
  evaluationError.value = ''
  try {
    const result = await publishEvaluation(evaluationRowId.value, evaluationOwnership.value?.归属版本)
    evaluationNotice.value = result.message || '评估已发布'
  } catch (error) {
    evaluationError.value = error instanceof Error ? error.message : '发布失败'
  } finally {
    publishing.value = false
    await refreshOwnership()
    await reload()
  }
}

async function openRescuePanel() {
  showRescuePanel.value = true
  if (!rescueValues.value.rescueId) {
    const id = currentRowId()
    if (id !== null) rescueValues.value.rescueId = String(id)
  }
}

function closeRescuePanel() {
  showRescuePanel.value = false
}

async function loadBases() {
  loadingBases.value = true
  arrangeError.value = ''
  try {
    const result = await loadRescueBases(Number(rescueValues.value.categoryId))
    basisPreview.value = result.bases
    // 记下抢救员此刻看到的归属版本，编排时用它做并发校验。
    viewedVersions.value = Object.fromEntries(
      result.bases.map((basis) => [basis.评估ID, basis.归属版本]),
    )
  } catch (error) {
    basisPreview.value = []
    viewedVersions.value = {}
    arrangeError.value = error instanceof Error ? error.message : '门类依据读取失败'
  } finally {
    loadingBases.value = false
  }
}

async function submitArrange() {
  arranging.value = true
  arrangeError.value = ''
  receipt.value = null
  restored.value = null
  try {
    const result = await arrangeRescue(
      Number(rescueValues.value.rescueId),
      Number(rescueValues.value.categoryId),
      viewedVersions.value,
    )
    arrangement.value = result.arrangement
  } catch (error) {
    arrangement.value = null
    arrangeError.value = error instanceof Error ? error.message : '抢救编排失败'
  } finally {
    arranging.value = false
  }
}

async function submitConfirm(priority: number) {
  if (!arrangement.value) return
  arrangeError.value = ''
  try {
    const result = await confirmRescue(
      arrangement.value.抢救项目ID,
      arrangement.value.编排ID,
      priority,
    )
    receipt.value = result.receipt
    restored.value = null
    await reload()
  } catch (error) {
    arrangeError.value = error instanceof Error ? error.message : '抢救确认失败'
  }
}

async function loadRestore() {
  if (!receipt.value) return
  arrangeError.value = ''
  try {
    restored.value = await restoreRescueBasis(receipt.value.抢救项目ID)
  } catch (error) {
    arrangeError.value = error instanceof Error ? error.message : '回执还原失败'
  }
}

async function loadCrossRefInfo() {
  try {
    const data = await fetchJson<any>('/api/cross/overview-refs')
    const links = data.cross_links
    if (!links) return
    const infoParts: string[] = []
    if (meta.key === 'artisan' && links.artisan_with_category !== undefined) infoParts.push(`${links.artisan_with_category} 位传承人已关联门类`)
    if (meta.key === 'apprentice' && links.apprentice_with_artisan !== undefined) infoParts.push(`${links.apprentice_with_artisan} 位学徒已关联师傅`)
    if (meta.key === 'skill_card' && links.skill_card_with_category !== undefined) infoParts.push(`${links.skill_card_with_category} 项技艺已归入门类`)
    if (meta.key === 'raw_material' && links.raw_material_with_skill !== undefined) infoParts.push(`${links.raw_material_with_skill} 批原料已关联技艺`)
    if (meta.key === 'tooling' && links.tooling_with_skill !== undefined) infoParts.push(`${links.tooling_with_skill} 件工具已关联技艺`)
    if (meta.key === 'creation_work' && links.creation_work_with_relations !== undefined) infoParts.push(`${links.creation_work_with_relations} 件作品已关联技艺和传承人`)
    if (meta.key === 'authentication' && links.authentication_with_work !== undefined) infoParts.push(`${links.authentication_with_work} 条认证已关联作品`)
    crossRefInfo.value = infoParts.length ? '跨模块引用: ' + infoParts.join('；') : ''
  } catch {
    crossRefInfo.value = ''
  }
}

onMounted(reload)
</script>
