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

    <div class="table-scroll"><table class="data-table">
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
            <button
              class="link"
              type="button"
              :data-testid="`detail-${row.id}`"
              @click="openDetail(row)"
            >
              详情
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="actionRow" class="modal-backdrop" data-testid="action-modal">
      <form class="modal" @submit.prevent="submitActorAction">
        <h3>{{ pendingAction }} · {{ meta.entity }}{{ actionRow[meta.fields[0]] ?? actionRow.id }}</h3>
        <label class="create-field">
          <span>操作人</span>
          <input v-model="actor" data-testid="action-actor" placeholder="单位-姓名，如 检测队-张三" required />
        </label>
        <label class="create-field">
          <span>接收方</span>
          <input v-model="actionTargetName" data-testid="action-target" placeholder="申请交接时填写，如 实验室-李四" />
        </label>
        <label class="create-field">
          <span>备注</span>
          <input v-model="actionRemark" data-testid="action-remark" placeholder="复核材料说明或交检结论" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="actionRow = null">取消</button>
          <button class="btn primary" data-testid="action-submit" type="submit" :disabled="acting">
            {{ acting ? '提交中…' : `确认${pendingAction}` }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="detail" class="modal-backdrop" data-testid="detail-modal">
      <div class="modal detail-modal">
        <h3>{{ meta.entity }}详情 · {{ detail[meta.fields[0]] ?? detail.id }}</h3>
        <div class="detail-body">
          <template v-for="[key, value] in detailEntries" :key="key">
            <div v-if="isRecordList(value)" class="detail-block">
              <h4>{{ key }}</h4>
              <table class="data-table">
                <thead>
                  <tr><th v-for="col in listColumns(value)" :key="col">{{ col }}</th></tr>
                </thead>
                <tbody>
                  <tr v-for="(item, idx) in value" :key="idx">
                    <td v-for="col in listColumns(value)" :key="col">{{ formatValue(item[col]) }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div v-else-if="isRecord(value)" class="detail-block">
              <h4>{{ key }}</h4>
              <p v-for="(v, k) in value" :key="k" class="detail-line"><b>{{ k }}</b>：{{ formatValue(v) }}</p>
            </div>
            <p v-else class="detail-line"><b>{{ key }}</b>：{{ formatValue(value) }}</p>
          </template>
        </div>
        <div class="page-actions">
          <button class="btn" type="button" data-testid="detail-close" @click="detail = null">关闭</button>
        </div>
      </div>
    </div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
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
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  getEntry,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow } from '@/data/types'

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
const actionRow = ref<EntryRow | null>(null)
const pendingAction = ref('')
const actor = ref('')
const actionTargetName = ref('')
const actionRemark = ref('')
const acting = ref(false)
const detail = ref<EntryRow | null>(null)
const doneStatus = meta.statuses.includes('已确认')
  ? '已确认'
  : meta.statuses.includes('已放行')
    ? '已放行'
    : meta.statuses[meta.statuses.length - 1]
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  { label: meta.metrics[2], value: rows.value.filter((row) => row.status === doneStatus).length },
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

function runAction(action: string, row: EntryRow) {
  if (meta.needsActor) {
    pendingAction.value = action
    actionRow.value = row
    actor.value = ''
    actionTargetName.value = ''
    actionRemark.value = ''
    return
  }
  void submitAction(action, row, {})
}

async function submitActorAction() {
  if (!actionRow.value) return
  acting.value = true
  try {
    await submitAction(pendingAction.value, actionRow.value, {
      actor: actor.value,
      target: actionTargetName.value,
      remark: actionRemark.value,
    })
  } finally {
    acting.value = false
  }
}

async function submitAction(
  action: string,
  row: EntryRow,
  extra: { actor?: string; target?: string; remark?: string },
) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action, extra)
    if (!result.ok) throw new Error(result.message)
    actionRow.value = null
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

const detailEntries = computed(() => Object.entries(detail.value ?? {}))

async function openDetail(row: EntryRow) {
  errorMessage.value = ''
  try {
    detail.value = await getEntry(meta.key, Number(row.id))
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '详情读取失败'
  }
}

function isRecordList(value: unknown): value is Record<string, unknown>[] {
  return Array.isArray(value) && value.length > 0 && typeof value[0] === 'object' && value[0] !== null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function listColumns(list: Record<string, unknown>[]): string[] {
  const columns: string[] = []
  for (const item of list) {
    for (const key of Object.keys(item)) {
      if (!columns.includes(key)) columns.push(key)
    }
  }
  return columns
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '—'
  if (Array.isArray(value)) return value.length ? JSON.stringify(value) : '—'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
