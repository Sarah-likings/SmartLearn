<script setup>
import { computed, ref } from 'vue'
const props = defineProps({ courseId: String, points: Array, request: Function })
const emit = defineEmits(['imported'])
const file = ref(null), rows = ref([]), warnings = ref([]), filename = ref('')
const busy = ref(false), saving = ref(false), error = ref(''), message = ref('')
const purpose = ref('practice'), difficulty = ref('medium')
const coursePoints = ref(null)
const approved = computed(() => (coursePoints.value || props.points || []).filter(p => p.status === 'approved'))
const selected = computed(() => rows.value.filter(r => r.selected && !r.processed))
function issues(row) {
  const options = row.optionsText.split('\n').map(v => v.trim()).filter(Boolean)
  return (row.requires_review && !row.review_confirmed) || !row.prompt.trim() || !row.knowledge_id || !approved.value.some(p => p.knowledge_id === row.knowledge_id)
    || options.length < 2 || options.length > 6 || new Set(options).size !== options.length
    || row.correct_index === '' || row.correct_index === null || Number(row.correct_index) >= options.length
}
async function dataOf(response) {
  if (!response.headers.get('content-type')?.includes('application/json')) {
    throw new Error(response.status === 413 ? '文件过大，请压缩或拆分后上传' : '服务暂时不可用，请重试')
  }
  const data = await response.json()
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : '请检查题目内容和文件格式')
  return data
}
function chooseFile(event) {
  file.value = event.target.files?.[0] || null
  rows.value = []; error.value = ''; message.value = ''; warnings.value = []
}
async function recognize() {
  if (!file.value || busy.value) return
  error.value = ''; message.value = ''; rows.value = []; warnings.value = []
  if (file.value.size > 20 * 1024 * 1024) { error.value = '文件不能超过20MB'; return }
  busy.value = true
  try {
    const form = new FormData(); form.append('file', file.value)
    const [data, points] = await Promise.all([
      props.request(`/api/courses/${props.courseId}/diagnostics/preview`, { method: 'POST', body: form }).then(dataOf),
      props.request(`/api/courses/${props.courseId}/knowledge-points`).then(dataOf)
    ])
    coursePoints.value = points.items
    filename.value = data.filename; warnings.value = data.warnings
    rows.value = data.items.map(r => ({ ...r, correct_index: r.correct_index ?? '', optionsText: r.options.join('\n'), selected: !r.duplicate && r.correct_index !== null && !r.requires_review, processed: false, review_confirmed: false }))
  } catch (e) { error.value = e.message || '识别失败，请重试' }
  finally { busy.value = false }
}
async function save() {
  if (!selected.value.length || saving.value) return
  error.value = ''; message.value = ''
  if (selected.value.some(issues)) { error.value = '请补全所选题目的知识点、选项和正确答案'; return }
  const chosen = [...selected.value]
  const items = chosen.map(r => ({ knowledge_id: r.knowledge_id, prompt: r.prompt, options: r.optionsText.split('\n').map(v => v.trim()).filter(Boolean),
    correct_index: Number(r.correct_index), explanation: r.explanation, purpose: purpose.value, difficulty: difficulty.value,
    source_filename: filename.value, source_pages: r.source_pages, source_excerpt: r.source_excerpt }))
  saving.value = true
  try {
    const data = await dataOf(await props.request(`/api/courses/${props.courseId}/diagnostics/import`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ items }) }))
    chosen.forEach(r => { r.processed = true; r.selected = false })
    message.value = `已导入 ${data.imported} 题，跳过重复题 ${data.skipped} 题。`
    emit('imported')
  } catch (e) { error.value = e.message || '导入失败，请重试' }
  finally { saving.value = false }
}
</script>
<template>
  <details class="question-import">
    <summary>上传试题 · 批量导入</summary>
    <div class="import-toolbar">
      <input aria-label="试题文件" type="file" accept=".pdf,.docx,.txt" :disabled="busy || saving" @change="chooseFile" />
      <button type="button" @click="recognize" :disabled="!file || busy || saving">{{ busy ? '正在识别…' : '识别试题' }}</button>
      <span class="hint">PDF / Word / TXT，单选题，最大20MB</span>
    </div>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="message" class="status" role="status">{{ message }}</p>
    <p v-for="warning in warnings" :key="warning" class="hint">{{ warning }}</p>
    <template v-if="rows.length">
      <div class="import-toolbar">
        <strong>识别到 {{ rows.length }} 题 · 已选 {{ selected.length }} 题</strong>
        <button type="button" :disabled="saving" @click="rows.forEach(r => r.selected = !r.processed && !r.duplicate && !issues(r))">选择可导入题目</button>
        <button type="button" :disabled="saving" @click="rows.forEach(r => r.selected = false)">取消全选</button>
        <label>导入用途<select v-model="purpose" :disabled="saving"><option value="practice">日常练习</option><option value="pre">独立前测</option><option value="post">独立后测</option></select></label>
        <label>导入难度<select v-model="difficulty" :disabled="saving"><option value="easy">基础</option><option value="medium">中等</option><option value="hard">进阶</option></select></label>
      </div>
      <div class="import-preview">
        <article v-for="(row, index) in rows" :key="index" class="import-question">
          <div class="import-question-heading"><label><input type="checkbox" v-model="row.selected" :disabled="row.processed || saving" /> 第{{ index + 1 }}题</label><span class="hint">{{ row.processed ? '已处理' : row.duplicate ? '疑似重复' : issues(row) ? '待补全' : '可导入' }} · 来源 {{ row.source_pages.join('、') }}</span></div>
          <fieldset :disabled="saving || row.processed">
            <template v-if="row.requires_review"><p class="error">识别到的选项标签为 {{ row.option_labels.join('、') || '空' }}，请对照原文补全选项。</p><label><input type="checkbox" v-model="row.review_confirmed" /> 已核对选项内容与顺序</label></template>
            <label>题干<textarea v-model="row.prompt" maxlength="2000" :aria-label="`第${index + 1}题题干`" /></label>
            <div class="import-fields">
              <label>选项（每行一个）<textarea v-model="row.optionsText" @input="row.correct_index = ''; row.review_confirmed = false" rows="4" :aria-label="`第${index + 1}题选项`" /></label>
              <div><label>正确答案<select v-model="row.correct_index" :aria-label="`第${index + 1}题答案`"><option value="">请选择</option><option v-for="(option, i) in row.optionsText.split('\n').filter(v => v.trim())" :key="i" :value="i">{{ String.fromCharCode(65 + i) }}. {{ option }}</option></select></label>
              <label>关联知识点<select v-model="row.knowledge_id" :aria-label="`第${index + 1}题知识点`"><option value="">请选择</option><option v-for="point in approved" :key="point.knowledge_id" :value="point.knowledge_id">{{ point.name }}</option></select></label></div>
            </div>
            <label>解析（选填）<textarea v-model="row.explanation" maxlength="3000" :aria-label="`第${index + 1}题解析`" /></label>
          </fieldset>
          <details><summary>查看识别原文</summary><pre>{{ row.source_excerpt }}</pre></details>
        </article>
      </div>
      <button type="button" class="import-confirm" @click="save" :disabled="!selected.length || saving || busy">{{ saving ? '正在导入…' : `确认导入所选 ${selected.length} 题` }}</button>
    </template>
  </details>
</template>
<style scoped>
.question-import{border:1px solid #dce6f1;border-radius:10px;padding:16px;margin:18px 0;background:#f7faff;min-width:0}.question-import>summary{cursor:pointer;font-weight:600;color:#246bce}.import-toolbar,.import-question-heading{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:14px 0}.import-toolbar input[type=file]{max-width:100%;min-width:0}.import-toolbar label{display:flex;align-items:center;gap:8px}.import-preview{max-height:720px;overflow:auto;overscroll-behavior:contain}.import-question{padding:16px;background:white;border:1px solid #dce6f1;border-radius:9px;margin:12px 0}.import-question-heading{justify-content:space-between;margin-top:0}fieldset{border:0;padding:0;margin:0;min-width:0}fieldset label{display:flex;flex-direction:column;gap:6px;margin:12px 0}textarea,select{width:100%;box-sizing:border-box;min-width:0;padding:9px;border:1px solid #cbdceb;border-radius:7px;font:inherit;background:white;color:#17324d}textarea{resize:vertical;min-height:64px}.import-fields{display:grid;grid-template-columns:1fr 1fr;gap:18px}.import-fields>div{min-width:0}pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:220px;overflow:auto;font:inherit;color:#60758a}.import-confirm{margin-top:16px;background:#246bce;color:white}.import-toolbar select{width:auto;max-width:100%}@media(max-width:600px){.import-fields{grid-template-columns:1fr;gap:0}.import-question{padding:12px}.question-import{padding:12px}.import-toolbar{align-items:flex-start}.import-toolbar label{width:100%}}
</style>
