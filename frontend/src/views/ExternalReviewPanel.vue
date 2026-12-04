<template>
  <section class="review-panel" data-testid="external-review-panel">
    <h3>外审标本收件凭据办理</h3>
    <p class="panel-hint">
      凭据固化每次送出的实际残片（遗物档案 id）与当时编号；回传、换号、采纳一律核到实际残片，
      另一件同名编号器物不能代签。一份残片只采纳一份有效意见。
    </p>

    <div v-if="message" class="panel-msg" :class="messageOk ? 'ok' : 'err'">{{ message }}</div>

    <!-- 1. 新增标本导出 -->
    <div class="card">
      <h4>① 新增标本导出（生成带接收范围的收件凭据）</h4>
      <div class="form-grid">
        <label><span>收件号</span><input v-model="exportForm.code" data-testid="er-export-code" placeholder="如 CERA-806" /></label>
        <label><span>审查方</span><input v-model="exportForm.reviewer" data-testid="er-export-reviewer" placeholder="外审机构" /></label>
        <label><span>外审组</span><input v-model="exportForm.group" placeholder="外审组别" /></label>
        <label><span>送出日期</span><input v-model="exportForm.sent_date" type="date" /></label>
        <label class="wide"><span>标本档案 id（逗号分隔）</span>
          <input v-model="exportForm.artifact_ids_text" data-testid="er-export-ids" placeholder="如 19,20" />
        </label>
      </div>
      <button class="btn primary" data-testid="er-export-submit" type="button" @click="onExport">导出收件凭据</button>
    </div>

    <!-- 凭据选择 -->
    <div class="card">
      <h4>② 选择办理凭据</h4>
      <select v-model.number="selectedId" data-testid="er-select" @change="onSelect">
        <option v-for="r in receipts" :key="r.id" :value="r.id">
          {{ r['收件号'] }}（{{ r.status }}）
        </option>
      </select>
      <button class="btn ghost" type="button" @click="() => reload()">刷新</button>
    </div>

    <template v-if="selected">
      <!-- 接收范围与固化编号 -->
      <div class="card">
        <h4>③ 接收范围（当时列出的标本编号不可擦去）</h4>
        <table class="mini-table">
          <thead><tr><th>档案id</th><th>原标本编号(固化)</th><th>当前编号</th><th>器物名称</th><th>完整程度</th></tr></thead>
          <tbody>
            <tr v-for="s in selected['标本清单']" :key="s.artifact_id" :class="{ conflict: isConflict(s.artifact_id) }">
              <td>{{ s.artifact_id }}</td>
              <td><strong>{{ s['原标本编号'] }}</strong></td>
              <td>{{ s['当前编号'] }}</td>
              <td>{{ s['器物名称'] }}</td>
              <td>{{ s['完整程度'] }}</td>
            </tr>
          </tbody>
        </table>
        <div class="row-actions">
          <button class="btn" type="button" @click="onCheckin">外审签到</button>
          <button class="btn" type="button" @click="onAck">确认接收回执</button>
          <button class="btn ghost" type="button" @click="onReopen">按原收件号重开</button>
        </div>
      </div>

      <!-- 回传签署意见 -->
      <div class="card">
        <h4>④ 回传签署分期意见（用原号，核到实际残片）</h4>
        <div class="form-grid">
          <label><span>残片档案id</span><input v-model.number="opForm.artifact_id" type="number" data-testid="er-op-id" /></label>
          <label><span>提交编号(须为原号)</span><input v-model="opForm.submitted_code" data-testid="er-op-code" /></label>
          <label><span>结论类型</span>
            <select v-model="opForm.conclusion" data-testid="er-op-conclusion">
              <option>已分期</option><option>未分期</option><option>检测无结论</option>
            </select>
          </label>
          <label><span>分期意见（仅已分期）</span><input v-model="opForm.period" placeholder="如 龙山早期" /></label>
          <label><span>外审人</span><input v-model="opForm.reviewer" /></label>
          <label><span>意见日期</span><input v-model="opForm.opinion_date" type="date" /></label>
        </div>
        <button class="btn primary" data-testid="er-op-submit" type="button" @click="onSubmitOpinion">回传签署意见</button>
        <table class="mini-table">
          <thead><tr><th>残片id</th><th>原编号</th><th>结论类型</th><th>分期意见</th><th>签署</th><th>接收回执</th><th>已采纳</th></tr></thead>
          <tbody>
            <tr v-for="o in selected['外审意见']" :key="o['意见编号']">
              <td>{{ o.artifact_id }}</td><td>{{ o['原标本编号'] }}</td>
              <td :class="conclusionClass(o['结论类型'])">{{ o['结论类型'] }}</td>
              <td>{{ o['分期意见'] || '—' }}</td>
              <td>{{ o['已签署'] ? '已签署' : '—' }}</td>
              <td>{{ o['接收回执'] }}</td><td>{{ o['已采纳'] ? '已采纳' : '—' }}</td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- 换号与资格判定 -->
      <div class="card">
        <h4>⑤ 馆方换号、归属冲突与资格判定</h4>
        <div class="form-grid">
          <label><span>残片档案id</span><input v-model.number="rnForm.artifact_id" type="number" data-testid="er-rn-id" /></label>
          <label><span>新馆内编号</span><input v-model="rnForm.new_code" data-testid="er-rn-code" /></label>
        </div>
        <div class="row-actions">
          <button class="btn" type="button" @click="onRenumber">补报换号</button>
          <button class="btn" type="button" @click="onEligibility">查询手续资格</button>
        </div>
        <div v-if="eligibility" class="eligibility" :class="eligibility['原通道有手续资格'] ? 'qualified' : 'blocked'">
          <p>原编号 {{ eligibility['原标本编号'] }} → 当前 {{ eligibility['当前馆内编号'] }}</p>
          <p>同名编号归属冲突：{{ eligibility['存在同名编号归属冲突'] ? '是' : '否' }}
            <span v-if="eligibility['同名占用档案']?.length">
              （占用档案：{{ eligibility['同名占用档案'].map((h: any) => h.id).join('、') }}）
            </span>
          </p>
          <p>原通道手续资格：{{ eligibility['原通道有手续资格'] ? '有，可凭旧收件号办理' : '无' }}</p>
          <p>等待接收回执：{{ eligibility['等待接收回执'] ? '是' : '否' }}；
             须等新对照签收：{{ eligibility['须等新对照签收后入档'] ? '是' : '否' }}</p>
          <p class="guide">{{ eligibility['办理指引'] }}</p>
        </div>
      </div>

      <!-- 新对照收件号 -->
      <div class="card">
        <h4>⑥ 换签收件号（复用已签意见，不重新鉴定）</h4>
        <div class="form-grid">
          <label><span>残片档案id</span><input v-model.number="crForm.artifact_id" type="number" /></label>
          <label><span>新对照收件号</span><input v-model="crForm.new_receipt_code" data-testid="er-cr-code" /></label>
        </div>
        <div class="row-actions">
          <button class="btn" type="button" @click="onIssueCross">开具新对照</button>
          <button class="btn" type="button" @click="onSignCross">审查方签收新对照</button>
        </div>
        <p v-if="selected['新对照凭据']" class="cross-info">
          新对照 {{ selected['新对照凭据']['收件号'] }}：{{ selected['新对照凭据']['审查方签收状态'] }}
          （复用原意见：{{ selected['新对照凭据']['复用意见'] ? '是' : '否' }}）
        </p>
      </div>

      <!-- 采纳与入库 -->
      <div class="card">
        <h4>⑦ 采纳一份有效分期意见（关联遗物入库）</h4>
        <div class="form-grid">
          <label><span>残片档案id</span><input v-model.number="adoptId" type="number" data-testid="er-adopt-id" /></label>
        </div>
        <button class="btn primary" data-testid="er-adopt" type="button" @click="onAdopt">采纳意见并办理入库</button>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import {
  acknowledgeReceipt,
  adoptReviewOpinion,
  checkinReceipt,
  exportReviewReceipt,
  fetchEligibility,
  issueCrossReference,
  listEntries,
  renumberReviewSpecimen,
  reopenReviewReceipt,
  signCrossReference,
  submitReviewOpinion,
} from '@/api/backend-service'

const receipts = ref<any[]>([])
const selectedId = ref<number | null>(null)
const selected = ref<any>(null)
const message = ref('')
const messageOk = ref(true)
const eligibility = ref<any>(null)

const exportForm = ref({ code: '', reviewer: '', group: '', sent_date: '', artifact_ids_text: '' })
const opForm = ref({ artifact_id: null as number | null, submitted_code: '', conclusion: '已分期', period: '', reviewer: '', opinion_date: '' })
const rnForm = ref({ artifact_id: null as number | null, new_code: '' })
const crForm = ref({ artifact_id: null as number | null, new_receipt_code: '' })
const adoptId = ref<number | null>(null)

function notify(ok: boolean, text: string) {
  messageOk.value = ok
  message.value = text
}

function conclusionClass(type: string) {
  if (type === '已分期') return 'c-period'
  if (type === '未分期') return 'c-unperiod'
  return 'c-inconclusive'
}

function isConflict(artifactId: number) {
  return eligibility.value && eligibility.value.artifact_id === artifactId
    ? eligibility.value['存在同名编号归属冲突']
    : false
}

async function reload(keepSelection = true) {
  const result = await listEntries('external_review_receipt')
  receipts.value = result.items
  if (!keepSelection || selectedId.value === null) {
    selectedId.value = receipts.value[0]?.id ?? null
  }
  await onSelect()
}

async function onSelect() {
  if (selectedId.value === null) {
    selected.value = null
    return
  }
  const full = receipts.value.find((r) => r.id === selectedId.value)
  // 列表接口已带完整字段（含标本清单/意见/对照），直接使用。
  selected.value = full ?? null
  eligibility.value = null
}

async function onExport() {
  const ids = String(exportForm.value.artifact_ids_text)
    .split(/[,，]/).map((x) => Number(x.trim())).filter((x) => Number.isInteger(x) && x > 0)
  const reply = await exportReviewReceipt({
    code: exportForm.value.code,
    reviewer: exportForm.value.reviewer,
    group: exportForm.value.group,
    sent_date: exportForm.value.sent_date,
    artifact_ids: ids,
  })
  notify(reply.ok, reply.message)
  if (reply.ok) {
    exportForm.value = { code: '', reviewer: '', group: '', sent_date: '', artifact_ids_text: '' }
    await reload()
    selectedId.value = reply.entry?.id ?? selectedId.value
    await onSelect()
  }
}

async function onCheckin() {
  if (!selected.value) return
  const reply = await checkinReceipt(selected.value.id)
  notify(reply.ok, reply.message)
  await reload()
}

async function onAck() {
  if (!selected.value) return
  const reply = await acknowledgeReceipt(selected.value.id)
  notify(reply.ok, reply.message)
  await reload()
}

async function onSubmitOpinion() {
  if (!selected.value || opForm.value.artifact_id === null) return
  const reply = await submitReviewOpinion(selected.value.id, {
    artifact_id: opForm.value.artifact_id,
    submitted_code: opForm.value.submitted_code,
    conclusion: opForm.value.conclusion,
    period: opForm.value.period,
    reviewer: opForm.value.reviewer,
    opinion_date: opForm.value.opinion_date,
  })
  notify(reply.ok, reply.message)
  if (reply.ok) opForm.value.period = ''
  await reload()
}

async function onRenumber() {
  if (!selected.value || rnForm.value.artifact_id === null) return
  const reply = await renumberReviewSpecimen(
    selected.value.id, rnForm.value.artifact_id, rnForm.value.new_code)
  notify(reply.ok, reply.message)
  await reload()
}

async function onEligibility() {
  if (!selected.value || rnForm.value.artifact_id === null) return
  try {
    eligibility.value = await fetchEligibility(selected.value.id, rnForm.value.artifact_id)
    notify(true, '已返回原通道手续资格判定')
  } catch (e) {
    notify(false, e instanceof Error ? e.message : '资格查询失败')
  }
}

async function onIssueCross() {
  if (!selected.value || crForm.value.artifact_id === null) return
  const reply = await issueCrossReference(
    selected.value.id, crForm.value.artifact_id, crForm.value.new_receipt_code)
  notify(reply.ok, reply.message)
  await reload()
}

async function onSignCross() {
  if (!selected.value || crForm.value.artifact_id === null) return
  const reply = await signCrossReference(selected.value.id, crForm.value.artifact_id)
  notify(reply.ok, reply.message)
  await reload()
}

async function onAdopt() {
  if (!selected.value || adoptId.value === null) return
  const reply = await adoptReviewOpinion(selected.value.id, adoptId.value)
  notify(reply.ok, reply.message)
  await reload()
}

async function onReopen() {
  if (!selected.value) return
  const reply = await reopenReviewReceipt(selected.value['收件号'])
  notify(reply.ok, reply.message)
  await reload()
}

onMounted(() => { void reload(false) })
</script>

<style scoped>
.review-panel { margin: 16px 0; padding: 16px; background: #f8f9fa; border-radius: 8px; border: 1px solid #e0e0e0; }
.review-panel h3 { margin: 0 0 6px; font-size: 16px; }
.panel-hint { font-size: 12px; color: #666; margin: 0 0 12px; }
.panel-msg { padding: 8px 12px; border-radius: 6px; font-size: 13px; margin-bottom: 12px; }
.panel-msg.ok { background: #e8f5e9; color: #2e7d32; border: 1px solid #a5d6a7; }
.panel-msg.err { background: #fce4ec; color: #c62828; border: 1px solid #f48fb1; }
.card { background: #fff; border: 1px solid #e6e6e6; border-radius: 8px; padding: 14px; margin-bottom: 14px; }
.card h4 { margin: 0 0 10px; font-size: 14px; color: #333; }
.form-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-bottom: 10px; }
.form-grid label { display: flex; flex-direction: column; font-size: 12px; color: #555; gap: 4px; }
.form-grid label.wide { grid-column: 1 / -1; }
.form-grid input, .form-grid select, .card > select { padding: 6px 8px; border: 1px solid #ccc; border-radius: 4px; font-size: 13px; }
.row-actions { display: flex; gap: 8px; flex-wrap: wrap; margin-top: 8px; }
.mini-table { width: 100%; border-collapse: collapse; font-size: 12px; margin-top: 8px; }
.mini-table th, .mini-table td { border: 1px solid #e0e0e0; padding: 5px 7px; text-align: left; }
.mini-table tr.conflict { background: #fff3e0; }
.c-period { color: #2e7d32; font-weight: 600; }
.c-unperiod { color: #e65100; font-weight: 600; }
.c-inconclusive { color: #6a1b9a; font-weight: 600; }
.eligibility { margin-top: 10px; padding: 10px 12px; border-radius: 6px; font-size: 12px; }
.eligibility.qualified { background: #e8f5e9; border: 1px solid #a5d6a7; }
.eligibility.blocked { background: #fff3e0; border: 1px solid #ffcc80; }
.eligibility p { margin: 3px 0; }
.eligibility .guide { font-weight: 600; }
.cross-info { font-size: 12px; color: #1565c0; margin-top: 8px; }
</style>
