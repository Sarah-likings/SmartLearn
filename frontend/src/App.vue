<script setup>
import { nextTick, onMounted, ref } from 'vue'
import { Graph } from '@antv/g6'

const graph = ref({ nodes: [], edges: [] })
const loading = ref(true)
const error = ref('')
const selected = ref(null)
const selectedGraphId = ref(null)
const selectedGraphIds = ref([])
const selectedRelation = ref(null)
const knowledgeDetail = ref(null)
const detailLoading = ref(false)
const graphFullscreen = ref(false)
const graphContainer = ref(null)
const teacherGraphContainer = ref(null)
const role = ref('student')
const loggedIn = ref(false)
const loginRole = ref('student')
const username = ref('')
const password = ref('')
const loginError = ref('')
const loginLoading = ref(false)
const authToken = ref('')
const users = ref([])
const auditLogs = ref([])
const newUser = ref({ username: '', password: '', display_name: '', role: 'student' })
const adminCourses = ref([])
const courseMembers = ref([])
const memberCourseId = ref('')
const memberUserId = ref('')
const memberStatus = ref('')
const courses = ref([])
const courseId = ref('')
const selectedCourse = ref('')
const chapterSection = ref('未选择章节')
const chapters = ref([])
const selectedChapterId = ref('')
const newChapterName = ref('')
const uploadStatus = ref('')
const path = ref([])
const mastered = ref([])
const chunks = ref([])
const documents = ref([])
const file = ref(null)
const knowledgePoints = ref([])
const relations = ref([])
const newRelation = ref({ source_id: '', target_id: '', relation_type: 'PREREQUISITE_OF' })
const reviewStatus = ref('')
const graphSearch = ref('')
const graphTypeFilter = ref('全部类型')
const behaviorTrend = ref([])
const chapterProgress = ref([])
const sourcePreview = ref(null)
const teacherProgress = ref([])
const teacherProgressOpen = ref(false)
const behaviorStats = ref([])
const behaviorOpen = ref(false)
const selectedReviewIds = ref([])
const extractionJobId = ref('')
const extractionBusy = ref(false)
const courseVersions = ref([])
const versionsOpen = ref(false)
const teacherStats = ref({ documents: 0, chunks: 0, knowledge_points: 0, approved_points: 0, candidate_points: 0, rejected_points: 0, relations: 0, student_count: 0, average_progress: 0 })
const newPoint = ref({ name: '', type: '概念' })
const editorOpen = ref(false)
const editorType = ref('point')
const editorMode = ref('edit')
const editorPoint = ref(null)
const editorRelation = ref(null)
const editorDetail = ref(null)
const editorDetailLoading = ref(false)
const question = ref('')
const asking = ref(false)
const answer = ref(null)
const newCourse = ref({ course_id: '', name: '', description: '' })
const petOpen = ref(false)
let graphView = null
const RELATION_LABELS = {
  HAS_KNOWLEDGE_POINT: '包含知识点',
  INCLUDES: '包含',
  PREREQUISITE_OF: '前置于',
  RELATED_TO: '相关于',
  GOVERNED_BY: '受治理于',
}
const relationLabel = (relationType) => RELATION_LABELS[relationType] || relationType
function apiFetch(url, options = {}) {
  const headers = new Headers(options.headers || {})
  if (authToken.value) headers.set('Authorization', `Bearer ${authToken.value}`)
  return window.fetch(url, { ...options, headers }).then((response) => {
    if (response.status === 401 && loggedIn.value) {
      authToken.value = ''
      loggedIn.value = false
      loginError.value = '登录会话已失效，请重新登录。'
    }
    return response
  })
}
async function login() {
  if (!username.value.trim() || !password.value.trim()) { loginError.value = '请输入账号和密码'; return }
  loginLoading.value = true
  let response
  try {
    response = await apiFetch('/api/auth/login', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ username: username.value, password: password.value }) })
  } catch (_) {
    loginError.value = '无法连接后端服务，请确认服务已启动后重试。'
    loginLoading.value = false
    return
  }
  if (!response.ok) { loginError.value = '账号、密码错误或账号已禁用'; loginLoading.value = false; return }
  const data = await response.json()
  if (data.user.role !== loginRole.value) { loginError.value = '该账号不属于当前登录入口，请选择正确身份。'; loginLoading.value = false; return }
  authToken.value = data.token; role.value = data.user.role; loggedIn.value = true; loginError.value = ''; loginLoading.value = false
  if (role.value === 'teacher' || role.value === 'student') await loadCourses()
  if (role.value === 'admin') { await Promise.all([loadUsers(), loadAdminCourses(), loadAuditLogs()]) }
}
async function logout() { if (authToken.value) await apiFetch('/api/auth/logout', { method: 'POST' }); loggedIn.value = false; authToken.value = ''; password.value = ''; username.value = ''; courseId.value = ''; selectedCourse.value = ''; memberCourseId.value = ''; courses.value = []; adminCourses.value = []; courseMembers.value = [] }
async function changePassword() {
  const currentPassword = window.prompt('当前密码')
  if (currentPassword === null) return
  const newPassword = window.prompt('新密码（至少 8 位）')
  if (!newPassword) return
  const response = await apiFetch('/api/auth/password', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }) })
  window.alert(response.ok ? '密码已修改，请妥善保管。' : '密码修改失败，请检查当前密码和新密码长度。')
}
async function loadUsers() { const r = await apiFetch('/api/admin/users'); if (r.ok) users.value = (await r.json()).items }
async function loadAuditLogs() { const r = await apiFetch('/api/admin/audit-logs?limit=100'); if (r.ok) auditLogs.value = (await r.json()).items }
async function loadAdminCourses() {
  const r = await apiFetch('/api/courses')
  if (r.ok) {
    adminCourses.value = (await r.json()).items
    if (!adminCourses.value.some((course) => course.course_id === memberCourseId.value)) {
      memberCourseId.value = ''
      courseMembers.value = []
    } else {
      await loadCourseMembers()
    }
  }
}
async function loadCourseMembers() {
  if (!memberCourseId.value) { courseMembers.value = []; return }
  const r = await apiFetch(`/api/admin/course-members?course_id=${encodeURIComponent(memberCourseId.value)}`)
  if (r.ok) courseMembers.value = (await r.json()).items
}
async function assignCourseMember() {
  if (!memberCourseId.value || !memberUserId.value) return
  const r = await apiFetch('/api/admin/course-members', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ course_id: memberCourseId.value, user_id: Number(memberUserId.value) }) })
  memberStatus.value = r.ok ? '课程成员已添加。' : '添加失败，请检查用户和课程。'
  if (r.ok) { memberUserId.value = ''; await loadCourseMembers() }
}
async function removeCourseMember(member) {
  const r = await apiFetch(`/api/admin/course-members/${encodeURIComponent(memberCourseId.value)}/${member.user_id}`, { method: 'DELETE' })
  memberStatus.value = r.ok ? '课程成员已移除。' : '移除失败。'
  await loadCourseMembers()
}
async function createUser() { if (!newUser.value.username || !newUser.value.password || !newUser.value.display_name) return; const r = await apiFetch('/api/admin/users',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(newUser.value)}); if(r.ok){newUser.value={username:'',password:'',display_name:'',role:'student'};await loadUsers()} }
async function toggleUser(user) { await apiFetch(`/api/admin/users/${user.id}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({display_name:user.display_name,role:user.role,status:user.status==='active'?'disabled':'active'})}); await loadUsers() }
async function removeUser(user) { if (user.username === 'admin') return; await apiFetch(`/api/admin/users/${user.id}`,{method:'DELETE'}); await loadUsers() }
async function resetUserPassword(user) {
  const newPassword = window.prompt(`为 ${user.display_name} 设置新密码（至少 8 位）`)
  if (!newPassword) return
  const r = await apiFetch(`/api/admin/users/${user.id}/password`, { method: 'PUT', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ new_password: newPassword }) })
  window.alert(r.ok ? '密码已重置。' : '密码重置失败。')
}

async function renderGraph() {
  await nextTick()
  const container = role.value === 'teacher' ? teacherGraphContainer.value : graphContainer.value
  if (!container) return
  renderSvgGraph(container)
}
function renderSvgGraph(container) {
  if (graphView) { try { graphView.destroy() } catch (_) {} graphView = null }
  container.replaceChildren()
  const namespace = 'http://www.w3.org/2000/svg'
  const width = Math.max(container.clientWidth || 900, 680)
  const height = 560
  const svg = document.createElementNS(namespace, 'svg')
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`)
  svg.setAttribute('width', '100%')
  svg.setAttribute('height', String(height))
  svg.classList.add('fallback-graph')
  svg.style.touchAction = 'none'
  const viewBox = { x: 0, y: 0, width, height }
  const applyViewBox = () => svg.setAttribute('viewBox', `${viewBox.x} ${viewBox.y} ${viewBox.width} ${viewBox.height}`)
  svg.dataset.defaultViewBox = `0 0 ${width} ${height}`
  svg.addEventListener('wheel', (event) => {
    event.preventDefault()
    const factor = event.deltaY > 0 ? 1.12 : 0.88
    const point = svg.createSVGPoint(); point.x = event.clientX; point.y = event.clientY
    const local = point.matrixTransform(svg.getScreenCTM().inverse())
    viewBox.x = local.x - (local.x - viewBox.x) * factor; viewBox.y = local.y - (local.y - viewBox.y) * factor
    viewBox.width *= factor; viewBox.height *= factor; applyViewBox()
  }, { passive: false })
  let canvasPan = null
  svg.addEventListener('pointerdown', (event) => { if (event.target === svg) canvasPan = { x: event.clientX, y: event.clientY, viewX: viewBox.x, viewY: viewBox.y } })
  svg.addEventListener('pointermove', (event) => {
    if (!canvasPan) return
    viewBox.x = canvasPan.viewX - (event.clientX - canvasPan.x) * viewBox.width / Math.max(svg.clientWidth, 1)
    viewBox.y = canvasPan.viewY - (event.clientY - canvasPan.y) * viewBox.height / Math.max(svg.clientHeight, 1); applyViewBox()
  })
  svg.addEventListener('pointerup', () => { canvasPan = null }); svg.addEventListener('pointercancel', () => { canvasPan = null })
  const defs = document.createElementNS(namespace, 'defs')
  const marker = document.createElementNS(namespace, 'marker')
  marker.setAttribute('id', 'graph-arrow')
  marker.setAttribute('viewBox', '0 0 10 10')
  marker.setAttribute('refX', '9')
  marker.setAttribute('refY', '5')
  marker.setAttribute('markerWidth', '6')
  marker.setAttribute('markerHeight', '6')
  marker.setAttribute('orient', 'auto-start-reverse')
  const arrow = document.createElementNS(namespace, 'path')
  arrow.setAttribute('d', 'M 0 0 L 10 5 L 0 10 z')
  arrow.setAttribute('fill', '#91a9c0')
  marker.appendChild(arrow)
  defs.appendChild(marker)
  svg.appendChild(defs)
  const visibleNodes = graph.value.nodes.filter((node) => node.labels.includes('Course') || graphTypeFilter.value === '全部类型' || node.properties.type === graphTypeFilter.value)
  const visibleIds = new Set(visibleNodes.map(node => node.id))
  const courseNode = visibleNodes.find((node) => node.labels.includes('Course'))
  const otherNodes = visibleNodes.filter((node) => node !== courseNode)
  const positions = new Map()
  if (courseNode) positions.set(courseNode.id, { x: width / 2, y: height / 2 })
  otherNodes.forEach((node, index) => {
    const angle = (Math.PI * 2 * index / Math.max(otherNodes.length, 1)) - Math.PI / 2
    const radiusX = Math.min(width * 0.38, 330)
    const radiusY = 205
    const storedX = Number(node.properties.position_x)
    const storedY = Number(node.properties.position_y)
    positions.set(node.id, Number.isFinite(storedX) && Number.isFinite(storedY)
      ? { x: storedX, y: storedY }
      : { x: width / 2 + Math.cos(angle) * radiusX, y: height / 2 + Math.sin(angle) * radiusY })
  })
  const edgeElements = []
  graph.value.edges.filter((edge) => visibleIds.has(edge.source) && visibleIds.has(edge.target)).forEach((edge) => {
    const source = positions.get(edge.source)
    const target = positions.get(edge.target)
    if (!source || !target) return
    const line = document.createElementNS(namespace, 'line')
    line.setAttribute('x1', source.x)
    line.setAttribute('y1', source.y)
    line.setAttribute('x2', target.x)
    line.setAttribute('y2', target.y)
    line.setAttribute('stroke', edge.type === 'HAS_KNOWLEDGE_POINT' ? '#d4dfeb' : '#91a9c0')
    line.setAttribute('stroke-width', edge.type === 'HAS_KNOWLEDGE_POINT' ? '1.2' : '2')
    if (edge.type !== 'HAS_KNOWLEDGE_POINT') line.setAttribute('marker-end', 'url(#graph-arrow)')
    svg.appendChild(line)
    const edgeElement = { edge, line, label: null }
    if (edge.type !== 'HAS_KNOWLEDGE_POINT') {
      const edgeLabel = document.createElementNS(namespace, 'text')
      edgeLabel.setAttribute('x', String((source.x + target.x) / 2))
      edgeLabel.setAttribute('y', String((source.y + target.y) / 2 - 6))
      edgeLabel.setAttribute('text-anchor', 'middle')
      edgeLabel.setAttribute('fill', '#526b82')
      edgeLabel.setAttribute('font-size', '11')
      edgeLabel.textContent = relationLabel(edge.type)
      svg.appendChild(edgeLabel)
      edgeElement.label = edgeLabel
    }
    edgeElements.push(edgeElement)
  })
  const updateEdges = (nodeId) => {
    edgeElements.forEach(({ edge, line, label }) => {
      if (edge.source !== nodeId && edge.target !== nodeId) return
      const source = positions.get(edge.source)
      const target = positions.get(edge.target)
      if (!source || !target) return
      line.setAttribute('x1', String(source.x))
      line.setAttribute('y1', String(source.y))
      line.setAttribute('x2', String(target.x))
      line.setAttribute('y2', String(target.y))
      if (label) {
        label.setAttribute('x', String((source.x + target.x) / 2))
        label.setAttribute('y', String((source.y + target.y) / 2 - 6))
      }
    })
  }
  visibleNodes.forEach((node) => {
    const position = positions.get(node.id)
    if (!position) return
    const group = document.createElementNS(namespace, 'g')
    group.classList.add('fallback-node')
    group.setAttribute('transform', `translate(${position.x} ${position.y})`)
    const isCourse = node.labels.includes('Course')
    group.style.cursor = isCourse ? 'default' : 'grab'
    const picked = selectedGraphIds.value.includes(node.id)
    const circle = document.createElementNS(namespace, 'circle')
    circle.setAttribute('r', isCourse ? '36' : picked ? '31' : '27')
    circle.setAttribute('fill', isCourse ? '#f59e0b' : picked ? '#ef4444' : '#5b8ff9')
    circle.setAttribute('stroke', picked ? '#991b1b' : '#ffffff')
    circle.setAttribute('stroke-width', picked ? '5' : '3')
    group.appendChild(circle)
    const label = document.createElementNS(namespace, 'text')
    label.setAttribute('text-anchor', 'middle')
    label.setAttribute('y', isCourse ? '53' : '44')
    label.setAttribute('fill', '#17324d')
    label.setAttribute('font-size', '13')
    label.setAttribute('font-weight', isCourse ? '700' : '600')
    label.textContent = labelOf(node)
    group.appendChild(label)
    if (!isCourse) {
      let dragging = false
      let moved = false
      let pointerOffset = { x: 0, y: 0 }
      group.addEventListener('pointerdown', (event) => {
        event.preventDefault()
        dragging = true
        moved = false
        group.style.cursor = 'grabbing'
        const svgPoint = svg.createSVGPoint()
        svgPoint.x = event.clientX
        svgPoint.y = event.clientY
        const localPoint = svgPoint.matrixTransform(svg.getScreenCTM().inverse())
        pointerOffset = { x: position.x - localPoint.x, y: position.y - localPoint.y }
        group.setPointerCapture?.(event.pointerId)
      })
      group.addEventListener('pointermove', (event) => {
        if (!dragging) return
        const svgPoint = svg.createSVGPoint()
        svgPoint.x = event.clientX
        svgPoint.y = event.clientY
        const localPoint = svgPoint.matrixTransform(svg.getScreenCTM().inverse())
        const nextPosition = {
          x: Math.max(42, Math.min(width - 42, localPoint.x + pointerOffset.x)),
          y: Math.max(42, Math.min(height - 42, localPoint.y + pointerOffset.y)),
        }
        if (Math.abs(nextPosition.x - position.x) > 1 || Math.abs(nextPosition.y - position.y) > 1) moved = true
        position.x = nextPosition.x
        position.y = nextPosition.y
        group.setAttribute('transform', `translate(${position.x} ${position.y})`)
        updateEdges(node.id)
      })
      const finishDrag = (event) => {
        if (!dragging) return
        dragging = false
        group.style.cursor = 'grab'
        group.releasePointerCapture?.(event.pointerId)
        if (moved && role.value === 'teacher' && node.properties.knowledge_id) {
          saveGraphPosition(node.properties.knowledge_id, position.x, position.y)
        }
        if (!moved) { selectedRelation.value = null; focusNode(node.id) }
      }
      group.addEventListener('pointerup', finishDrag)
      group.addEventListener('pointercancel', finishDrag)
    }
    svg.appendChild(group)
  })
  container.appendChild(svg)
}

async function saveGraphPosition(knowledgeId, x, y) {
  await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/graph/layout`, {
    method: 'PUT', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ positions: [{ knowledge_id: knowledgeId, x, y }] }),
  })
}
async function autoLayoutGraph() {
  const nodes = graph.value.nodes.filter(node => node.labels.includes('KnowledgePoint'))
  if (!nodes.length) return
  const container = role.value === 'teacher' ? teacherGraphContainer.value : graphContainer.value
  const width = Math.max(container?.clientWidth || 900, 680), height = 560
  nodes.forEach((node, index) => {
    const angle = (Math.PI * 2 * index / nodes.length) - Math.PI / 2
    node.properties.position_x = width / 2 + Math.cos(angle) * Math.min(width * 0.36, 300)
    node.properties.position_y = height / 2 + Math.sin(angle) * 190
  })
  if (role.value === 'teacher') {
    await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/graph/layout`, { method: 'PUT', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ positions: nodes.map(node => ({ knowledge_id: node.properties.knowledge_id, x: node.properties.position_x, y: node.properties.position_y })) }) })
  }
  await renderGraph()
}
function resetGraphView() {
  const container = role.value === 'teacher' ? teacherGraphContainer.value : graphContainer.value
  const svg = container?.querySelector('svg'); if (svg?.dataset.defaultViewBox) svg.setAttribute('viewBox', svg.dataset.defaultViewBox)
}
async function searchGraphNode() {
  const keyword = graphSearch.value.trim().toLowerCase(); if (!keyword) return
  const node = graph.value.nodes.find((item) => item.labels.includes('KnowledgePoint') && String(item.properties.name || '').toLowerCase().includes(keyword))
  if (!node) { window.alert('没有找到匹配的知识点。'); return }
  await focusNode(node.id); await renderGraph()
}
async function openSource(source) {
  const response = await apiFetch(`/api/chunks/${encodeURIComponent(source.chunk_id)}/source`)
  sourcePreview.value = response.ok ? await response.json() : { title: source.title, content: '来源片段暂时无法读取。' }
}
async function downloadSourceFile(documentId, title) {
  const response = await apiFetch(`/api/documents/${encodeURIComponent(documentId)}/file`); if (!response.ok) return
  downloadBlob(await response.blob(), response.headers.get('content-type') || 'application/octet-stream', title || 'course-document')
}
async function loadCourseVersions() {
  if (role.value !== 'teacher' || !courseId.value) return
  const response = await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/versions`)
  if (response.ok) courseVersions.value = (await response.json()).items || []
}
async function restoreCourseVersion(version) {
  if (!window.confirm('恢复该发布版本会覆盖当前课程图谱，确定继续吗？')) return
  const response = await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/versions/${encodeURIComponent(version.version_id)}/restore`, { method: 'POST' })
  if (!response.ok) { uploadStatus.value = '版本恢复失败，请稍后重试。'; return }
  uploadStatus.value = '已恢复历史发布版本，请重新发布后学生即可看到。'
  await Promise.all([loadCourseVersions(), loadGraph(), loadKnowledgePoints(), loadRelations(), loadTeacherStats()])
}
async function loadTeacherProgress() {
  if (role.value !== 'teacher' || !courseId.value) return
  const response = await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/progress-details`)
  if (response.ok) teacherProgress.value = (await response.json()).items
}
async function loadBehaviorStats() {
  if (role.value !== 'teacher' || !courseId.value) return
  const response = await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/learning-statistics`)
  if (response.ok) { const data = await response.json(); behaviorStats.value = data.items || []; behaviorTrend.value = data.trend || [] }
}
async function batchReview(status) {
  if (!selectedReviewIds.value.length) { reviewStatus.value = '请先选择知识点。'; return }
  const response = await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/knowledge-points/batch-review`, {
    method: 'PUT', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ knowledge_ids: selectedReviewIds.value, status }),
  })
  if (response.ok) {
    const result = await response.json()
    reviewStatus.value = `已批量${status === 'approved' ? '通过' : '驳回'} ${result.updated} 个知识点。`
    selectedReviewIds.value = []
    await Promise.all([loadKnowledgePoints(), loadGraph(), loadPath(), loadTeacherStats()])
  } else reviewStatus.value = '批量审核失败，请稍后重试。'
}
async function exportCourseReport() {
  if (!courseId.value) return
  const response = await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/report`)
  if (!response.ok) { uploadStatus.value = '课程报告生成失败。'; return }
  downloadBlob(JSON.stringify(await response.json(), null, 2), 'application/json;charset=utf-8', `course-report-${courseId.value}.json`)
  uploadStatus.value = '课程分析报告已导出。'
}
function reportRows(report) {
  return [
    ['课程ID', report.course_id],
    ['知识点数量', report.statistics?.knowledge_points || 0],
    ['已通过知识点', report.statistics?.approved_points || 0],
    ['待审核知识点', report.statistics?.candidate_points || 0],
    ['关系数量', report.statistics?.relations || 0],
    ...((report.learning_statistics || []).map(item => [item.display_name, `查看${item.viewed_points || 0}个知识点，提问${item.question_count || 0}次，活动${item.event_count || 0}次`])),
  ]
}
async function exportCourseReportCsv() {
  const response = await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/report`)
  if (!response.ok) return
  const rows = reportRows(await response.json())
  const csv = rows.map(row => row.map(value => `"${String(value ?? '').replaceAll('"', '""')}"`).join(',')).join('\n')
  downloadBlob('\ufeff' + csv, 'text/csv;charset=utf-8', `course-report-${courseId.value}.csv`)
  uploadStatus.value = '课程 CSV 报告已导出。'
}
async function exportCourseReportExcel() {
  const response = await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/report`)
  if (!response.ok) return
  const report = await response.json(), rows = reportRows(report)
  const body = rows.map(row => `<tr><td>${row[0]}</td><td>${row[1]}</td></tr>`).join('')
  downloadBlob(`<html><meta charset="utf-8"><table>${body}</table></html>`, 'application/vnd.ms-excel', `course-report-${courseId.value}.xls`)
  uploadStatus.value = '课程 Excel 报告已导出。'
}
async function printCourseReport() {
  const response = await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/report`)
  if (!response.ok) return
  const report = await response.json()
  const rows = reportRows(report).map(row => `<tr><th>${row[0]}</th><td>${row[1]}</td></tr>`).join('')
  const popup = window.open('', '_blank', 'width=900,height=700')
  if (!popup) return
  popup.document.write(`<html><head><title>课程分析报告</title><style>body{font-family:Arial;padding:32px;color:#17324d}table{border-collapse:collapse;width:100%}th,td{border:1px solid #ccd8e5;padding:10px;text-align:left}th{width:30%;background:#f2f6fa}</style></head><body><h1>课程分析报告</h1><table>${rows}</table><script>window.print()<\/script></body></html>`)
  popup.document.close()
}

async function loadTeacherStats() {
  if (role.value !== 'teacher' || !courseId.value) return
  const response = await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/statistics${chapterQuery()}`)
  if (response.ok) teacherStats.value = await response.json()
  await Promise.all([loadTeacherProgress(), loadBehaviorStats()])
}
function downloadBlob(content, type, filename) {
  const blob = content instanceof Blob ? content : new Blob([content], { type })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}
function exportGraphJson() {
  const name = selectedChapterId.value ? `knowledge-graph-${selectedChapterId.value}` : `knowledge-graph-${courseId.value}`
  downloadBlob(JSON.stringify({ course_id: courseId.value, chapter_id: selectedChapterId.value || null, ...graph.value }, null, 2), 'application/json;charset=utf-8', `${name}.json`)
}
function exportGraphSvg() {
  const container = teacherGraphContainer.value
  const svg = container?.querySelector('svg')
  if (!svg) return
  const source = new XMLSerializer().serializeToString(svg)
  downloadBlob(`<?xml version="1.0" encoding="UTF-8"?>
${source}`, 'image/svg+xml;charset=utf-8', `knowledge-graph-${courseId.value}.svg`)
}
function exportGraphPng() {
  const svg = teacherGraphContainer.value?.querySelector('svg')
  if (!svg) return
  const source = new XMLSerializer().serializeToString(svg)
  const image = new Image()
  const url = URL.createObjectURL(new Blob([source], { type: 'image/svg+xml;charset=utf-8' }))
  image.onload = () => {
    const canvas = document.createElement('canvas')
    canvas.width = 1600
    canvas.height = 1000
    const context = canvas.getContext('2d')
    context.fillStyle = '#f8fbff'
    context.fillRect(0, 0, canvas.width, canvas.height)
    context.drawImage(image, 0, 0, canvas.width, canvas.height)
    canvas.toBlob((blob) => { if (blob) downloadBlob(blob, 'image/png', `knowledge-graph-${courseId.value}.png`) })
    URL.revokeObjectURL(url)
  }
  image.src = url
}
async function clearCurrentChapterExtraction() {
  if (!selectedChapterId.value || !window.confirm('确定清除当前章节的抽取结果吗？资料文件不会删除。')) return
  const response = await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/chapters/${encodeURIComponent(selectedChapterId.value)}/extraction`, { method: 'DELETE' })
  if (response.ok) { uploadStatus.value = '当前章节旧抽取结果已清除，可以重新开始知识抽取。'; await Promise.all([loadGraph(), loadKnowledgePoints(), loadRelations(), loadTeacherStats()]) }
}
async function loadGraph() {
  try {
    error.value = ''
    const chapterQuery = selectedChapterId.value ? `?chapter_id=${encodeURIComponent(selectedChapterId.value)}` : ''
    const response = await apiFetch(`/api/courses/${courseId.value}/graph${chapterQuery}`)
    if (!response.ok) throw new Error(`请求失败：${response.status}`)
    graph.value = await response.json()
    loading.value = false
    await renderGraph()
  } catch (err) {
    error.value = err.message
  } finally {
    loading.value = false
  }
}
async function upload() {
  if (!file.value) { uploadStatus.value = '请先选择要上传的资料。'; return }
  const form = new FormData(); form.append('file', file.value)
  uploadStatus.value = '正在上传并切分文档…'
  const chapterQuery = selectedChapterId.value ? `&chapter_id=${encodeURIComponent(selectedChapterId.value)}` : ''
  try {
    const response = await apiFetch(`/api/documents/upload?course_id=${courseId.value}${chapterQuery}`, { method: 'POST', body: form })
    if (response.ok) {
      const data = await response.json()
      uploadStatus.value = data.ocr_used ? '上传成功，扫描版 PDF 已自动完成 OCR，可开始知识抽取。' : '上传成功，可开始知识抽取。'
      file.value = null
      await loadDocuments(); await loadChunks(); await loadTeacherStats()
    } else {
      let detail = ''
      try { detail = (await response.json()).detail || '' } catch (_) {}
      uploadStatus.value = `上传失败${detail ? `：${detail}` : '，请检查文件格式或服务状态。'}`
    }
  } catch (error) {
    uploadStatus.value = `上传请求失败：${error.message || '无法连接后端服务'}`
  }
}
async function cancelExtraction() {
  if (!extractionJobId.value) return
  await apiFetch(`/api/extraction-jobs/${encodeURIComponent(extractionJobId.value)}`, { method: 'DELETE' })
  extractionBusy.value = false
  uploadStatus.value = '抽取任务已取消。'
}
async function extract() {
  if (!documents.value.length) { uploadStatus.value = '请先点击“上传资料”，确认资料出现在“已上传资料”列表后再开始知识抽取。'; return }
  if (extractionBusy.value) { uploadStatus.value = '当前章节已有抽取任务正在执行。'; return }
  extractionBusy.value = true
  uploadStatus.value = '正在创建抽取任务…'
  try {
    const response = await apiFetch(`/api/courses/${courseId.value}/extract-knowledge${chapterQuery()}`, { method: 'POST' })
    if (!response.ok) { throw new Error((await response.json().catch(() => ({}))).detail || '抽取任务创建失败') }
    const created = await response.json(); extractionJobId.value = created.job_id
    let job = created
    while (job.status === 'queued' || job.status === 'running') {
      uploadStatus.value = `${job.status === 'queued' ? '等待抽取任务开始' : '正在抽取知识点'}… ${job.progress || 0}%`
      await new Promise(resolve => setTimeout(resolve, 800))
      const statusResponse = await apiFetch(`/api/extraction-jobs/${encodeURIComponent(extractionJobId.value)}`)
      if (!statusResponse.ok) throw new Error('无法读取抽取进度')
      job = await statusResponse.json()
    }
    if (job.status === 'completed') {
      const result = job.result || {}, difference = job.difference || {}
      const mode = result.mode === 'llm' ? 'LLM 抽取' : result.mode === 'keyword-fallback' ? '关键词降级抽取' : '抽取'
      uploadStatus.value = `${mode}完成：${result.knowledge_points || 0} 个知识点、${result.relations || 0} 条关系；新增 ${difference.knowledge_points || 0} 个知识点、${difference.relations || 0} 条关系。${result.warning || ''}`
    } else if (job.status !== 'cancelled') uploadStatus.value = `抽取失败：${job.error || '后台任务执行失败'}`
  } catch (error) { uploadStatus.value = `抽取请求失败：${error.message || '无法连接后端服务'}` }
  extractionJobId.value = ''; extractionBusy.value = false
  await Promise.all([loadGraph(), loadKnowledgePoints(), loadRelations(), loadTeacherStats()])
}
async function loadChapterProgress() {
  if (role.value !== 'student' || !courseId.value) return
  const response = await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/chapter-progress`)
  if (response.ok) chapterProgress.value = (await response.json()).items || []
}
async function loadPath() {
  const response = await apiFetch(`/api/courses/${courseId.value}/learning-path${chapterQuery()}`)
  if (response.ok) {
    const data = await response.json()
    path.value = data.items
    mastered.value = data.mastered
  }
}
async function toggleMastered(knowledgeId, nextState = !mastered.value.includes(knowledgeId)) {
  const response = await apiFetch(`/api/courses/${courseId.value}/progress/${encodeURIComponent(knowledgeId)}`, {
    method: 'PUT', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ mastered: nextState }),
  })
  if (!response.ok) return
  await loadPath()
}
function chapterQuery() { return selectedChapterId.value ? `?chapter_id=${encodeURIComponent(selectedChapterId.value)}` : '' }
async function loadChunks() {
  const r = await apiFetch(`/api/courses/${courseId.value}/chunks${chapterQuery()}`)
  if (r.ok) chunks.value = (await r.json()).items
}
async function loadDocuments() {
  const r = await apiFetch(`/api/courses/${courseId.value}/documents${chapterQuery()}`)
  if (r.ok) documents.value = (await r.json()).items
}
async function loadChapters() {
  const r = await apiFetch(`/api/courses/${courseId.value}/chapters`)
  if (r.ok) {
    chapters.value = (await r.json()).items
    if (role.value === 'teacher') {
      if (!chapters.value.some((chapter) => chapter.chapter_id === selectedChapterId.value)) selectedChapterId.value = chapters.value[0]?.chapter_id || ''
      chapterSection.value = chapters.value.find((chapter) => chapter.chapter_id === selectedChapterId.value)?.name || '未选择章节'
    } else {
      selectedChapterId.value = ''
      chapterSection.value = '全部章节'
    }
  }
}
async function addChapter() {
  if (!newChapterName.value.trim()) return
  const r = await apiFetch(`/api/courses/${courseId.value}/chapters`, { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ name: newChapterName.value.trim(), order: chapters.value.length + 1 }) })
  if (r.ok) { newChapterName.value = ''; await loadChapters(); await Promise.all([loadRelations(), loadChunks(), loadDocuments(), loadGraph()]) }
}
async function editChapter(chapter) {
  const name = window.prompt('章节名称', chapter.name)
  if (!name?.trim()) return
  const r = await apiFetch(`/api/courses/${courseId.value}/chapters/${encodeURIComponent(chapter.chapter_id)}`, {
    method: 'PUT', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ name: name.trim(), order: chapter.chapter_order }),
  })
  uploadStatus.value = r.ok ? '章节已更新。' : '章节更新失败。'
  if (r.ok) { await loadChapters(); await Promise.all([loadRelations(), loadChunks(), loadDocuments(), loadGraph()]) }
}
async function removeChapter(chapter) {
  if (!window.confirm(`确定删除章节“${chapter.name}”吗？章节下的资料不会被删除。`)) return
  const r = await apiFetch(`/api/courses/${courseId.value}/chapters/${encodeURIComponent(chapter.chapter_id)}`, { method: 'DELETE' })
  uploadStatus.value = r.ok ? '章节已删除。' : '章节删除失败。'
  if (r.ok) {
    selectedChapterId.value = ''
    await loadChapters()
    await Promise.all([loadRelations(), loadChunks(), loadDocuments(), loadGraph()])
  }
}
async function removeDocument(document) {
  if (!window.confirm(`确定删除资料“${document.title}”吗？删除后将同时移除其文本片段。`)) return
  const r = await apiFetch(`/api/documents/${encodeURIComponent(document.document_id)}`, { method: 'DELETE' })
  uploadStatus.value = r.ok ? '资料已删除。' : '资料删除失败。'
  if (r.ok) { await loadDocuments(); await loadChunks(); await loadGraph() }
}
async function loadKnowledgePoints() {
  const r = await apiFetch(`/api/courses/${courseId.value}/knowledge-points${chapterQuery()}`)
  if (r.ok) knowledgePoints.value = (await r.json()).items.map((item) => ({ ...item }))
}
async function loadRelations() {
  const r = await apiFetch(`/api/courses/${courseId.value}/relations${chapterQuery()}`)
  if (r.ok) relations.value = (await r.json()).items
}
async function savePoint(point, status = point.status) {
  const r = await apiFetch(`/api/knowledge-points/${encodeURIComponent(point.knowledge_id)}`, {
    method: 'PUT', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ name: point.name, type: point.type, status }),
  })
  reviewStatus.value = r.ok ? '知识点已保存。' : '保存失败。'
  await loadKnowledgePoints(); await loadGraph(); await loadPath()
}
async function removePoint(point) {
  if (!window.confirm(`确定删除知识点“${point.name}”吗？`)) return
  const r = await apiFetch(`/api/knowledge-points/${encodeURIComponent(point.knowledge_id)}`, { method: 'DELETE' })
  reviewStatus.value = r.ok ? '知识点已删除。' : '删除失败。'
  await loadKnowledgePoints(); await loadGraph(); await loadPath()
}
async function addPoint() {
  if (!newPoint.value.name.trim()) return
  const r = await apiFetch(`/api/courses/${courseId.value}/knowledge-points`, {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ ...newPoint.value, status: 'approved' }),
  })
  reviewStatus.value = r.ok ? '知识点已添加。' : '添加失败。'
  if (r.ok) newPoint.value = { name: '', type: '概念' }
  await loadKnowledgePoints(); await loadGraph(); await loadPath()
}
async function openPointEditor(point = null) {
  reviewStatus.value = ''
  editorType.value = 'point'
  editorMode.value = point ? 'edit' : 'add'
  editorPoint.value = point ? { ...point } : { name: '', type: '概念', status: 'approved' }
  editorDetail.value = null
  editorDetailLoading.value = false
  editorOpen.value = true
  if (point?.knowledge_id) {
    editorDetailLoading.value = true
    const response = await apiFetch(`/api/knowledge-points/${encodeURIComponent(point.knowledge_id)}/detail`)
    if (response.ok) {
      const detail = await response.json()
      editorDetail.value = { ...detail, key_points_text: (detail.key_points || []).join('\n'), examples_text: (detail.examples || []).join('\n') }
    } else editorDetail.value = null
    editorDetailLoading.value = false
  }
}
async function saveDetail() {
  if (!editorPoint.value?.knowledge_id || !editorDetail.value) return true
  const payload = {
    summary: editorDetail.value.summary || '',
    explanation: editorDetail.value.explanation || '',
    key_points: (editorDetail.value.key_points_text || '').split('\n').map((item) => item.trim()).filter(Boolean),
    examples: (editorDetail.value.examples_text || '').split('\n').map((item) => item.trim()).filter(Boolean),
  }
  const response = await apiFetch(`/api/knowledge-points/${encodeURIComponent(editorPoint.value.knowledge_id)}/detail`, {
    method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload),
  })
  if (response.ok) {
    const detail = await response.json()
    editorDetail.value = { ...detail, key_points_text: (detail.key_points || []).join('\n'), examples_text: (detail.examples || []).join('\n') }
    reviewStatus.value = '知识点和详细内容已保存。'
    return true
  }
  reviewStatus.value = '详细内容保存失败，请检查 MongoDB。'
  return false
}
async function summarizeDetail() {
  if (!editorPoint.value?.knowledge_id || !editorDetail.value) return
  editorDetailLoading.value = true
  const response = await apiFetch(`/api/knowledge-points/${encodeURIComponent(editorPoint.value.knowledge_id)}/detail/summarize`, { method: 'POST' })
  if (response.ok) {
    const detail = await response.json()
    editorDetail.value = { ...detail, key_points_text: (detail.key_points || []).join('\n'), examples_text: (detail.examples || []).join('\n') }
    reviewStatus.value = 'AI 已重新整理详细内容，请确认后保存。'
  } else {
    let detail = ''
    try { detail = (await response.json()).detail || '' } catch (_) {}
    reviewStatus.value = detail || 'AI 整理失败，请检查模型服务。'
  }
  editorDetailLoading.value = false
}
function openRelationEditor(relation = null) {
  reviewStatus.value = ''
  editorType.value = 'relation'
  editorMode.value = relation ? 'edit' : 'add'
  editorRelation.value = relation ? { ...relation } : { source_id: '', target_id: '', relation_type: 'PREREQUISITE_OF' }
  editorOpen.value = true
}
function closeEditor() {
  editorOpen.value = false
  editorPoint.value = null
  editorRelation.value = null
  editorDetail.value = null
  editorDetailLoading.value = false
}
async function saveEditor() {
  if (editorType.value === 'point') {
    if (editorMode.value === 'add') await addPointFromEditor()
    else {
      await savePoint(editorPoint.value, editorPoint.value.status)
      if (editorDetail.value) await saveDetail()
    }
  } else if (editorMode.value === 'add') {
    newRelation.value = { source_id: editorRelation.value.source_id, target_id: editorRelation.value.target_id, relation_type: editorRelation.value.relation_type }
    await addRelation()
  } else {
    await saveRelation(editorRelation.value)
  }
  if (!reviewStatus.value.includes('失败') && !reviewStatus.value.includes('添加失败')) closeEditor()
}
async function addPointFromEditor() {
  if (!editorPoint.value?.name?.trim()) return
  const r = await apiFetch(`/api/courses/${courseId.value}/knowledge-points`, { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ name: editorPoint.value.name.trim(), type: editorPoint.value.type, status: 'approved' }) })
  reviewStatus.value = r.ok ? '知识点已添加。' : '添加失败。'
  if (r.ok) { await loadKnowledgePoints(); await loadGraph(); await loadPath() }
}
async function addRelation() {
  if (!newRelation.value.source_id || !newRelation.value.target_id || newRelation.value.source_id === newRelation.value.target_id) return
  const r = await apiFetch(`/api/courses/${courseId.value}/relations`, { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(newRelation.value) })
  reviewStatus.value = r.ok ? '关系已添加。' : '关系添加失败。'
  await loadRelations(); await loadGraph()
}
async function removeRelation(relation) {
  const r = await apiFetch(`/api/relations/${encodeURIComponent(relation.relation_id)}`, { method: 'DELETE' })
  reviewStatus.value = r.ok ? '关系已删除。' : '关系删除失败。'
  await loadRelations(); await loadGraph()
}
async function saveRelation(relation) {
  const r = await apiFetch(`/api/relations/${encodeURIComponent(relation.relation_id)}`, {
    method: 'PUT', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({ relation_type: relation.relation_type }),
  })
  reviewStatus.value = r.ok ? '关系已更新。' : '关系更新失败。'
  await loadRelations(); await loadGraph()
}
async function removeEditorItem() {
  if (editorType.value === 'point') await removePoint(editorPoint.value)
  else await removeRelation(editorRelation.value)
  closeEditor()
}
async function focusNode(nodeId) {
  if (selectedGraphIds.value.length === 1 && selectedGraphIds.value[0] === nodeId && !selectedRelation.value) {
    selectedGraphIds.value = []; selectedGraphId.value = null; selected.value = null; knowledgeDetail.value = null; return
  }
  selectedRelation.value = null
  selectedGraphIds.value = [nodeId]
  selectedGraphId.value = nodeId
  selected.value = graph.value.nodes.find((item) => item.id === nodeId) || null
  detailLoading.value = true
  const detailResponse = await apiFetch(`/api/knowledge-points/${encodeURIComponent(selected.value?.properties?.knowledge_id || '')}/detail`)
  knowledgeDetail.value = detailResponse.ok ? await detailResponse.json() : null
  detailLoading.value = false
}
async function focusRelation(relation) {
  if (selectedRelation.value?.relation_id === relation.relation_id) {
    selectedRelation.value = null; selectedGraphIds.value = []; selectedGraphId.value = null; selected.value = null; knowledgeDetail.value = null; return
  }
  selectedRelation.value = relation
  selectedGraphIds.value = [relation.source_id, relation.target_id]
  selectedGraphId.value = relation.source_id
  selected.value = graph.value.nodes.find((item) => item.id === relation.source_id) || null
  knowledgeDetail.value = null
}
async function toggleFullscreen() { graphFullscreen.value = !graphFullscreen.value; await nextTick(); const container = role.value === 'teacher' ? teacherGraphContainer.value : graphContainer.value; if (graphView && container) { try { graphView.setSize(container.clientWidth, container.clientHeight) } catch (_) {} } }
async function ask() {
  if (!question.value.trim() || asking.value) return
  asking.value = true; answer.value = null
  const r = await apiFetch(`/api/courses/${courseId.value}/ask`, { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ question: question.value, chapter_id: selectedChapterId.value || null }) })
  answer.value = r.ok ? await r.json() : { answer: '问答服务暂时不可用，请稍后重试。', sources: [] }
  asking.value = false
}
async function loadCourses() { const r = await apiFetch('/api/courses'); if (r.ok) { courses.value = (await r.json()).items; error.value = '' } }
async function addCourse() {
  if (!newCourse.value.course_id || !newCourse.value.name) return
  const r = await apiFetch('/api/courses', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(newCourse.value) })
  if (r.ok) { const created = await r.json(); newCourse.value = { course_id: '', name: '', description: '' }; await loadCourses(); courseId.value = created.course_id; await switchCourse() }
}
async function editCourse(course) {
  const name = window.prompt('课程名称', course.name || course.course_id)
  if (!name?.trim()) return
  const description = (window.prompt('课程简介', course.description || '') ?? course.description) || ''
  const r = await apiFetch(`/api/courses/${encodeURIComponent(course.course_id)}`, { method: 'PUT', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ course_id: course.course_id, name: name.trim(), description }) })
  if (r.ok) await loadCourses()
}
async function publishCourse(published = true, course = courses.value.find((item) => item.course_id === selectedCourse.value)) {
  if (!course) return
  const action = published ? (course.published === true ? '重新发布' : '发布') : '撤回发布'
  if (!window.confirm(`确定${action}课程图谱“${course.name || course.course_id}”吗？`)) return
  const r = await apiFetch(`/api/courses/${encodeURIComponent(course.course_id)}/publish`, {
    method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ published }),
  })
  if (r.ok) {
    const updated = await r.json()
    courses.value = courses.value.map((item) => item.course_id === updated.course_id ? { ...item, ...updated } : item)
    await loadCourseVersions()
    uploadStatus.value = published ? '课程知识图谱已发布，学生现在可以查看最新内容。' : '课程已撤回发布，学生暂时不可见。'
    await loadTeacherStats()
  } else {
    uploadStatus.value = `${action}失败，请稍后重试。`
  }
}

async function removeCourse(course) {
  if (!window.confirm(`确定删除课程“${course.name || course.course_id}”及其资料和图谱吗？`)) return
  const r = await apiFetch(`/api/courses/${encodeURIComponent(course.course_id)}`, { method: 'DELETE' })
  if (r.ok) { selectedCourse.value = ''; courses.value = courses.value.filter((item) => item.course_id !== course.course_id); if (courseId.value === course.course_id) { courseId.value = ''; documents.value = []; chapters.value = []; graph.value = { nodes: [], edges: [] } } }
}
async function switchCourse() { selectedCourse.value = courseId.value; selected.value = null; answer.value = null; selectedChapterId.value = ''; await loadChapters(); await Promise.all([loadKnowledgePoints(), loadRelations(), loadPath(), loadChapterProgress(), loadChunks(), loadDocuments(), loadGraph(), loadTeacherStats()]) }
async function switchChapter() {
  chapterSection.value = chapters.value.find((chapter) => chapter.chapter_id === selectedChapterId.value)?.name || '未选择章节'
  selected.value = null
  selectedRelation.value = null
  selectedGraphIds.value = []
  await Promise.all([loadKnowledgePoints(), loadRelations(), loadPath(), loadChunks(), loadDocuments(), loadGraph(), loadTeacherStats()])
}
const teacherAdvice = () => {
  if (!selectedCourse.value) return '先从左侧选择一门课程，我会陪你整理知识图谱。'
  if (!chunks.value.length) return '这门课还没有资料，先上传 PDF、DOCX、TXT 或 Markdown。'
  const pending = knowledgePoints.value.filter((item) => item.status === 'candidate').length
  if (pending) return `当前有 ${pending} 个知识点待审核，建议先确认名称和类型。`
  if (!graph.value.nodes.length) return '图谱还没有节点，可以点击“开始知识抽取”。'
  return '当前图谱已准备好，可以检查关系或点击全屏查看整体结构。'
}
onMounted(() => { loading.value = false })

const labelOf = (node) => {
  const value = node.properties.name || node.properties.title || node.properties.content || node.labels[0]
  return value.length > 18 ? `${value.slice(0, 18)}…` : value
}
</script>

<template>
  <main v-if="!loggedIn" class="login-page"><section class="login-card"><div class="brand-mark">SmartLearn</div><h1>课程知识图谱智能学习平台</h1><p class="subtitle">面向教师、学生和管理员的智能课程学习空间</p><div class="role-tabs"><button v-for="item in [{id:'student',label:'学生登录'},{id:'teacher',label:'教师登录'},{id:'admin',label:'管理员登录'}]" :key="item.id" :class="{active: loginRole === item.id}" @click="loginRole=item.id">{{ item.label }}</button></div><input v-model="username" placeholder="账号" @keyup.enter="login" /><input v-model="password" type="password" placeholder="密码" @keyup.enter="login" /><button class="login-button" @click="login" :disabled="loginLoading">{{ loginLoading ? '登录中…' : '登录' }}</button><p v-if="loginError" class="error">{{ loginError }}</p></section></main>
  <main v-else class="page" :class="{'teacher-page': role === 'teacher', 'student-page': role === 'student'}">
    <h1>{{ selectedCourse ? `${courses.find(course => course.course_id === selectedCourse)?.name || selectedCourse} · 课程知识图谱` : '课程知识图谱智能学习平台' }}</h1>
    <div class="topbar"><p class="subtitle">{{ role === 'teacher' ? '教师课程管理工作台' : role === 'admin' ? '平台用户与权限管理工作台' : '学生学习与智能导航工作台' }}</p><div><span class="user-chip">{{ username }} · {{ role === 'teacher' ? '教师' : role === 'admin' ? '管理员' : '学生' }}</span><button @click="changePassword">修改密码</button><button @click="logout">退出登录</button></div></div>
    <nav class="toolbar role-toolbar"><span>当前身份：{{ role === 'teacher' ? '教师端' : role === 'student' ? '学生端' : '管理员端' }}</span></nav>
    <section v-if="role === 'admin'" class="admin-dashboard"><h2>管理员控制台</h2><div class="user-create"><input v-model="newUser.username" placeholder="账号" /><input v-model="newUser.password" placeholder="初始密码" type="password" /><input v-model="newUser.display_name" placeholder="姓名" /><select v-model="newUser.role"><option value="student">学生</option><option value="teacher">教师</option><option value="admin">管理员</option></select><button @click="createUser">新增用户</button></div><div class="user-table"><div class="user-row user-head"><span>账号</span><span>姓名</span><span>身份</span><span>状态</span><span>操作</span></div><div v-for="user in users" :key="user.id" class="user-row"><span>{{ user.username }}</span><span>{{ user.display_name }}</span><span>{{ user.role }}</span><span>{{ user.status }}</span><span><button @click="toggleUser(user)">{{ user.status === 'active' ? '禁用' : '启用' }}</button><button @click="resetUserPassword(user)">重置密码</button><button class="danger" @click="removeUser(user)">删除</button></span></div></div></section>
    <section v-if="role === 'admin'" class="admin-dashboard course-members-dashboard"><h2>课程成员分配</h2><div class="user-create"><select v-model="memberCourseId" @change="loadCourseMembers"><option value="">选择课程</option><option v-for="course in adminCourses" :key="course.course_id" :value="course.course_id">{{ course.name || course.course_id }}</option></select><select v-model="memberUserId"><option value="">选择用户</option><option v-for="user in users.filter(item => item.role !== 'admin' && item.status === 'active')" :key="user.id" :value="user.id">{{ user.display_name }} · {{ user.role === 'teacher' ? '教师' : '学生' }}</option></select><button @click="assignCourseMember">添加成员</button></div><p class="status">{{ memberStatus }}</p><div class="user-table"><div class="user-row user-head"><span>姓名</span><span>账号</span><span>身份</span><span>进度</span><span>操作</span></div><div v-for="member in courseMembers" :key="member.user_id" class="user-row"><span>{{ member.display_name }}</span><span>{{ member.username }}</span><span>{{ member.role === 'teacher' ? '教师' : '学生' }}</span><span>{{ member.progress }}%</span><span><button class="danger" @click="removeCourseMember(member)">移除</button></span></div><p v-if="memberCourseId && !courseMembers.length" class="hint">当前课程暂无成员。</p></div></section>
    <section v-if="role === 'admin'" class="admin-dashboard audit-dashboard"><div class="panel-title"><h2>操作审计日志</h2><button @click="loadAuditLogs">刷新</button></div><div class="audit-list"><div v-for="log in auditLogs" :key="log.id" class="audit-row"><span>{{ log.created_at }}</span><strong>{{ log.display_name || log.username || '系统' }}</strong><span>{{ log.action }}</span><small>{{ log.resource_id || '' }}</small></div><p v-if="!auditLogs.length" class="hint">暂无操作记录。</p></div></section>
    <aside v-if="role === 'teacher'" class="course-sidebar"><h2>课程管理</h2><div class="sidebar-create"><input v-model="newCourse.course_id" placeholder="课程ID" /><input v-model="newCourse.name" placeholder="课程名称" /><input v-model="newCourse.description" placeholder="课程简介" /><button @click="addCourse">＋ 创建课程</button></div><h2 class="my-course-title">我的课程</h2><div v-for="course in courses" :key="course.course_id" class="course-item"><button class="course-select" :class="{selected: selectedCourse === course.course_id}" @click="courseId=course.course_id; switchCourse()"><span>{{ course.name || course.course_id }}</span><small :class="course.published === false ? 'course-draft' : 'course-published'">{{ course.published === false ? '草稿' : '已发布' }}</small></button><button class="course-action" @click="editCourse(course)" title="编辑课程">✎</button><button class="course-action danger" @click="removeCourse(course)" title="删除课程">×</button></div></aside>
    <aside v-if="role === 'student'" class="course-sidebar student-sidebar"><h2>我的课程</h2><button v-for="course in courses" :key="course.course_id" :class="{selected: selectedCourse === course.course_id}" @click="courseId=course.course_id; switchCourse()">{{ course.name || course.course_id }}</button></aside>
    <section v-if="role === 'student' && selectedCourse" class="student-summary"><div><span>已学习知识点</span><strong>{{ mastered.length }}</strong></div><div><span>待学习知识点</span><strong>{{ path.length }}</strong></div><div class="progress-track"><i :style="{width: `${path.length + mastered.length ? mastered.length / (path.length + mastered.length) * 100 : 0}%`}"></i></div></section><section v-if="role === 'student' && selectedCourse && chapterProgress.length" class="panel chapter-progress-panel"><div class="panel-title"><h2>章节学习进度</h2><span>按已掌握知识点统计</span></div><div class="chapter-progress-grid"><article v-for="chapter in chapterProgress" :key="chapter.chapter_id"><div class="panel-title"><strong>{{ chapter.name }}</strong><span>{{ chapter.progress }}%</span></div><div class="progress-track"><i :style="{width: `${chapter.progress}%`}"></i></div><small>{{ chapter.mastered }}/{{ chapter.total }} 个知识点</small></article></div></section>
    <section v-if="role === 'student' && selectedCourse" class="panel qa-panel student-content"><h2>课程知识对话</h2><p class="hint">可以询问当前课程或章节中的任何问题。</p><div class="ask-row"><input v-model="question" @keyup.enter="ask" placeholder="例如：什么是机器学习？" /><button @click="ask" :disabled="asking">{{ asking ? '检索中…' : '提问' }}</button></div><div v-if="answer" class="answer"><h3>回答 <small v-if="answer.warning" class="answer-warning">{{ answer.warning }}</small></h3><p>{{ answer.answer }}</p><div v-if="answer.sources.length" class="sources"><span>参考来源：</span><em v-for="source in answer.sources" :key="source.chunk_id">{{ source.title }}{{ source.page_start ? ` · 第${source.page_start}${source.page_end && source.page_end !== source.page_start ? `-${source.page_end}` : ''}页` : '' }}</em></div></div></section>
    <section v-if="role === 'student' && selectedCourse" class="panel student-content learning-path-panel"><div class="panel-title"><h2>推荐学习路径</h2><span>{{ path.length ? '按前置关系推荐' : '当前课程已全部掌握' }}</span></div><p v-if="!path.length" class="path-complete">太棒了，所有已审核知识点都已完成。</p><div v-else class="learning-path-list"><article v-for="(item, index) in path" :key="item.knowledge_id" :class="['learning-path-item', {blocked: !item.ready}]"><span class="path-order">{{ index + 1 }}</span><div><h3>{{ item.name }}</h3><p>{{ item.type || '知识点' }} · {{ item.ready ? '可以开始学习' : `需先掌握：${item.prerequisites.filter(point => !mastered.includes(point.knowledge_id)).map(point => point.name).join('、')}` }}</p></div><button @click="toggleMastered(item.knowledge_id, true)" :disabled="!item.ready">标记已掌握</button></article></div><details v-if="mastered.length" class="mastered-list"><summary>查看已掌握知识点（{{ mastered.length }}）</summary><button v-for="point in knowledgePoints.filter(item => mastered.includes(item.knowledge_id))" :key="point.knowledge_id" @click="toggleMastered(point.knowledge_id, false)">{{ point.name }} · 撤销掌握</button></details></section>
    <template v-if="role === 'teacher' && selectedCourse">
       <section class="chapter-header"><span>当前课程</span><h2>{{ courses.find(course => course.course_id === selectedCourse)?.name || selectedCourse }} <small :class="courses.find(course => course.course_id === selectedCourse)?.published === false ? 'course-draft' : 'course-published'">{{ courses.find(course => course.course_id === selectedCourse)?.published === false ? '草稿' : '已发布' }}</small></h2><div class="chapter-line"><select v-model="selectedChapterId" @change="switchChapter"><option value="">选择章节</option><option v-for="chapter in chapters" :key="chapter.chapter_id" :value="chapter.chapter_id">{{ chapter.name }}</option></select><input v-model="newChapterName" placeholder="新章节名称" @keyup.enter="addChapter" /><button @click="addChapter">新增章节</button><button v-if="selectedChapterId" @click="editChapter(chapters.find(chapter => chapter.chapter_id === selectedChapterId))">编辑章节</button><button v-if="selectedChapterId" class="danger" @click="removeChapter(chapters.find(chapter => chapter.chapter_id === selectedChapterId))">删除章节</button><p>章节知识图谱与知识关系管理</p></div></section>
       <section class="panel"><h2>{{ chapterSection }} · 资料与图谱制作</h2><div class="upload-row"><input type="file" accept=".pdf,.docx,.txt,.md,.markdown" @change="file = $event.target.files[0]" /><button @click="upload">上传资料</button><button @click="extract" :disabled="extractionBusy">{{ extractionBusy ? '抽取中…' : '开始知识抽取' }}</button><button v-if="extractionBusy" class="danger" @click="cancelExtraction">取消抽取</button><button v-if="selectedChapterId" class="danger" @click="clearCurrentChapterExtraction">清除本章抽取</button></div><p class="status">{{ uploadStatus }}</p><div class="document-list"><div class="panel-title"><h3>已上传资料</h3><span>{{ documents.length }} 份</span></div><div v-for="document in documents" :key="document.document_id" class="document-row"><span><strong>{{ document.title }}</strong><small>{{ document.file_type?.toUpperCase() }} · {{ document.chunks }} 个片段 · {{ document.page_count || 1 }} 页</small></span><button class="danger" @click="removeDocument(document)">删除</button></div><p v-if="!documents.length" class="hint">暂无已上传资料。</p></div></section>
       <section class="teacher-stat-grid"><article><span>资料</span><strong>{{ teacherStats.documents }}</strong></article><article><span>知识点</span><strong>{{ teacherStats.knowledge_points }}</strong></article><article><span>待审核</span><strong>{{ teacherStats.candidate_points }}</strong></article><article><span>已通过</span><strong>{{ teacherStats.approved_points }}</strong></article><article><span>知识关系</span><strong>{{ teacherStats.relations }}</strong></article><article><span>学生</span><strong>{{ teacherStats.student_count }}</strong></article><article><span>平均进度</span><strong>{{ teacherStats.average_progress }}%</strong></article></section><section class="batch-review-panel"><div class="panel-title"><h3>批量审核候选知识点</h3><span>{{ selectedReviewIds.length }} 项已选择</span></div><div class="batch-review-list"><label v-for="point in knowledgePoints.filter(item => item.status === 'candidate')" :key="point.knowledge_id"><input type="checkbox" :value="point.knowledge_id" v-model="selectedReviewIds" />{{ point.name }}</label><p v-if="!knowledgePoints.some(item => item.status === 'candidate')" class="hint">当前没有待审核知识点。</p></div><div class="batch-review-actions"><button class="approve" @click="batchReview('approved')">批量通过</button><button class="reject" @click="batchReview('rejected')">批量驳回</button></div><p class="status">{{ reviewStatus }}</p></section><section class="teacher-progress-panel"><button class="progress-toggle" @click="teacherProgressOpen=!teacherProgressOpen">{{ teacherProgressOpen ? '收起学生进度' : '查看学生进度明细' }}</button><button class="progress-toggle" @click="behaviorOpen=!behaviorOpen; loadBehaviorStats()">{{ behaviorOpen ? '收起学习行为' : '查看学习行为' }}</button><div v-if="teacherProgressOpen" class="progress-detail-list"><article v-for="student in teacherProgress" :key="student.user_id"><div><strong>{{ student.display_name }}</strong><small>{{ student.username }} · {{ student.progress }}%</small></div><p>{{ student.mastered_points?.length ? `已掌握：${student.mastered_points.join('、')}` : '尚未标记掌握知识点' }}</p></article><p v-if="!teacherProgress.length" class="hint">当前课程暂无学生。</p></div><div v-if="behaviorOpen" class="progress-detail-list behavior-list"><article v-for="student in behaviorStats" :key="student.user_id"><div><strong>{{ student.display_name }}</strong><small>{{ student.username }} · 最近活动：{{ student.last_active_at || '暂无' }}</small></div><p>查看知识点 {{ student.viewed_points || 0 }} 个 · 提问 {{ student.question_count || 0 }} 次 · 掌握操作 {{ student.mastery_actions || 0 }} 次 · 活动 {{ student.event_count || 0 }} 次</p></article><p v-if="!behaviorStats.length" class="hint">暂无学习行为记录。</p><div v-if="behaviorTrend.length" class="behavior-trend"><strong>近 14 天学习趋势</strong><div class="trend-bars"><span v-for="item in behaviorTrend" :key="item.day" :style="{height: `${Math.max(8, Math.min(100, Number(item.event_count || 0) * 12))}%`}" :title="`${item.day}：${item.event_count} 次活动`"><i></i><small>{{ String(item.day).slice(5) }}</small></span></div></div></div></section><section :class="['teacher-workspace', {fullscreen: graphFullscreen}]"><div class="workspace-graph"><div class="workspace-title"><h2>{{ chapterSection }} · 知识图谱</h2><div class="graph-export-actions"><input v-model="graphSearch" class="graph-search" placeholder="搜索知识点" @keyup.enter="searchGraphNode" /><button @click="searchGraphNode">定位</button><button @click="resetGraphView">复位</button><button @click="autoLayoutGraph">自动布局</button><select v-model="graphTypeFilter" @change="renderGraph"><option>全部类型</option><option v-for="type in [...new Set(knowledgePoints.map(item => item.type).filter(Boolean))]" :key="type">{{ type }}</option></select><button class="compact-publish" @click="publishCourse(true)">{{ courses.find(course => course.course_id === selectedCourse)?.published === true ? '重新发布' : '发布图谱' }}</button><button v-if="courses.find(course => course.course_id === selectedCourse)?.published === true" class="compact-withdraw" @click="publishCourse(false)">撤回</button><button class="compact-version" @click="versionsOpen=!versionsOpen; loadCourseVersions()">版本</button><button @click="exportCourseReport">导出报告</button><button @click="exportCourseReportCsv">导出 CSV</button><button @click="exportCourseReportExcel">导出 Excel</button><button @click="printCourseReport">打印/PDF</button><button @click="exportGraphPng">导出 PNG</button><button @click="exportGraphSvg">导出 SVG</button><button @click="exportGraphJson">导出数据</button><button @click="toggleFullscreen">{{ graphFullscreen ? '退出全屏' : '全屏显示' }}</button></div></div><div ref="teacherGraphContainer" class="graph-container"></div><div v-if="versionsOpen" class="version-panel"><div class="panel-title"><strong>历史发布版本</strong><button class="modal-close" @click="versionsOpen=false">×</button></div><p v-if="!courseVersions.length" class="hint">暂无历史发布版本。</p><div v-for="version in courseVersions" :key="version.version_id" class="version-row"><span>{{ new Date(version.created_at).toLocaleString() }}</span><button @click="restoreCourseVersion(version)">恢复</button></div></div></div><aside class="workspace-inspector"><div class="inspector-heading"><h2>节点</h2><button class="mini-add" @click="openPointEditor()">＋ 添加</button></div><div class="inspector-list"><button v-for="node in graph.nodes.filter(item => item.labels.includes('KnowledgePoint'))" :key="node.id" :class="{picked:selectedGraphIds.includes(node.id)}" @click="selectedRelation=null;focusNode(node.id);openPointEditor(knowledgePoints.find(point => point.knowledge_id === node.properties.knowledge_id) || node.properties)">{{ node.properties.name }}</button><p v-if="!knowledgePoints.length" class="hint">暂无知识点。</p></div><div class="inspector-heading"><h2>关系</h2><button class="mini-add" @click="openRelationEditor()">＋ 添加</button></div><div class="inspector-list relation-inspector"><button v-for="relation in relations" :key="relation.relation_id" :class="{picked:selectedRelation?.relation_id===relation.relation_id}" @click="focusRelation(relation);openRelationEditor(relation)">{{ relation.source_name }} → {{ relation.target_name }}</button><p v-if="!relations.length" class="hint">暂无关系。</p></div></aside></section>
       <div v-if="editorOpen" class="editor-modal-backdrop" @click.self="closeEditor"><section class="editor-modal"><div class="panel-title"><h2>{{ editorType === 'point' ? (editorMode === 'add' ? '添加知识点' : '编辑知识点') : (editorMode === 'add' ? '添加关系' : '编辑关系') }}</h2><button class="modal-close" @click="closeEditor">×</button></div><template v-if="editorType === 'point'"><label>名称<input v-model="editorPoint.name" placeholder="知识点名称" /></label><label>类型<select v-model="editorPoint.type"><option>概念</option><option>技术</option><option>方法</option><option>领域</option><option>原则</option><option>风险</option></select></label><label v-if="editorMode === 'edit'">审核状态<select v-model="editorPoint.status"><option value="candidate">待审核</option><option value="approved">已通过</option><option value="rejected">已驳回</option></select></label><div v-if="editorMode === 'edit'" class="detail-review"><h3>知识点详细内容</h3><p v-if="editorDetailLoading" class="hint">正在加载详细内容…</p><p v-else-if="!editorDetail" class="hint">暂无详细内容，可能需要重新执行知识抽取。</p><template v-else><p v-if="editorDetail.summary" class="detail-summary">{{ editorDetail.summary }}</p><p v-if="editorDetail.explanation">{{ editorDetail.explanation }}</p><div v-if="editorDetail.key_points?.length"><h4>关键要点</h4><ul><li v-for="item in editorDetail.key_points" :key="item">{{ item }}</li></ul></div><div v-if="editorDetail.examples?.length"><h4>资料中的例子</h4><ul><li v-for="item in editorDetail.examples" :key="item">{{ item }}</li></ul></div><div v-if="editorDetail.source_chunks?.length" class="detail-sources"><h4>来源片段</h4><p v-for="source in editorDetail.source_chunks" :key="source.chunk_id">{{ source.title }} · 第{{ source.page_start || 1 }}{{ source.page_end && source.page_end !== source.page_start ? `-${source.page_end}` : '' }}页</p></div></template></div></template><template v-else><label>起点<select v-model="editorRelation.source_id" :disabled="editorMode === 'edit'"><option value="">选择起点</option><option v-for="point in knowledgePoints" :key="point.knowledge_id" :value="point.knowledge_id">{{ point.name }}</option></select></label><label>关系类型<select v-model="editorRelation.relation_type"><option value="INCLUDES">包含关系</option><option value="PREREQUISITE_OF">前置关系</option><option value="RELATED_TO">相关关系</option><option value="GOVERNED_BY">治理关系</option></select></label><label>终点<select v-model="editorRelation.target_id" :disabled="editorMode === 'edit'"><option value="">选择终点</option><option v-for="point in knowledgePoints" :key="point.knowledge_id" :value="point.knowledge_id">{{ point.name }}</option></select></label></template><p class="status">{{ reviewStatus }}</p><div class="editor-actions"><button @click="saveEditor">保存</button><button v-if="editorType === 'point' && editorMode === 'edit' && editorPoint.status !== 'approved'" class="approve" @click="editorPoint.status='approved';saveEditor()">通过</button><button v-if="editorType === 'point' && editorMode === 'edit' && editorPoint.status === 'candidate'" class="reject" @click="editorPoint.status='rejected';saveEditor()">驳回</button><button v-if="editorMode === 'edit'" class="danger" @click="editorType === 'point' ? removePoint(editorPoint) : removeRelation(editorRelation);closeEditor()">删除</button></div></section></div>
    </template>
    <p v-if="(role === 'teacher' || role === 'student') && !selectedCourse" class="empty-workspace">请选择左侧课程，右侧将显示课程内容。</p><p v-else-if="loading">正在加载图谱……</p>
    <p v-else-if="error" class="error">{{ error }}</p>
    <section v-else-if="role === 'student' && selectedCourse" class="student-learning-grid">
      <div :class="['card', 'student-graph-card', {fullscreen: graphFullscreen}]"><div class="panel-title"><h2>课程知识图谱</h2><div class="graph-actions"><select v-model="selectedChapterId" @change="switchChapter"><option value="">全部章节</option><option v-for="chapter in chapters" :key="chapter.chapter_id" :value="chapter.chapter_id">{{ chapter.name }}</option></select><div class="stats"><span>节点 {{ graph.nodes.length }}</span><span>关系 {{ graph.edges.length }}</span></div><button @click="toggleFullscreen">{{ graphFullscreen ? '退出全屏' : '全屏显示' }}</button></div></div><div ref="graphContainer" class="graph-container"></div><p class="hint">点击图谱节点可查看并高亮对应知识点。</p></div>
      <div class="student-right-column"><div class="panel student-knowledge-card"><h2>知识点</h2><div class="student-list"><button v-for="node in graph.nodes.filter(item => item.labels.includes('KnowledgePoint'))" :key="node.id" :class="{picked:selectedGraphIds.includes(node.id)}" @click="selectedRelation=null;focusNode(node.id)">{{ node.properties.name }}</button></div><h2 class="relation-title">知识关系</h2><div class="student-list relation-list"><button v-for="relation in relations" :key="relation.relation_id" :class="{picked:selectedRelation?.relation_id===relation.relation_id}" @click="focusRelation(relation)">{{ relation.source_name }} → {{ relation.target_name }}</button></div></div><section v-if="selected || selectedRelation" class="panel student-detail-card"><h2>{{ selectedRelation ? '知识关系详情' : '知识点详情' }}</h2><div v-if="selected"><h3>{{ selected.properties.name }}</h3><p>类型：{{ selected.properties.type || '知识点' }}</p><p>状态：{{ selected.properties.status || '待学习' }}</p><p v-if="detailLoading" class="hint">正在加载详细内容…</p><template v-else-if="knowledgeDetail"><p class="detail-summary">{{ knowledgeDetail.summary }}</p><p v-if="knowledgeDetail.explanation">{{ knowledgeDetail.explanation }}</p><h4 v-if="knowledgeDetail.key_points?.length">关键要点</h4><ul v-if="knowledgeDetail.key_points?.length"><li v-for="item in knowledgeDetail.key_points" :key="item">{{ item }}</li></ul><h4 v-if="knowledgeDetail.examples?.length">资料中的例子</h4><ul v-if="knowledgeDetail.examples?.length"><li v-for="item in knowledgeDetail.examples" :key="item">{{ item }}</li></ul><div v-if="knowledgeDetail.source_chunks?.length" class="detail-sources"><h4>来源资料</h4><button v-for="source in knowledgeDetail.source_chunks" :key="source.chunk_id" class="source-link" @click="openSource(source)">{{ source.title }} · 第{{ source.page_start || 1 }}{{ source.page_end && source.page_end !== source.page_start ? `-${source.page_end}` : '' }}页 · 查看原文</button></div><small v-if="knowledgeDetail.storage === 'mongodb'" class="storage-badge">详细内容来自 MongoDB</small></template></div><div v-if="selectedRelation"><h3>{{ selectedRelation.source_name }} → {{ selectedRelation.target_name }}</h3><p>关系类型：{{ selectedRelation.relation_type }}</p></div></section></div>
    </section>
    <div v-if="sourcePreview" class="detail-edit-backdrop" @click.self="sourcePreview=null"><section class="source-preview-panel"><div class="panel-title"><h2>{{ sourcePreview.title }}</h2><button class="modal-close" @click="sourcePreview=null">×</button></div><p class="hint">{{ sourcePreview.chapter_name || '课程资料' }} · 第{{ sourcePreview.page_start || 1 }}{{ sourcePreview.page_end && sourcePreview.page_end !== sourcePreview.page_start ? `-${sourcePreview.page_end}` : '' }}页</p><pre>{{ sourcePreview.content }}</pre><button v-if="sourcePreview.document_id" @click="downloadSourceFile(sourcePreview.document_id, sourcePreview.title)">下载原始资料</button></section></div><section v-if="editorOpen && editorType === 'point' && editorMode === 'edit' && editorDetail" class="detail-edit-backdrop"><div class="detail-edit-panel"><div class="panel-title"><h2>编辑知识点详细内容</h2><button class="modal-close" @click="closeEditor">×</button></div><div class="detail-edit-actions"><button @click="summarizeDetail" :disabled="editorDetailLoading">{{ editorDetailLoading ? 'AI整理中…' : 'AI整理' }}</button><span class="hint">AI整理后请由教师确认并保存</span></div><label>简要总结<textarea v-model="editorDetail.summary" rows="3" placeholder="面向学生的一句话总结"></textarea></label><label>详细解释<textarea v-model="editorDetail.explanation" rows="5" placeholder="用通俗语言解释这个知识点"></textarea></label><label>关键要点<textarea v-model="editorDetail.key_points_text" rows="5" placeholder="每行填写一个要点"></textarea></label><label>资料中的例子<textarea v-model="editorDetail.examples_text" rows="4" placeholder="每行填写一个例子"></textarea></label><div class="editor-actions"><button class="danger" @click="removeEditorItem">删除知识点</button><span></span><button @click="closeEditor">取消</button><button class="approve" @click="saveEditor">保存详细内容</button></div></div></section><button v-if="role === 'teacher'" class="pet-button" @click="petOpen=!petOpen" aria-label="打开教师助手">✦</button><aside v-if="role === 'teacher' && petOpen" class="pet-panel"><div class="pet-face">◕‿◕</div><strong>图谱助手</strong><p>{{ teacherAdvice() }}</p><button @click="petOpen=false">知道了</button></aside>
  </main>
</template>




