<script setup>
import { nextTick, onMounted, ref, watch } from 'vue'
import { Graph } from '@antv/g6'
import SubmissionReview from './components/SubmissionReview.vue'
import QuestionImport from './components/QuestionImport.vue'
import ProjectOverview from './components/ProjectOverview.vue'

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
const graphZoom = ref(1)
const graphPositionOverrides = new Map()
const GRAPH_ZOOM_MIN = 0.75
const GRAPH_ZOOM_MAX = 2.25
const role = ref('student')
const loggedIn = ref(false)
const projectEntry = window.location.pathname.replace(/\/$/, '') === '/about'
const adminEntry = window.location.pathname.replace(/\/$/, '') === '/admin/login'
const loginRole = ref(adminEntry ? 'admin' : 'student')
const registering = ref(false)
const registrationBusy = ref(false)
const registrationError = ref('')
const registrationNotice = ref('')
const registrationForm = ref({ identity_number: '', phone: '', password: '', confirmPassword: '' })
function chooseLoginRole(value) {
  loginRole.value = value; loginError.value = ''; registrationError.value = ''; registrationNotice.value = ''
}
function toggleRegistration() {
  registering.value = !registering.value; loginError.value = ''; registrationError.value = ''; registrationNotice.value = ''
  password.value = ''; registrationForm.value = { identity_number: '', phone: '', password: '', confirmPassword: '' }
}
async function registerAccount() {
  if (registrationBusy.value) return
  registrationError.value = ''; registrationNotice.value = ''
  const f = registrationForm.value
  if (loginRole.value === 'student' && !f.identity_number.trim()) { registrationError.value = '请填写学号'; return }
  if (!/^1[3-9][0-9]{9}$/.test(f.phone.trim())) { registrationError.value = '请填写11位有效手机号'; return }
  if (f.password.length < 8) { registrationError.value = '密码至少需要8位'; return }
  if (f.password !== f.confirmPassword) { registrationError.value = '两次输入的密码不一致'; return }
  registrationBusy.value = true
  try {
    const response = await apiFetch('/api/auth/register', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({role:loginRole.value, identity_number:f.identity_number.trim(), phone:f.phone.trim(), password:f.password})})
    const data = await response.json()
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : '注册信息格式不正确，请检查编号、手机号和密码')
    username.value = data.username; password.value = ''; registering.value = false
    registrationForm.value = { identity_number: '', phone: '', password: '', confirmPassword: '' }
    registrationNotice.value = '注册成功，请使用学号、教师编号或已登记手机号和密码登录。'
  } catch (err) { registrationError.value = err.message || '注册失败，请稍后重试' }
  finally { registrationBusy.value = false }
}
const username = ref('')
const password = ref('')
const loginError = ref('')
const loginLoading = ref(false)
const authToken = ref('')
const users = ref([])
const auditLogs = ref([])
const newUser = ref({ username: '', password: '', display_name: '', role: 'student' })
const resetTarget = ref(null)
const resetForm = ref({ newPassword: '', confirmPassword: '' })
const resetStatus = ref('')
const resetSubmitting = ref(false)
const resetSucceeded = ref(false)
const resetPasswordInput = ref(null)
const changePasswordOpen = ref(false)
const changePasswordForm = ref({ currentPassword: '', newPassword: '', confirmPassword: '' })
const changePasswordStatus = ref('')
const changePasswordSubmitting = ref(false)
const changePasswordSucceeded = ref(false)
const currentPasswordInput = ref(null)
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
const exportOpen = ref(false)
const exportStatus = ref('')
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
const insights = ref(null)
const assessment = ref(null)
const assessmentAnswers = ref({})
const assessmentBusy = ref(false)
const studentTab = ref('path')
async function loadLearningEvidence() {
  const active = courseId.value
  insights.value = null; assessment.value = null; assessmentAnswers.value = {}
  try {
    const r = await apiFetch(`/api/courses/${active}/assessment`)
    if (!r.ok) throw new Error('前后测数据暂时不可用')
    const data = await r.json()
    if (active !== courseId.value) return
    assessment.value = data
    if (role.value === 'student') {
      const response = await apiFetch(`/api/courses/${active}/diagnostic-insights`)
      if (!response.ok) throw new Error('学情分析暂时不可用')
      const evidence = await response.json()
      if (active === courseId.value) insights.value = evidence
    }
  } catch (err) { if (active === courseId.value) diagnosticStatus.value = err.message }
}
async function exportAssessmentResults() {
  try {
    const response = await apiFetch(`/api/courses/${courseId.value}/assessment-export`)
    if (!response.ok) throw new Error('导出失败，请稍后重试')
    const url = URL.createObjectURL(await response.blob())
    const link = document.createElement('a'); link.href = url; link.download = 'assessment-results.csv'; link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch (err) { diagnosticStatus.value = err.message }
}
async function runAssessment(start = false) {
  if (assessmentBusy.value) return
  assessmentBusy.value = true; diagnosticStatus.value = ''
  const active = courseId.value
  try {
    const response = await apiFetch(`/api/courses/${active}/assessment/${start ? 'start' : 'submit'}`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      ...(start ? {} : {body: JSON.stringify({stage: assessment.value.stage, answers: assessmentAnswers.value})})
    })
    const data = await response.json()
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : '提交失败，请检查所有题目是否已答完')
    if (active === courseId.value) await loadLearningEvidence()
  } catch (err) { if (active === courseId.value) diagnosticStatus.value = err.message }
  finally { assessmentBusy.value = false }
}
const diagnosticQuestions = ref([])
const diagnosticResults = ref([])
const diagnosticAnswers = ref({})
const diagnosticFeedback = ref({})
const diagnosticStatus = ref('')
const diagnosticBusy = ref(false)
const diagnosticForm = ref({ knowledge_id: '', prompt: '', optionsText: '', correct_index: 0, explanation: '', purpose: 'practice', difficulty: 'medium' })
async function loadDiagnostics() {
  diagnosticQuestions.value = []; diagnosticResults.value = []; diagnosticFeedback.value = {}; diagnosticAnswers.value = {}; diagnosticStatus.value = ''
  await loadLearningEvidence()
  const activeCourse = courseId.value
  try {
    const responses = await Promise.all([apiFetch(`/api/courses/${activeCourse}/diagnostics`), apiFetch(`/api/courses/${activeCourse}/diagnostic-results`)])
    const data = await Promise.all(responses.map(r => r.json()))
    if (courseId.value !== activeCourse) return
    if (responses.some(r => !r.ok)) throw new Error('测验暂时不可用，请稍后重新选择课程。')
    diagnosticQuestions.value = data[0].items; diagnosticResults.value = data[1].items
  } catch (err) { if (courseId.value === activeCourse) diagnosticStatus.value = err.message }
}
async function createDiagnostic() {
  if (diagnosticBusy.value) return
  diagnosticBusy.value = true; diagnosticStatus.value = ''
  try {
    const f = diagnosticForm.value
    const r = await apiFetch(`/api/courses/${courseId.value}/diagnostics`, { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ purpose: f.purpose, difficulty: f.difficulty, knowledge_id: f.knowledge_id, prompt: f.prompt, options: f.optionsText.split('\n').map(s => s.trim()).filter(Boolean), correct_index: Number(f.correct_index), explanation: f.explanation }) })
    if (!r.ok) throw new Error('保存失败：请检查题干、解析、选项和正确答案。')
    diagnosticForm.value = { knowledge_id: '', prompt: '', optionsText: '', correct_index: 0, explanation: '', purpose: 'practice', difficulty: 'medium' }
    await loadDiagnostics()
  } catch (err) { diagnosticStatus.value = err.message } finally { diagnosticBusy.value = false }
}
async function deleteDiagnostic(item) {
  if (!window.confirm('确定删除这道题目？历史答题记录会保留。')) return
  const r = await apiFetch(`/api/courses/${courseId.value}/diagnostics/${item.question_id}`, { method: 'DELETE' })
  if (r.ok) await loadDiagnostics(); else diagnosticStatus.value = '删除失败，请重试。'
}
async function submitDiagnostic(item) {
  if (diagnosticBusy.value || diagnosticAnswers.value[item.question_id] === undefined) return
  diagnosticBusy.value = true
  try {
    const r = await apiFetch(`/api/courses/${courseId.value}/diagnostics/${item.question_id}/answer`, { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ selected_index: Number(diagnosticAnswers.value[item.question_id]) }) })
    if (!r.ok) throw new Error('提交失败，请确认课程和题目仍然可用。')
    const result = await r.json()
    diagnosticFeedback.value[item.question_id] = result
    diagnosticResults.value.unshift({ ...result, created_at: new Date().toISOString() })
    await loadLearningEvidence()
  } catch (err) { diagnosticStatus.value = err.message } finally { diagnosticBusy.value = false }
}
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
  try {
    const response = await apiFetch(adminEntry ? '/api/auth/admin/login' : '/api/auth/login', { method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({ username: username.value.trim(), password: password.value, role: loginRole.value }) })
    if (!response.ok) { loginError.value = response.status === 401 ? '账号、密码错误或登录入口不匹配' : '登录服务暂时不可用，请稍后重试。'; return }
    const data = await response.json()
    if (data.user.role !== loginRole.value) { loginError.value = '该账号不属于当前登录入口，请选择正确身份。'; return }
    graphPositionOverrides.clear()
    authToken.value = data.token; role.value = data.user.role; loggedIn.value = true; loginError.value = ''
    if (role.value === 'teacher' || role.value === 'student') await loadCourses()
    if (role.value === 'admin') { await Promise.all([loadUsers(), loadAdminCourses(), loadAuditLogs()]) }
  } catch (_) {
    if (!loggedIn.value) loginError.value = '无法连接服务，请检查 Docker Desktop 和后端是否已启动，然后重试。'
  } finally {
    loginLoading.value = false
  }
}
async function logout() { if (authToken.value) await apiFetch('/api/auth/logout', { method: 'POST' }); loggedIn.value = false; authToken.value = ''; password.value = ''; username.value = ''; courseId.value = ''; selectedCourse.value = ''; graphPositionOverrides.clear(); memberCourseId.value = ''; courses.value = []; adminCourses.value = []; courseMembers.value = [] }
function changePassword() {
  changePasswordForm.value = { currentPassword: '', newPassword: '', confirmPassword: '' }
  changePasswordStatus.value = ''
  changePasswordSucceeded.value = false
  changePasswordOpen.value = true
  nextTick(() => currentPasswordInput.value?.focus())
}
function closeChangePassword() {
  if (changePasswordSubmitting.value) return
  const shouldRelogin = changePasswordSucceeded.value
  changePasswordOpen.value = false
  changePasswordForm.value = { currentPassword: '', newPassword: '', confirmPassword: '' }
  changePasswordStatus.value = ''
  changePasswordSucceeded.value = false
  if (shouldRelogin) {
    authToken.value = ''
    loggedIn.value = false
    password.value = ''
    loginError.value = '密码已修改，请使用新密码重新登录。'
  }
}
async function submitChangePassword() {
  if (changePasswordSubmitting.value || changePasswordSucceeded.value) return
  const { currentPassword, newPassword, confirmPassword } = changePasswordForm.value
  if (!currentPassword) { changePasswordStatus.value = '请输入当前密码。'; return }
  if (newPassword.length < 8) { changePasswordStatus.value = '新密码至少需要 8 位。'; return }
  if (newPassword !== confirmPassword) { changePasswordStatus.value = '两次输入的新密码不一致。'; return }
  changePasswordSubmitting.value = true
  changePasswordStatus.value = ''
  try {
    const response = await apiFetch('/api/auth/password', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }) })
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}))
      changePasswordStatus.value = detail.detail || '密码修改失败，请重试。'
      return
    }
    changePasswordForm.value = { currentPassword: '', newPassword: '', confirmPassword: '' }
    changePasswordSucceeded.value = true
    changePasswordStatus.value = '密码已修改。点击“完成”后，请用新密码重新登录。'
  } catch (_) {
    changePasswordStatus.value = '连接失败，请检查后端服务。'
  } finally {
    changePasswordSubmitting.value = false
  }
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
function resetUserPassword(user) {
  resetTarget.value = user
  resetForm.value = { newPassword: '', confirmPassword: '' }
  resetStatus.value = ''
  resetSucceeded.value = false
  nextTick(() => resetPasswordInput.value?.focus())
}
function closeResetPassword() {
  if (resetSubmitting.value) return
  const resetSelf = resetSucceeded.value && resetTarget.value?.username === username.value
  resetTarget.value = null
  resetForm.value = { newPassword: '', confirmPassword: '' }
  resetStatus.value = ''
  resetSucceeded.value = false
  if (resetSelf) {
    authToken.value = ''
    loggedIn.value = false
    loginError.value = '密码已修改，请使用新密码重新登录。'
  }
}
async function submitResetPassword() {
  if (!resetTarget.value || resetSubmitting.value) return
  if (resetForm.value.newPassword.length < 8) { resetStatus.value = '新密码至少需要 8 位。'; return }
  if (resetForm.value.newPassword !== resetForm.value.confirmPassword) { resetStatus.value = '两次输入的密码不一致。'; return }
  resetSubmitting.value = true
  resetStatus.value = ''
  try {
    const r = await apiFetch(`/api/admin/users/${resetTarget.value.id}/password`, { method: 'PUT', headers: {'Content-Type':'application/json'}, body: JSON.stringify({ new_password: resetForm.value.newPassword }) })
    if (!r.ok) {
      const detail = await r.json().catch(() => ({}))
      resetStatus.value = detail.detail || '密码修改失败，请重试。'
      return
    }
    resetForm.value = { newPassword: '', confirmPassword: '' }
    resetSucceeded.value = true
    resetStatus.value = '密码已修改。该账号需要用新密码重新登录。'
  } catch (_) {
    resetStatus.value = '连接失败，请检查后端服务。'
  } finally {
    resetSubmitting.value = false
  }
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
  const width = Math.max(container.clientWidth || 900, 240)
  const height = Math.max(container.clientHeight || 560, 320)
  const visibleNodes = graph.value.nodes.filter((node) => node.labels.includes('Course') || graphTypeFilter.value === '全部类型' || node.properties.type === graphTypeFilter.value)
  const contentWidth = width
  const contentHeight = height
  const centerX = width / 2
  const centerY = height / 2
  const initialX = 0
  const initialY = 0
  const svg = document.createElementNS(namespace, 'svg')
  svg.setAttribute('viewBox', `${initialX} ${initialY} ${width} ${height}`)
  svg.setAttribute('width', '100%')
  svg.setAttribute('height', '100%')
  svg.classList.add('fallback-graph')
  svg.style.touchAction = 'none'
  const viewBox = { x: initialX, y: initialY, width, height }
  const applyViewBox = () => svg.setAttribute('viewBox', `${viewBox.x} ${viewBox.y} ${viewBox.width} ${viewBox.height}`)
  const maxPanX = () => Math.max(0, contentWidth - viewBox.width)
  const maxPanY = () => Math.max(0, contentHeight - viewBox.height)
  const clampPanX = (x) => Math.max(0, Math.min(maxPanX(), x))
  const clampPanY = (y) => Math.max(0, Math.min(maxPanY(), y))
  let zoomInButton, zoomOutButton
  const setPan = (x, y) => {
    viewBox.x = clampPanX(x)
    viewBox.y = clampPanY(y)
    applyViewBox()
  }
  const setZoom = (nextZoom) => {
    const centerX = viewBox.x + viewBox.width / 2
    const centerY = viewBox.y + viewBox.height / 2
    graphZoom.value = Math.max(GRAPH_ZOOM_MIN, Math.min(GRAPH_ZOOM_MAX, nextZoom))
    viewBox.width = width / graphZoom.value
    viewBox.height = height / graphZoom.value
    viewBox.x = contentWidth > viewBox.width
      ? clampPanX(centerX - viewBox.width / 2)
      : (width - viewBox.width) / 2
    viewBox.y = contentHeight > viewBox.height
      ? clampPanY(centerY - viewBox.height / 2)
      : (height - viewBox.height) / 2
    applyViewBox()
    svg.style.cursor = maxPanX() > 0 || maxPanY() > 0 ? 'grab' : 'default'
    if (zoomInButton) zoomInButton.disabled = graphZoom.value >= GRAPH_ZOOM_MAX
    if (zoomOutButton) zoomOutButton.disabled = graphZoom.value <= GRAPH_ZOOM_MIN
  }
  svg.zoomGraph = (factor) => setZoom(graphZoom.value * factor)
  svg.resetGraphView = () => { setZoom(1); viewBox.x = initialX; viewBox.y = initialY; applyViewBox() }
  graphZoom.value = 1
  let pan = null
  svg.addEventListener('pointerdown', (event) => {
    if ((maxPanX() <= 0 && maxPanY() <= 0) || event.button !== 0 || event.target.closest('.knowledge-node')) return
    event.preventDefault()
    pan = { pointerId: event.pointerId, clientX: event.clientX, clientY: event.clientY, viewX: viewBox.x, viewY: viewBox.y }
    svg.setPointerCapture(event.pointerId)
    svg.style.cursor = 'grabbing'
  })
  svg.addEventListener('pointermove', (event) => {
    if (!pan || event.pointerId !== pan.pointerId || !svg.clientWidth || !svg.clientHeight) return
    const deltaX = (event.clientX - pan.clientX) * viewBox.width / svg.clientWidth
    const deltaY = (event.clientY - pan.clientY) * viewBox.height / svg.clientHeight
    setPan(pan.viewX - deltaX, pan.viewY - deltaY)
  })
  const finishPan = (event) => {
    if (!pan || event.pointerId !== pan.pointerId) return
    pan = null
    svg.style.cursor = maxPanX() > 0 || maxPanY() > 0 ? 'grab' : 'default'
    if (svg.hasPointerCapture(event.pointerId)) svg.releasePointerCapture(event.pointerId)
  }
  svg.addEventListener('pointerup', finishPan)
  svg.addEventListener('pointercancel', finishPan)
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
  const panSurface = document.createElementNS(namespace, 'rect')
  panSurface.setAttribute('width', String(contentWidth))
  panSurface.setAttribute('height', String(contentHeight))
  panSurface.setAttribute('fill', 'transparent')
  svg.appendChild(panSurface)
  const visibleIds = new Set(visibleNodes.map(node => node.id))
  const courseNode = visibleNodes.find((node) => node.labels.includes('Course'))
  const otherNodes = visibleNodes.filter((node) => node !== courseNode).sort((a, b) => String(a.properties.knowledge_id || a.id).localeCompare(String(b.properties.knowledge_id || b.id)))
  const denseGraph = otherNodes.length > 30
  svg.classList.toggle('dense-graph', denseGraph)
  const positions = new Map()
  if (courseNode) positions.set(courseNode.id, { x: centerX, y: centerY })
  otherNodes.forEach((node, index) => {
    const angle = (Math.PI * 2 * index / Math.max(otherNodes.length, 1)) - Math.PI / 2
    const radiusX = Math.max(0, Math.min(width * 0.38, (width - 84) / 2, 330))
    const radiusY = Math.min(height * 0.36, 300)
    const override = graphPositionOverrides.get(node.properties.knowledge_id)
    positions.set(node.id, override
      ? { x: Math.max(42, Math.min(width - 42, override.x * width)), y: Math.max(42, Math.min(height - 42, override.y * height)) }
      : { x: centerX + Math.cos(angle) * radiusX, y: centerY + Math.sin(angle) * radiusY })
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
    if (denseGraph) line.setAttribute('stroke-opacity', edge.type === 'HAS_KNOWLEDGE_POINT' ? '0.18' : '0.85')
    if (edge.type !== 'HAS_KNOWLEDGE_POINT') line.setAttribute('marker-end', 'url(#graph-arrow)')
    svg.appendChild(line)
    const edgeElement = { edge, line, label: null }
    if (edge.type !== 'HAS_KNOWLEDGE_POINT') {
      const edgeLabel = document.createElementNS(namespace, 'text')
      edgeLabel.classList.add('graph-relation-label')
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
    group.style.touchAction = 'none'
    const isCourse = node.labels.includes('Course')
    group.classList.add(isCourse ? 'course-node' : 'knowledge-node')
    group.style.cursor = isCourse ? 'inherit' : 'grab'
    const picked = selectedGraphIds.value.includes(node.id)
    if (picked) group.classList.add('picked')
    const circle = document.createElementNS(namespace, 'circle')
    circle.setAttribute('r', isCourse ? '36' : denseGraph ? picked ? '14' : '7' : picked ? '31' : '27')
    circle.setAttribute('fill', isCourse ? '#f59e0b' : picked ? '#ef4444' : '#5b8ff9')
    circle.setAttribute('stroke', picked ? '#991b1b' : '#ffffff')
    circle.setAttribute('stroke-width', picked ? '5' : '3')
    group.appendChild(circle)
    const label = document.createElementNS(namespace, 'text')
    label.classList.add('fallback-node-label')
    label.style.pointerEvents = 'none'
    label.setAttribute('text-anchor', 'middle')
    label.setAttribute('y', isCourse ? '53' : denseGraph ? '29' : '44')
    label.setAttribute('fill', '#17324d')
    label.setAttribute('font-size', '13')
    label.setAttribute('font-weight', isCourse ? '700' : '600')
    label.textContent = labelOf(node)
    group.appendChild(label)
    const title = document.createElementNS(namespace, 'title')
    title.textContent = labelOf(node)
    group.appendChild(title)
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
          x: Math.max(Math.max(42, viewBox.x + 42), Math.min(Math.min(contentWidth - 42, viewBox.x + viewBox.width - 42), localPoint.x + pointerOffset.x)),
          y: Math.max(Math.max(42, viewBox.y + 42), Math.min(Math.min(contentHeight - 42, viewBox.y + viewBox.height - 42), localPoint.y + pointerOffset.y)),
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
        if (moved && node.properties.knowledge_id) graphPositionOverrides.set(node.properties.knowledge_id, { x: position.x / width, y: position.y / height })
        if (!moved) { selectedRelation.value = null; focusNode(node.id) }
      }
      group.addEventListener('pointerup', finishDrag)
      group.addEventListener('pointercancel', finishDrag)
    }
    svg.appendChild(group)
  })
  container.appendChild(svg)
  const controls = document.createElement('div')
  controls.className = 'graph-zoom-controls'
  zoomInButton = document.createElement('button')
  zoomInButton.type = 'button'
  zoomInButton.textContent = '＋'
  zoomInButton.setAttribute('aria-label', '放大图谱')
  zoomInButton.title = '放大图谱'
  zoomInButton.addEventListener('click', () => svg.zoomGraph(1.25))
  zoomOutButton = document.createElement('button')
  zoomOutButton.type = 'button'
  zoomOutButton.textContent = '−'
  zoomOutButton.setAttribute('aria-label', '缩小图谱')
  zoomOutButton.title = '缩小图谱'
  zoomOutButton.addEventListener('click', () => svg.zoomGraph(0.8))
  controls.append(zoomInButton, zoomOutButton)
  container.appendChild(controls)
}

async function autoLayoutGraph() {
  graphPositionOverrides.clear()
  await renderGraph()
}
function resetGraphView() {
  const container = role.value === 'teacher' ? teacherGraphContainer.value : graphContainer.value
  container?.querySelector('svg')?.resetGraphView?.()
}
async function searchGraphNode() {
  const keyword = graphSearch.value.trim().toLowerCase(); if (!keyword) return
  const node = graph.value.nodes.find((item) => item.labels.includes('KnowledgePoint') && String(item.properties.name || '').toLowerCase().includes(keyword))
  if (!node) { window.alert('没有找到匹配的知识点。'); return }
  await focusNode(node.id); await renderGraph()
}
async function openSource(source) {
  const preview = { title: source.title || source.document_title || '来源资料', loading: true, evidence: source.evidence || '' }
  sourcePreview.value = preview
  const activePreview = sourcePreview.value
  try {
    const response = await apiFetch(`/api/chunks/${encodeURIComponent(source.chunk_id)}/source`)
    if (!response.ok) throw new Error('来源片段暂时无法读取，请确认课程权限及资料是否仍存在。')
    const content = await response.json()
    if (sourcePreview.value !== activePreview) return
    sourcePreview.value = { ...content, evidence: source.evidence || '' }
  } catch (err) {
    if (sourcePreview.value === activePreview) sourcePreview.value = { title: source.title || source.document_title || '来源资料', error: err.message }
  }
}
function sourceSegments() {
  const content = sourcePreview.value?.content || ''
  const evidence = sourcePreview.value?.evidence || ''
  const index = evidence ? content.indexOf(evidence) : -1
  return index < 0 ? [{ text: content, highlight: false }] : [
    { text: content.slice(0, index), highlight: false },
    { text: evidence, highlight: true },
    { text: content.slice(index + evidence.length), highlight: false },
  ]
}
function learningReason(item) {
  const prerequisites = item.prerequisites || []
  const missing = prerequisites.filter(point => !mastered.value.includes(point.knowledge_id))
  if (missing.length) return `建议先学习：${missing.map(point => point.name).join('、')}。这些知识点是当前内容的前置基础。`
  if (prerequisites.length) return `你已标记掌握前置知识：${prerequisites.map(point => point.name).join('、')}，可以继续学习。`
  return '图谱中暂无已审核的前置要求，建议作为当前学习起点。'
}
async function studyPoint(knowledgeId) {
  const node = graph.value.nodes.find(item => item.properties?.knowledge_id === knowledgeId)
  if (!node) { error.value = '当前图谱未找到该知识点，请切换到全部章节后查看。'; return }
  await focusNode(node.id)
  await renderGraph()
  await nextTick()
  document.querySelector('.student-detail-card')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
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
  if (!courseId.value) throw new Error('请先选择课程。')
  const response = await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/report`)
  if (!response.ok) throw new Error('课程报告生成失败。')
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
  if (!response.ok) throw new Error('课程 CSV 报告生成失败。')
  const rows = reportRows(await response.json())
  const csv = rows.map(row => row.map(value => `"${String(value ?? '').replaceAll('"', '""')}"`).join(',')).join('\n')
  downloadBlob('\ufeff' + csv, 'text/csv;charset=utf-8', `course-report-${courseId.value}.csv`)
  uploadStatus.value = '课程 CSV 报告已导出。'
}
async function exportCourseReportExcel() {
  const response = await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/report.xlsx`)
  if (!response.ok) throw new Error('课程 Excel 报告生成失败。')
  downloadBlob(await response.blob(), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', `course-report-${courseId.value}.xlsx`)
  uploadStatus.value = '课程 Excel 报告已导出。'
}
async function printCourseReport() {
  const popup = window.open('', '_blank', 'width=900,height=700')
  if (!popup) throw new Error('浏览器阻止了打印窗口，请允许弹出窗口后重试。')
  try {
    const response = await apiFetch(`/api/courses/${encodeURIComponent(courseId.value)}/report`)
    if (!response.ok) throw new Error('课程报告生成失败。')
    const report = await response.json()
    const escapeHtml = value => String(value ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;')
    const rows = reportRows(report).map(row => `<tr><th>${escapeHtml(row[0])}</th><td>${escapeHtml(row[1])}</td></tr>`).join('')
    popup.document.write(`<html><head><title>课程分析报告</title><style>body{font-family:Arial;padding:32px;color:#17324d}table{border-collapse:collapse;width:100%}th,td{border:1px solid #ccd8e5;padding:10px;text-align:left}th{width:30%;background:#f2f6fa}</style></head><body><h1>课程分析报告</h1><table>${rows}</table><script>window.print()<\/script></body></html>`)
    popup.document.close()
  } catch (error) {
    popup.close()
    throw error
  }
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
  document.body.appendChild(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 60000)
}
function exportGraphJson() {
  const name = selectedChapterId.value ? `knowledge-graph-${selectedChapterId.value}` : `knowledge-graph-${courseId.value}`
  downloadBlob(JSON.stringify({ course_id: courseId.value, chapter_id: selectedChapterId.value || null, ...graph.value }, null, 2), 'application/json;charset=utf-8', `${name}.json`)
}
function exportGraphSvg() {
  const container = teacherGraphContainer.value
  const svg = container?.querySelector('svg')
  if (!svg) throw new Error('图谱尚未渲染，请稍后再试。')
  const source = new XMLSerializer().serializeToString(svg)
  downloadBlob(`<?xml version="1.0" encoding="UTF-8"?>
${source}`, 'image/svg+xml;charset=utf-8', `knowledge-graph-${courseId.value}.svg`)
}
function exportGraphPng() {
  const svg = teacherGraphContainer.value?.querySelector('svg')
  if (!svg) throw new Error('图谱尚未渲染，请稍后再试。')
  const source = new XMLSerializer().serializeToString(svg)
  const image = new Image()
  const url = URL.createObjectURL(new Blob([source], { type: 'image/svg+xml;charset=utf-8' }))
  return new Promise((resolve, reject) => {
  image.onload = () => {
    const canvas = document.createElement('canvas')
    canvas.width = 1600
    canvas.height = 1000
    const context = canvas.getContext('2d')
    if (!context) { URL.revokeObjectURL(url); reject(new Error('浏览器无法创建图片画布。')); return }
    context.fillStyle = '#f8fbff'
    context.fillRect(0, 0, canvas.width, canvas.height)
    context.drawImage(image, 0, 0, canvas.width, canvas.height)
    canvas.toBlob((blob) => {
      if (!blob) { reject(new Error('PNG 图片生成失败。')); return }
      downloadBlob(blob, 'image/png', `knowledge-graph-${courseId.value}.png`)
      resolve()
    }, 'image/png')
    URL.revokeObjectURL(url)
  }
  image.onerror = () => { URL.revokeObjectURL(url); reject(new Error('图谱图片加载失败。')) }
  image.src = url
  })
}
async function runExport(format) {
  exportOpen.value = false
  exportStatus.value = ''
  const actions = {
    png: exportGraphPng,
    svg: exportGraphSvg,
    graphJson: exportGraphJson,
    reportJson: exportCourseReport,
    csv: exportCourseReportCsv,
    xlsx: exportCourseReportExcel,
    pdf: printCourseReport,
  }
  try {
    await actions[format]()
    exportStatus.value = format === 'pdf' ? '打印窗口已打开，可选择保存为 PDF。' : '文件已开始下载。'
  } catch (error) {
    exportStatus.value = error.message || '导出失败，请重试。'
  }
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
      uploadStatus.value = (data.ocr_used ? '上传成功，已尝试 PDF 文字识别，可开始知识抽取。' : '上传成功，可开始知识抽取。') + (data.warning ? ` ${data.warning}` : '')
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
      const mode = result.mode === 'llm' ? 'LLM 抽取' : result.mode === 'keyword-demo' ? '关键词演示抽取' : '抽取'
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
  knowledgeDetail.value = null
  detailLoading.value = true
  const detailResponse = await apiFetch(`/api/knowledge-points/${encodeURIComponent(selected.value?.properties?.knowledge_id || '')}/detail`)
  if (selectedGraphId.value !== nodeId || selectedRelation.value) return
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
  selected.value = null
  knowledgeDetail.value = null
}
async function toggleFullscreen() { graphFullscreen.value = !graphFullscreen.value; await renderGraph() }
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
    uploadStatus.value = published ? '课程知识图谱已发布；学生仅能查看已审核通过的知识点，候选项仍需审核。' : '课程已撤回发布，学生暂时不可见。'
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
async function switchCourse() { selectedCourse.value = courseId.value; studentTab.value = 'path'; selected.value = null; answer.value = null; graphPositionOverrides.clear(); selectedChapterId.value = ''; diagnosticForm.value = { knowledge_id: '', prompt: '', optionsText: '', correct_index: 0, explanation: '', purpose: 'practice', difficulty: 'medium' }; await loadDiagnostics(); await loadChapters(); await Promise.all([loadKnowledgePoints(), loadRelations(), loadPath(), loadChapterProgress(), loadChunks(), loadDocuments(), loadGraph(), loadTeacherStats()]) }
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
watch(studentTab, async (tab) => {
  if (tab === 'graph') {
    await nextTick()
    await renderGraph()
  }
})

const labelOf = (node) => {
  const value = node.properties.name || node.properties.title || node.properties.content || node.labels[0]
  return value.length > 18 ? `${value.slice(0, 18)}…` : value
}
</script>

<template>
  <ProjectOverview v-if="projectEntry" />
  <main v-else-if="!loggedIn" :class="['login-page', {'admin-login-page': adminEntry}]">
    <section :class="['login-card', {'admin-login-card': adminEntry}]">
      <div class="brand-mark">学有谱 <span v-if="adminEntry">管理中心</span></div>
      <template v-if="adminEntry">
        <div class="admin-login-symbol" aria-hidden="true">⌘</div>
        <h1>管理员登录</h1><p class="subtitle">平台账号、课程与权限管理</p>
      </template>
      <template v-else>
        <h1>学有谱</h1><p class="subtitle">让知识连成图，让学习有方向</p>
        <div class="role-tabs"><button type="button" v-for="item in [{id:'student',label:'学生'},{id:'teacher',label:'教师'}]" :key="item.id" :class="{active: loginRole === item.id}" :disabled="loginLoading || registrationBusy" @click="chooseLoginRole(item.id)">{{ item.label }}{{ registering ? '注册' : '登录' }}</button></div>
      </template>
      <p v-if="registrationNotice" class="auth-success" role="status">{{ registrationNotice }}</p>
      <form v-if="!registering || adminEntry" class="auth-form" @submit.prevent="login">
        <label>{{ adminEntry ? '管理员账号' : '账号' }}<input v-model="username" placeholder="账号" autocomplete="username" required :disabled="loginLoading" /></label>
        <label>密码<input v-model="password" type="password" placeholder="密码" autocomplete="current-password" required :disabled="loginLoading" /></label>
        <p v-if="!adminEntry" class="login-hint">支持学号、教师编号或已登记手机号登录</p>
        <p v-if="loginError" class="error" role="alert">{{ loginError }}</p>
        <button type="submit" class="login-button" :disabled="loginLoading">{{ loginLoading ? '登录中…' : '登录' }}</button>
      </form>
      <form v-else class="auth-form" @submit.prevent="registerAccount">
        <label>{{ loginRole === 'student' ? '学号' : '教师编号（选填）' }}<input v-model="registrationForm.identity_number" :required="loginRole === 'student'" maxlength="40" pattern="[A-Za-z0-9_-]+" :placeholder="loginRole === 'student' ? '请输入学号' : '不填写时使用手机号作为账号'" autocomplete="username" :disabled="registrationBusy" /></label>
        <label>手机号<input v-model="registrationForm.phone" type="tel" inputmode="tel" autocomplete="tel" required maxlength="11" pattern="1[3-9][0-9]{9}" placeholder="请输入11位手机号" :disabled="registrationBusy" /></label>
        <label>设置密码<input v-model="registrationForm.password" type="password" autocomplete="new-password" required minlength="8" maxlength="128" placeholder="至少8位" :disabled="registrationBusy" /></label>
        <label>确认密码<input v-model="registrationForm.confirmPassword" type="password" autocomplete="new-password" required minlength="8" maxlength="128" placeholder="请再次输入密码" :disabled="registrationBusy" /></label>
        <p class="login-hint">手机号用于账号关联，暂不进行短信验证。</p>
        <p v-if="registrationError" class="error" role="alert">{{ registrationError }}</p>
        <button type="submit" class="login-button" :disabled="registrationBusy">{{ registrationBusy ? '注册中…' : '注册账号' }}</button>
      </form>
      <div v-if="!adminEntry" class="auth-switch"><span>{{ registering ? '已有账号？' : '还没有账号？' }}</span><button type="button" @click="toggleRegistration" :disabled="loginLoading || registrationBusy">{{ registering ? '返回登录' : '立即注册' }}</button></div>
      <a v-else href="/" class="auth-back-link">← 返回教师 / 学生登录</a>
    </section>
    <a v-if="!adminEntry" class="project-entry-link" href="/about">了解学有谱 ↗</a>
    <a v-if="!adminEntry" class="admin-entry-link" href="/admin/login">管理员入口 ↗</a>
  </main>
  <main v-else class="page" :class="{'teacher-page': role === 'teacher', 'student-page': role === 'student'}">
    <h1>{{ selectedCourse ? `${courses.find(course => course.course_id === selectedCourse)?.name || selectedCourse} · 学有谱` : '学有谱 · 智能学习平台' }}</h1>
    <div class="topbar"><p class="subtitle">{{ role === 'teacher' ? '教师课程管理工作台' : role === 'admin' ? '平台用户与权限管理工作台' : '学生学习与智能导航工作台' }}</p><div><span class="user-chip">{{ username }} · {{ role === 'teacher' ? '教师' : role === 'admin' ? '管理员' : '学生' }}</span><button v-if="role !== 'admin'" @click="changePassword">修改密码</button><button @click="logout">退出登录</button></div></div>
    <nav class="toolbar role-toolbar"><span>当前身份：{{ role === 'teacher' ? '教师端' : role === 'student' ? '学生端' : '管理员端' }}</span></nav>
    <div v-if="changePasswordOpen" class="editor-modal-backdrop" @click.self="closeChangePassword" @keydown.esc="closeChangePassword">
      <section class="editor-modal" role="dialog" aria-modal="true" aria-labelledby="change-password-title">
        <div class="panel-title"><h2 id="change-password-title">修改密码</h2><button type="button" class="modal-close" aria-label="关闭" @click="closeChangePassword">×</button></div>
        <p>账号：{{ username }}</p>
        <form novalidate @submit.prevent="submitChangePassword">
          <template v-if="!changePasswordSucceeded">
            <label>当前密码<input ref="currentPasswordInput" v-model="changePasswordForm.currentPassword" type="password" autocomplete="current-password" :disabled="changePasswordSubmitting" /></label>
            <label>新密码<input v-model="changePasswordForm.newPassword" type="password" autocomplete="new-password" minlength="8" :disabled="changePasswordSubmitting" /></label>
            <label>确认新密码<input v-model="changePasswordForm.confirmPassword" type="password" autocomplete="new-password" minlength="8" :disabled="changePasswordSubmitting" /></label>
          </template>
          <p v-if="changePasswordStatus" :class="changePasswordSucceeded ? 'status' : 'error'" role="status">{{ changePasswordStatus }}</p>
          <div class="editor-actions"><button type="button" :disabled="changePasswordSubmitting" @click="closeChangePassword">{{ changePasswordSucceeded ? '完成' : '取消' }}</button><button v-if="!changePasswordSucceeded" type="submit" :disabled="changePasswordSubmitting">{{ changePasswordSubmitting ? '修改中…' : '确认修改' }}</button></div>
        </form>
      </section>
    </div>
    <div v-if="resetTarget" class="editor-modal-backdrop" @click.self="closeResetPassword" @keydown.esc="closeResetPassword">
      <section class="editor-modal" role="dialog" aria-modal="true" aria-labelledby="reset-password-title">
        <div class="panel-title"><h2 id="reset-password-title">修改密码</h2><button type="button" class="modal-close" aria-label="关闭" @click="closeResetPassword">×</button></div>
        <p>账号：{{ resetTarget.username }} · {{ resetTarget.display_name }}</p>
        <form novalidate @submit.prevent="submitResetPassword">
          <template v-if="!resetSucceeded">
            <label>新密码<input ref="resetPasswordInput" v-model="resetForm.newPassword" type="password" autocomplete="new-password" minlength="8" required :disabled="resetSubmitting" /></label>
            <label>确认新密码<input v-model="resetForm.confirmPassword" type="password" autocomplete="new-password" minlength="8" required :disabled="resetSubmitting" /></label>
          </template>
          <p v-if="resetStatus" :class="resetSucceeded ? 'status' : 'error'" role="status">{{ resetStatus }}</p>
          <div class="editor-actions"><button type="button" :disabled="resetSubmitting" @click="closeResetPassword">{{ resetSucceeded ? '完成' : '取消' }}</button><button v-if="!resetSucceeded" type="submit" :disabled="resetSubmitting">{{ resetSubmitting ? '修改中…' : '确认修改' }}</button></div>
        </form>
      </section>
    </div>
    <section v-if="role === 'admin'" class="admin-dashboard"><h2>管理员控制台</h2><div class="user-create"><input v-model="newUser.username" placeholder="账号" /><input v-model="newUser.password" placeholder="初始密码" type="password" /><input v-model="newUser.display_name" placeholder="姓名" /><select v-model="newUser.role"><option value="student">学生</option><option value="teacher">教师</option><option value="admin">管理员</option></select><button @click="createUser">新增用户</button></div><div class="user-table"><div class="user-row user-head"><span>账号</span><span>姓名</span><span>身份</span><span>状态</span><span>操作</span></div><div v-for="user in users" :key="user.id" class="user-row"><span>{{ user.username }}</span><span>{{ user.display_name }}</span><span>{{ user.role }}</span><span>{{ user.status }}</span><span><span v-if="user.username === 'admin' || user.username === username" class="protected-user-label">{{ user.username === 'admin' ? '内置管理员' : '当前账号' }}</span><button v-else @click="toggleUser(user)">{{ user.status === 'active' ? '禁用' : '启用' }}</button><button @click="resetUserPassword(user)">修改密码</button><button v-if="user.username !== 'admin' && user.username !== username" class="danger" @click="removeUser(user)">删除</button></span></div></div></section>
    <section v-if="role === 'admin'" class="admin-dashboard course-members-dashboard"><h2>课程成员分配</h2><div class="user-create"><select v-model="memberCourseId" @change="loadCourseMembers"><option value="">选择课程</option><option v-for="course in adminCourses" :key="course.course_id" :value="course.course_id">{{ course.name || course.course_id }}</option></select><select v-model="memberUserId"><option value="">选择用户</option><option v-for="user in users.filter(item => item.role !== 'admin' && item.status === 'active')" :key="user.id" :value="user.id">{{ user.display_name }} · {{ user.role === 'teacher' ? '教师' : '学生' }}</option></select><button @click="assignCourseMember">添加成员</button></div><p class="status">{{ memberStatus }}</p><div class="user-table"><div class="user-row user-head"><span>姓名</span><span>账号</span><span>身份</span><span>进度</span><span>操作</span></div><div v-for="member in courseMembers" :key="member.user_id" class="user-row"><span>{{ member.display_name }}</span><span>{{ member.username }}</span><span>{{ member.role === 'teacher' ? '教师' : '学生' }}</span><span>{{ member.progress }}%</span><span><button class="danger" @click="removeCourseMember(member)">移除</button></span></div><p v-if="memberCourseId && !courseMembers.length" class="hint">当前课程暂无成员。</p></div></section>
    <section v-if="role === 'admin'" class="admin-dashboard audit-dashboard"><div class="panel-title"><h2>操作审计日志</h2><button @click="loadAuditLogs">刷新</button></div><div class="audit-list"><div v-for="log in auditLogs" :key="log.id" class="audit-row"><span>{{ log.created_at }}</span><strong>{{ log.display_name || log.username || '系统' }}</strong><span>{{ log.action }}</span><small>{{ log.resource_id || '' }}</small></div><p v-if="!auditLogs.length" class="hint">暂无操作记录。</p></div></section>

    <aside v-if="role === 'student'" class="course-sidebar student-sidebar"><h2>我的课程</h2><button v-for="course in courses" :key="course.course_id" :class="{selected: selectedCourse === course.course_id}" @click="courseId=course.course_id; switchCourse()">{{ course.name || course.course_id }}</button></aside>
    <nav v-if="role === 'student' && selectedCourse" class="student-tab-bar" aria-label="学生端视图切换">
      <button type="button" :class="{active: studentTab === 'path'}" @click="studentTab = 'path'">学习路径</button>
      <button type="button" :class="{active: studentTab === 'graph'}" @click="studentTab = 'graph'">知识图谱</button>
      <button type="button" :class="{active: studentTab === 'quiz'}" @click="studentTab = 'quiz'">诊断测验</button>
      <button type="button" :class="{active: studentTab === 'qa'}" @click="studentTab = 'qa'">知识问答</button>
    </nav>
    <section v-if="role === 'student' && selectedCourse" class="student-summary"><div><span>已学习知识点</span><strong>{{ mastered.length }}</strong></div><div><span>待学习知识点</span><strong>{{ path.length }}</strong></div><div class="progress-track"><i :style="{width: `${path.length + mastered.length ? mastered.length / (path.length + mastered.length) * 100 : 0}%`}"></i></div></section><section v-if="role === 'student' && selectedCourse && studentTab === 'path' && chapterProgress.length" class="panel chapter-progress-panel"><div class="panel-title"><h2>章节学习进度</h2><span>按已掌握知识点统计</span></div><div class="chapter-progress-grid"><article v-for="chapter in chapterProgress" :key="chapter.chapter_id"><div class="panel-title"><strong>{{ chapter.name }}</strong><span>{{ chapter.progress }}%</span></div><div class="progress-track"><i :style="{width: `${chapter.progress}%`}"></i></div><small>{{ chapter.mastered }}/{{ chapter.total }} 个知识点</small></article></div></section>
    <section v-if="role === 'teacher'" class="teacher-overview">
    <aside class="course-sidebar"><h2>课程管理</h2><div class="sidebar-create"><input v-model="newCourse.course_id" placeholder="课程ID" /><input v-model="newCourse.name" placeholder="课程名称" /><input v-model="newCourse.description" placeholder="课程简介" /><button @click="addCourse">＋ 创建课程</button></div><h2 class="my-course-title">我的课程</h2><div v-for="course in courses" :key="course.course_id" class="course-item"><button class="course-select" :class="{selected: selectedCourse === course.course_id}" :title="course.name || course.course_id" @click="courseId=course.course_id; switchCourse()"><span>{{ course.name || course.course_id }}</span><small :class="course.published === false ? 'course-draft' : 'course-published'">{{ course.published === false ? '草稿' : '已发布' }}</small></button><button class="course-action" @click="editCourse(course)" title="编辑课程">✎</button><button class="course-action danger" @click="removeCourse(course)" title="删除课程">×</button></div><section v-if="selectedCourse" class="batch-review-panel"><div class="panel-title"><h3>批量审核候选知识点</h3><span>{{ selectedReviewIds.length }} 项已选择</span></div><div class="batch-review-list"><label v-for="point in knowledgePoints.filter(item => item.status === 'candidate')" :key="point.knowledge_id"><input type="checkbox" :value="point.knowledge_id" v-model="selectedReviewIds" />{{ point.name }}</label><p v-if="!knowledgePoints.some(item => item.status === 'candidate')" class="hint">当前没有待审核知识点。</p></div><div class="batch-review-actions"><button class="approve" @click="batchReview('approved')">批量通过</button><button class="reject" @click="batchReview('rejected')">批量驳回</button></div><p class="status">{{ reviewStatus }}</p></section></aside>
      <div v-if="selectedCourse" class="teacher-overview-main"><section class="chapter-header"><span>当前课程</span><h2>{{ courses.find(course => course.course_id === selectedCourse)?.name || selectedCourse }} <small :class="courses.find(course => course.course_id === selectedCourse)?.published === false ? 'course-draft' : 'course-published'">{{ courses.find(course => course.course_id === selectedCourse)?.published === false ? '草稿' : '已发布' }}</small></h2><div class="chapter-line"><select v-model="selectedChapterId" @change="switchChapter"><option value="">选择章节</option><option v-for="chapter in chapters" :key="chapter.chapter_id" :value="chapter.chapter_id">{{ chapter.name }}</option></select><input v-model="newChapterName" placeholder="新章节名称" @keyup.enter="addChapter" /><button @click="addChapter">新增章节</button><button v-if="selectedChapterId" @click="editChapter(chapters.find(chapter => chapter.chapter_id === selectedChapterId))">编辑章节</button><button v-if="selectedChapterId" class="danger" @click="removeChapter(chapters.find(chapter => chapter.chapter_id === selectedChapterId))">删除章节</button><p>章节知识图谱与知识关系管理</p></div></section>
       <section class="panel"><h2>{{ chapterSection }} · 资料与图谱制作</h2><div class="upload-row"><input type="file" accept=".pdf,.docx,.txt,.md,.markdown" @change="file = $event.target.files[0]" /><button @click="upload">上传资料</button><button @click="extract" :disabled="extractionBusy">{{ extractionBusy ? '抽取中…' : '开始知识抽取' }}</button><button v-if="extractionBusy" class="danger" @click="cancelExtraction">取消抽取</button><button v-if="selectedChapterId" class="danger" @click="clearCurrentChapterExtraction">清除本章抽取</button></div><p class="status">{{ uploadStatus }}</p><div class="document-list"><div class="panel-title"><h3>已上传资料</h3><span>{{ documents.length }} 份</span></div><div v-for="document in documents" :key="document.document_id" class="document-row"><span><strong>{{ document.title }}</strong><small>{{ document.file_type?.toUpperCase() }} · {{ document.chunks }} 个片段 · {{ document.page_count || 1 }} 页</small></span><button class="danger" @click="removeDocument(document)">删除</button></div><p v-if="!documents.length" class="hint">暂无已上传资料。</p></div></section>
       <section class="teacher-stat-grid"><article><span>资料</span><strong>{{ teacherStats.documents }}</strong></article><article><span>知识点</span><strong>{{ teacherStats.knowledge_points }}</strong></article><article><span>待审核</span><strong>{{ teacherStats.candidate_points }}</strong></article><article><span>已通过</span><strong>{{ teacherStats.approved_points }}</strong></article><article><span>知识关系</span><strong>{{ teacherStats.relations }}</strong></article><article><span>学生</span><strong>{{ teacherStats.student_count }}</strong></article><article><span>平均进度</span><strong>{{ teacherStats.average_progress }}%</strong></article></section><section class="teacher-progress-panel"><button class="progress-toggle" @click="teacherProgressOpen=!teacherProgressOpen">{{ teacherProgressOpen ? '收起学生进度' : '查看学生进度明细' }}</button><button class="progress-toggle" @click="behaviorOpen=!behaviorOpen; loadBehaviorStats()">{{ behaviorOpen ? '收起学习行为' : '查看学习行为' }}</button><div v-if="teacherProgressOpen" class="progress-detail-list"><article v-for="student in teacherProgress" :key="student.user_id"><div><strong>{{ student.display_name }}</strong><small>{{ student.username }} · {{ student.progress }}%</small></div><p>{{ student.mastered_points?.length ? `已掌握：${student.mastered_points.join('、')}` : '尚未标记掌握知识点' }}</p></article><p v-if="!teacherProgress.length" class="hint">当前课程暂无学生。</p></div><div v-if="behaviorOpen" class="progress-detail-list behavior-list"><article v-for="student in behaviorStats" :key="student.user_id"><div><strong>{{ student.display_name }}</strong><small>{{ student.username }} · 最近活动：{{ student.last_active_at || '暂无' }}</small></div><p>查看知识点 {{ student.viewed_points || 0 }} 个 · 提问 {{ student.question_count || 0 }} 次 · 掌握操作 {{ student.mastery_actions || 0 }} 次 · 活动 {{ student.event_count || 0 }} 次</p></article><p v-if="!behaviorStats.length" class="hint">暂无学习行为记录。</p><div v-if="behaviorTrend.length" class="behavior-trend"><strong>近 14 天学习趋势</strong><div class="trend-bars"><span v-for="item in behaviorTrend" :key="item.day" :style="{height: `${Math.max(8, Math.min(100, Number(item.event_count || 0) * 12))}%`}" :title="`${item.day}：${item.event_count} 次活动`"><i></i><small>{{ String(item.day).slice(5) }}</small></span></div></div></div></section></div>
      <p v-else class="empty-workspace">请选择左侧课程，右侧将显示课程内容。</p>
    </section>
    <template v-if="role === 'teacher' && selectedCourse">
       <section :class="['teacher-workspace', {fullscreen: graphFullscreen}]"><div class="workspace-graph"><div class="workspace-title"><h2>{{ chapterSection }} · 知识图谱</h2><div class="graph-export-actions"><input v-model="graphSearch" class="graph-search" placeholder="搜索知识点" @keyup.enter="searchGraphNode" /><button @click="searchGraphNode">定位</button><button @click="resetGraphView">复位</button><button @click="autoLayoutGraph">自动布局</button><select v-model="graphTypeFilter" @change="renderGraph"><option>全部类型</option><option v-for="type in [...new Set(knowledgePoints.map(item => item.type).filter(Boolean))]" :key="type">{{ type }}</option></select><button class="compact-publish" @click="publishCourse(true)">{{ courses.find(course => course.course_id === selectedCourse)?.published === true ? '重新发布' : '发布图谱' }}</button><button v-if="courses.find(course => course.course_id === selectedCourse)?.published === true" class="compact-withdraw" @click="publishCourse(false)">撤回</button><button class="compact-version" @click="versionsOpen=!versionsOpen; loadCourseVersions()">版本</button><div class="export-menu"><button type="button" class="export-trigger" :aria-expanded="exportOpen" aria-controls="graph-export-menu" @click="exportOpen=!exportOpen">导出 <span aria-hidden="true">▾</span></button><div v-if="exportOpen" id="graph-export-menu" class="export-options" @keydown.esc="exportOpen=false"><strong>图谱</strong><button @click="runExport('png')">PNG 图片</button><button @click="runExport('svg')">SVG 矢量图</button><button @click="runExport('graphJson')">JSON 数据</button><strong>课程报告</strong><button @click="runExport('reportJson')">JSON 报告</button><button @click="runExport('csv')">CSV 表格</button><button @click="runExport('xlsx')">Excel 工作簿</button><button @click="runExport('pdf')">打印 / 保存 PDF</button></div></div><button @click="toggleFullscreen">{{ graphFullscreen ? '退出全屏' : '全屏显示' }}</button></div></div><p v-if="exportStatus" class="export-status" role="status">{{ exportStatus }}</p><div ref="teacherGraphContainer" class="graph-container"></div><div v-if="versionsOpen" class="version-panel"><div class="panel-title"><strong>历史发布版本</strong><button class="modal-close" @click="versionsOpen=false">×</button></div><p v-if="!courseVersions.length" class="hint">暂无历史发布版本。</p><div v-for="version in courseVersions" :key="version.version_id" class="version-row"><span>{{ new Date(version.created_at).toLocaleString() }}</span><button @click="restoreCourseVersion(version)">恢复</button></div></div></div><aside class="workspace-inspector"><div class="inspector-scroll"><div class="inspector-heading"><h2>节点</h2><button class="mini-add" @click="openPointEditor()">＋ 添加</button></div><div class="inspector-list"><button v-for="node in graph.nodes.filter(item => item.labels.includes('KnowledgePoint'))" :key="node.id" :class="{picked:selectedGraphIds.includes(node.id)}" @click="selectedRelation=null;focusNode(node.id);openPointEditor(knowledgePoints.find(point => point.knowledge_id === node.properties.knowledge_id) || node.properties)">{{ node.properties.name }}</button><p v-if="!knowledgePoints.length" class="hint">暂无知识点。</p></div><div class="inspector-heading"><h2>关系</h2><button class="mini-add" @click="openRelationEditor()">＋ 添加</button></div><div class="inspector-list relation-inspector"><button v-for="relation in relations" :key="relation.relation_id" :class="{picked:selectedRelation?.relation_id===relation.relation_id}" @click="focusRelation(relation);openRelationEditor(relation)">{{ relation.source_name }} → {{ relation.target_name }}</button><p v-if="!relations.length" class="hint">暂无关系。</p></div></div></aside></section>
       <div v-if="editorOpen" class="editor-modal-backdrop" @click.self="closeEditor"><section class="editor-modal"><div class="panel-title"><h2>{{ editorType === 'point' ? (editorMode === 'add' ? '添加知识点' : '编辑知识点') : (editorMode === 'add' ? '添加关系' : '编辑关系') }}</h2><button class="modal-close" @click="closeEditor">×</button></div><template v-if="editorType === 'point'"><label>名称<input v-model="editorPoint.name" placeholder="知识点名称" /></label><label>类型<select v-model="editorPoint.type"><option>概念</option><option>技术</option><option>方法</option><option>领域</option><option>原则</option><option>风险</option></select></label><label v-if="editorMode === 'edit'">审核状态<select v-model="editorPoint.status"><option value="candidate">待审核</option><option value="approved">已通过</option><option value="rejected">已驳回</option></select></label><div v-if="editorMode === 'edit'" class="detail-review"><h3>知识点详细内容</h3><p v-if="editorDetailLoading" class="hint">正在加载详细内容…</p><p v-else-if="!editorDetail" class="hint">暂无详细内容，可能需要重新执行知识抽取。</p><template v-else><p v-if="editorDetail.summary" class="detail-summary">{{ editorDetail.summary }}</p><p v-if="editorDetail.explanation">{{ editorDetail.explanation }}</p><div v-if="editorDetail.key_points?.length"><h4>关键要点</h4><ul><li v-for="item in editorDetail.key_points" :key="item">{{ item }}</li></ul></div><div v-if="editorDetail.examples?.length"><h4>资料中的例子</h4><ul><li v-for="item in editorDetail.examples" :key="item">{{ item }}</li></ul></div><div v-if="editorDetail.source_chunks?.length" class="detail-sources"><h4>来源片段</h4><p v-for="source in editorDetail.source_chunks" :key="source.chunk_id">{{ source.title }} · 第{{ source.page_start || 1 }}{{ source.page_end && source.page_end !== source.page_start ? `-${source.page_end}` : '' }}页<small v-if="source.evidence"> · 原文：{{ source.evidence }}</small><button v-if="source.chunk_id" class="source-link" @click="openSource(source)">核查原文</button></p></div></template></div></template><template v-else><label>起点<select v-model="editorRelation.source_id" :disabled="editorMode === 'edit'"><option value="">选择起点</option><option v-for="point in knowledgePoints" :key="point.knowledge_id" :value="point.knowledge_id">{{ point.name }}</option></select></label><label>关系类型<select v-model="editorRelation.relation_type"><option value="INCLUDES">包含关系</option><option value="PREREQUISITE_OF">前置关系</option><option value="RELATED_TO">相关关系</option><option value="GOVERNED_BY">治理关系</option></select></label><label>终点<select v-model="editorRelation.target_id" :disabled="editorMode === 'edit'"><option value="">选择终点</option><option v-for="point in knowledgePoints" :key="point.knowledge_id" :value="point.knowledge_id">{{ point.name }}</option></select></label><div v-if="editorRelation.evidence" class="detail-sources"><h4>关系原文依据</h4><p>{{ editorRelation.evidence }}</p><small>{{ editorRelation.document_title }} · 第{{ editorRelation.page_start }}页</small></div><p v-else class="hint">此关系暂无已保存的原文引文，请对照资料核查类型与方向。</p></template><p class="status">{{ reviewStatus }}</p><div class="editor-actions"><button @click="saveEditor">保存</button><button v-if="editorType === 'point' && editorMode === 'edit' && editorPoint.status !== 'approved'" class="approve" @click="editorPoint.status='approved';saveEditor()">通过</button><button v-if="editorType === 'point' && editorMode === 'edit' && editorPoint.status === 'candidate'" class="reject" @click="editorPoint.status='rejected';saveEditor()">驳回</button><button v-if="editorMode === 'edit'" class="danger" @click="editorType === 'point' ? removePoint(editorPoint) : removeRelation(editorRelation);closeEditor()">删除</button></div></section></div>
    </template>
    <section v-if="selectedCourse && (role === 'teacher' || (role === 'student' && studentTab === 'quiz'))" class="panel diagnostic-panel">
      <h2>知识点诊断测验</h2>
      <QuestionImport v-if="role === 'teacher'" :key="selectedCourse" :course-id="selectedCourse" :points="knowledgePoints" :request="apiFetch" @imported="loadDiagnostics()" />
      <p v-if="diagnosticStatus" class="error" role="alert">{{ diagnosticStatus }}</p>
      <form v-if="role === 'teacher'" @submit.prevent="createDiagnostic" class="diagnostic-form">
        <label>关联知识点<select v-model="diagnosticForm.knowledge_id" required><option value="">选择已审核知识点</option><option v-for="point in knowledgePoints.filter(p => p.status === 'approved')" :key="point.knowledge_id" :value="point.knowledge_id">{{ point.name }}</option></select></label>
        <label>题目用途<select v-model="diagnosticForm.purpose"><option value="practice">日常练习</option><option value="pre">独立前测</option><option value="post">独立后测</option></select></label>
        <label>难度<select v-model="diagnosticForm.difficulty"><option value="easy">基础</option><option value="medium">中等</option><option value="hard">进阶</option></select></label>
        <label>题干<textarea v-model="diagnosticForm.prompt" required maxlength="2000"></textarea></label>
        <label>选项（每行一个，2—6 项）<textarea v-model="diagnosticForm.optionsText" rows="4" required></textarea></label>
        <label>正确答案<select v-model="diagnosticForm.correct_index"><option v-for="n in 6" :key="n" :value="n-1">第 {{ n }} 项</option></select></label>
        <label>答案解析<textarea v-model="diagnosticForm.explanation" required maxlength="3000"></textarea></label>
        <button type="submit" :disabled="diagnosticBusy">确认题目并发布</button>
      </form>
      <p v-if="!diagnosticQuestions.length" class="hint">本课程暂无已发布题目。</p>
      <article v-for="item in diagnosticQuestions" :key="item.question_id" class="diagnostic-question"><small v-if="role === 'teacher'">{{ {practice: '练习', pre: '前测', post: '后测'}[item.purpose] }} · {{ {easy: '基础', medium: '中等', hard: '进阶'}[item.difficulty] }}</small>
        <h3>{{ item.knowledge_name }} · {{ item.prompt }}</h3>
        <template v-if="role === 'student'"><label v-for="(option, index) in item.options" :key="index" class="diagnostic-option"><input type="radio" :name="item.question_id" :value="index" v-model="diagnosticAnswers[item.question_id]" :disabled="!!diagnosticFeedback[item.question_id]" />{{ option }}</label><button @click="submitDiagnostic(item)" :disabled="diagnosticBusy || diagnosticAnswers[item.question_id] === undefined || !!diagnosticFeedback[item.question_id]">提交答案</button><div v-if="diagnosticFeedback[item.question_id]" role="status"><strong>{{ diagnosticFeedback[item.question_id].correct ? '本题回答正确' : '建议复习此知识点' }}</strong><p>正确答案：{{ item.options[diagnosticFeedback[item.question_id].correct_index] }}</p><p>{{ diagnosticFeedback[item.question_id].explanation }}</p><button class="source-link" @click="studyPoint(item.knowledge_id)">查看知识点与资料（请切换到对应章节或全部章节）</button></div></template>
        <template v-else><ol><li v-for="(option, index) in item.options" :key="index">{{ option }}{{ index === item.correct_index ? '（正确答案）' : '' }}</li></ol><p>{{ item.explanation }}</p><button @click="deleteDiagnostic(item)">删除题目</button></template>
      </article>
      <details v-if="diagnosticResults.length"><summary>最近练习答题记录（最多 200 条）</summary><p v-for="(item, index) in diagnosticResults" :key="index">{{ item.knowledge_name }} · {{ item.correct ? '回答正确' : '建议复习' }} · {{ new Date(item.created_at).toLocaleString() }}<span v-if="role === 'teacher'"> · 学生编号 {{ item.user_id }}</span></p></details>
    </section>
    <section v-if="role === 'student' && selectedCourse && studentTab === 'qa'" class="panel qa-panel student-content"><h2>课程知识对话</h2><p class="hint">可以询问当前课程或章节中的任何问题。</p><div class="ask-row"><input v-model="question" @keyup.enter="ask" placeholder="例如：什么是机器学习？" /><button @click="ask" :disabled="asking">{{ asking ? '检索中…' : '提问' }}</button></div><div v-if="answer" class="answer"><h3>回答 <small v-if="answer.warning" class="demo-warning">{{ answer.warning }}</small></h3><p>{{ answer.answer }}</p><div v-if="answer.sources.length" class="sources"><span>参考来源：</span><button class="source-link" v-for="source in answer.sources" :key="source.chunk_id" @click="openSource(source)">{{ source.title }}{{ source.page_start ? ` · 第${source.page_start}${source.page_end && source.page_end !== source.page_start ? `-${source.page_end}` : ''}页` : '' }} · 查看原文</button></div></div></section>
    <section v-if="selectedCourse && assessment && role === 'student' && studentTab === 'quiz'" class="panel diagnostic-panel">
      <h2>独立前后测</h2>
      <p class="hint">前测、后测各可提交一次。</p>
      <button v-if="assessment.stage === 'not_started'" @click="runAssessment(true)" :disabled="assessmentBusy">开始前测并固定本次题卷</button>
      <p v-if="assessment.pre">前测 {{ assessment.pre.score }} 分（{{ assessment.pre.correct }}/{{ assessment.pre.total }}）</p>
      <p v-if="assessment.post">后测 {{ assessment.post.score }} 分 · 变化 {{ assessment.gain }} 个百分点</p>
      <form v-if="assessment.stage === 'pre' || assessment.stage === 'post'" @submit.prevent="runAssessment()">
        <h3>{{ assessment.stage === 'pre' ? '前测' : '后测（建议补学后再提交）' }}</h3>
        <article v-for="item in assessment.questions" :key="item.question_id" class="diagnostic-question">
          <strong>{{ item.knowledge_name }} · {{ item.prompt }}</strong>
          <label v-for="(option, index) in item.options" :key="index" class="diagnostic-option"><input type="radio" :name="'assessment-' + item.question_id" :value="index" v-model="assessmentAnswers[item.question_id]" required :disabled="assessmentBusy" />{{ option }}</label>
        </article>
        <button :disabled="assessmentBusy" type="submit">确认提交{{ assessment.stage === 'pre' ? '前测' : '后测' }}（仅一次）</button>
      </form>
    </section>
    <section v-if="selectedCourse && role === 'student' && insights && studentTab === 'quiz'" class="panel diagnostic-panel">
      <h2>测验学情与补学建议</h2>
      <p v-if="insights.cycle_detected" class="error">前置关系存在环路，请教师修订后再确认学习顺序。</p>
      <div class="evidence-grid"><article v-for="item in insights.items" :key="item.knowledge_id" class="evidence-card" :class="item.status">
        <strong>{{ item.name }}</strong><p>{{ {insufficient: '证据不足，建议补测', review: '建议复习', supported: '当前题目表现较好'}[item.status] }}</p>
        <small>{{ item.questions }} 道不同题 · {{ item.accuracy === null ? '尚无作答' : `正确率 ${item.accuracy}%` }}</small>
      </article></div>
      <h3>建议补学顺序</h3><p v-if="!insights.recommendations.length" class="hint">暂无满足复习判断条件的知识点，请结合证据不足的项目补测。</p>
      <article v-for="(item, index) in insights.recommendations" :key="item.knowledge_id" class="diagnostic-question"><strong>{{ index + 1 }}. {{ item.name }}</strong><p>{{ item.reason }}</p><button @click="studyPoint(item.knowledge_id)">查看知识点与资料（切换至对应章节或全部章节）</button></article>
    </section>
    <SubmissionReview v-if="selectedCourse && role === 'teacher'" :key="selectedCourse" :course-id="selectedCourse" :request="apiFetch" />
    <section v-if="selectedCourse && role === 'teacher' && assessment" class="panel diagnostic-panel"><h2>前后测完成情况</h2><p>已开始 {{ assessment.started }} 人 · 完成配对 {{ assessment.paired }} 人 · 平均变化 {{ assessment.average_gain === null ? '暂无' : assessment.average_gain + ' 个百分点' }}</p><button @click="loadLearningEvidence()">刷新统计</button><button @click="exportAssessmentResults()">导出匿名前后测记录 CSV</button></section>
    <section v-if="role === 'student' && selectedCourse && studentTab === 'path'" class="panel student-content learning-path-panel"><div class="panel-title"><h2>推荐学习路径</h2><span>{{ path.length ? '按前置关系推荐' : '暂无待学习知识点' }}</span></div><p v-if="!path.length" class="path-complete">当前范围暂无待学习知识点；可切换章节或查看已标记掌握的内容。</p><p class="hint">掌握状态由你自行标记，尚未经过测验验证。推荐依据为教师审核的前置关系。</p><div v-if="path.length" class="learning-path-list"><article v-for="(item, index) in path" :key="item.knowledge_id" :class="['learning-path-item', {blocked: !item.ready}]"><span class="path-order">{{ index + 1 }}</span><div><h3>{{ item.name }}</h3><p>{{ item.type || '知识点' }} · {{ item.ready ? '可以开始学习' : `需先掌握：${item.prerequisites.filter(point => !mastered.includes(point.knowledge_id)).map(point => point.name).join('、')}` }}</p><p class="learning-reason">{{ learningReason(item) }}</p><button class="source-link" @click="studyPoint(item.knowledge_id)">查看知识点与资料</button></div><button @click="toggleMastered(item.knowledge_id, true)" :disabled="!item.ready">标记已掌握</button></article></div><details v-if="mastered.length" class="mastered-list"><summary>查看已掌握知识点（{{ mastered.length }}）</summary><button v-for="point in knowledgePoints.filter(item => mastered.includes(item.knowledge_id))" :key="point.knowledge_id" @click="toggleMastered(point.knowledge_id, false)">{{ point.name }} · 撤销掌握</button></details></section>
    <p v-if="role === 'student' && !selectedCourse" class="empty-workspace">请选择左侧课程，右侧将显示课程内容。</p>
    <p v-else-if="role === 'student' && selectedCourse && studentTab === 'graph' && loading">正在加载图谱……</p>
    <p v-else-if="role === 'student' && selectedCourse && studentTab === 'graph' && error" class="error">{{ error }}</p>
    <section v-else-if="role === 'student' && selectedCourse && studentTab === 'graph'" class="student-learning-grid">
      <div :class="['card', 'student-graph-card', {fullscreen: graphFullscreen}]"><div class="panel-title"><h2>课程知识图谱</h2><div class="graph-actions"><select v-model="selectedChapterId" @change="switchChapter"><option value="">全部章节</option><option v-for="chapter in chapters" :key="chapter.chapter_id" :value="chapter.chapter_id">{{ chapter.name }}</option></select><div class="stats"><span>节点 {{ graph.nodes.length }}</span><span>关系 {{ graph.edges.length }}</span></div><button @click="toggleFullscreen">{{ graphFullscreen ? '退出全屏' : '全屏显示' }}</button></div></div><div ref="graphContainer" class="graph-container"></div><p class="hint">点击图谱节点可查看并高亮对应知识点。</p></div>
      <div class="student-right-column"><div class="panel student-knowledge-card"><h2>知识点</h2><div class="student-list"><button v-for="node in graph.nodes.filter(item => item.labels.includes('KnowledgePoint'))" :key="node.id" :class="{picked:selectedGraphIds.includes(node.id)}" @click="selectedRelation=null;focusNode(node.id)">{{ node.properties.name }}</button></div><h2 class="relation-title">知识关系</h2><div class="student-list relation-list"><button v-for="relation in relations" :key="relation.relation_id" :class="{picked:selectedRelation?.relation_id===relation.relation_id}" @click="focusRelation(relation)">{{ relation.source_name }} → {{ relation.target_name }}</button></div></div><section v-if="selected || selectedRelation" class="panel student-detail-card"><h2>{{ selectedRelation ? '知识关系详情' : '知识点详情' }}</h2><div v-if="selected"><h3>{{ selected.properties.name }}</h3><p>类型：{{ selected.properties.type || '知识点' }}</p><p>状态：{{ selected.properties.status || '待学习' }}</p><p v-if="detailLoading" class="hint">正在加载详细内容…</p><template v-else-if="knowledgeDetail"><p class="detail-summary">{{ knowledgeDetail.summary }}</p><p v-if="knowledgeDetail.explanation">{{ knowledgeDetail.explanation }}</p><h4 v-if="knowledgeDetail.key_points?.length">关键要点</h4><ul v-if="knowledgeDetail.key_points?.length"><li v-for="item in knowledgeDetail.key_points" :key="item">{{ item }}</li></ul><h4 v-if="knowledgeDetail.examples?.length">资料中的例子</h4><ul v-if="knowledgeDetail.examples?.length"><li v-for="item in knowledgeDetail.examples" :key="item">{{ item }}</li></ul><div v-if="knowledgeDetail.source_chunks?.length" class="detail-sources"><h4>来源资料</h4><button v-for="source in knowledgeDetail.source_chunks" :key="source.chunk_id" class="source-link" @click="openSource(source)">{{ source.title }} · 第{{ source.page_start || 1 }}{{ source.page_end && source.page_end !== source.page_start ? `-${source.page_end}` : '' }}页 · 查看原文</button></div><p v-if="!knowledgeDetail.source_chunks?.length" class="hint">此知识点暂无可核查的资料来源，请向教师确认。</p></template></div><div v-if="selectedRelation"><h3>{{ selectedRelation.source_name }} → {{ selectedRelation.target_name }}</h3><p>关系类型：{{ relationLabel(selectedRelation.relation_type) }}</p><blockquote v-if="selectedRelation.evidence">{{ selectedRelation.evidence }}</blockquote><button v-if="selectedRelation.chunk_id" class="source-link" @click="openSource(selectedRelation)">查看关系原文依据</button><p v-else class="hint">此关系暂无可打开的原文来源，请向教师核实。</p></div></section></div>
    </section>
    <div v-if="sourcePreview" class="detail-edit-backdrop" @click.self="sourcePreview=null"><section class="source-preview-panel"><div class="panel-title"><h2>{{ sourcePreview.title }}</h2><button class="modal-close" @click="sourcePreview=null">×</button></div><p class="hint">{{ sourcePreview.chapter_name || '课程资料' }} · 第{{ sourcePreview.page_start || 1 }}{{ sourcePreview.page_end && sourcePreview.page_end !== sourcePreview.page_start ? `-${sourcePreview.page_end}` : '' }}页</p><p v-if="sourcePreview.loading" role="status">正在读取原文…</p><p v-else-if="sourcePreview.error" class="error" role="alert">{{ sourcePreview.error }}</p><template v-else><blockquote v-if="sourcePreview.evidence">引用依据：{{ sourcePreview.evidence }}</blockquote><pre><template v-for="(segment, index) in sourceSegments()" :key="index"><mark v-if="segment.highlight">{{ segment.text }}</mark><template v-else>{{ segment.text }}</template></template></pre></template><button v-if="sourcePreview.document_id" @click="downloadSourceFile(sourcePreview.document_id, sourcePreview.title)">下载原始资料</button></section></div><section v-if="editorOpen && editorType === 'point' && editorMode === 'edit' && editorDetail" class="detail-edit-backdrop"><div class="detail-edit-panel"><div class="panel-title"><h2>编辑知识点详细内容</h2><button class="modal-close" @click="closeEditor">×</button></div><div class="detail-edit-actions"><button @click="summarizeDetail" :disabled="editorDetailLoading">{{ editorDetailLoading ? 'AI整理中…' : 'AI整理' }}</button><span class="hint">AI整理后请由教师确认并保存</span></div><label>简要总结<textarea v-model="editorDetail.summary" rows="3" placeholder="面向学生的一句话总结"></textarea></label><label>详细解释<textarea v-model="editorDetail.explanation" rows="5" placeholder="用通俗语言解释这个知识点"></textarea></label><label>关键要点<textarea v-model="editorDetail.key_points_text" rows="5" placeholder="每行填写一个要点"></textarea></label><label>资料中的例子<textarea v-model="editorDetail.examples_text" rows="4" placeholder="每行填写一个例子"></textarea></label><div class="editor-actions"><button class="danger" @click="removeEditorItem">删除知识点</button><span></span><button @click="closeEditor">取消</button><button class="approve" @click="saveEditor">保存详细内容</button></div></div></section><button v-if="role === 'teacher'" class="pet-button" @click="petOpen=!petOpen" aria-label="打开教师助手">✦</button><aside v-if="role === 'teacher' && petOpen" class="pet-panel"><div class="pet-face">◕‿◕</div><strong>图谱助手</strong><p>{{ teacherAdvice() }}</p><button @click="petOpen=false">知道了</button></aside>
  </main>
</template>
