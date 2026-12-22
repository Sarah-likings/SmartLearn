<script setup>
import { ref, watch } from 'vue'
const props = defineProps({ courseId: {type:String,required:true}, request: {type:Function,required:true} })
const review=ref(null), busy=ref(false), message=ref(''), downloading=ref(false)
watch(()=>props.courseId,()=>{review.value=null;message.value='';busy.value=false})
async function checkCourse(){
  const active=props.courseId;busy.value=true;message.value=''
  try{
    const response=await props.request(`/api/courses/${active}/submission-review`)
    const data=await response.json()
    if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'课程核查暂时不可用')
    if(active===props.courseId)review.value=data
  }catch(error){if(active===props.courseId)message.value=error.message}
  finally{if(active===props.courseId)busy.value=false}
}
async function downloadReport(){
  if(downloading.value)return
  downloading.value=true;message.value=''
  try{
    const response=await props.request(`/api/courses/${props.courseId}/submission-report`)
    if(!response.ok)throw new Error('报告导出失败，请检查课程和存储服务')
    const url=URL.createObjectURL(await response.blob())
    const link=document.createElement('a');link.href=url;link.download='学有谱-课程提交报告.html';link.click()
    setTimeout(()=>URL.revokeObjectURL(url),1000)
  }catch(error){message.value=error.message}finally{downloading.value=false}
}
</script>
<template>
  <section class="panel submission-review">
    <div class="review-heading"><div><h2>班级学情与图谱质控</h2><p class="hint">查看班级薄弱点、图谱问题和题库准备情况。</p></div><button @click="checkCourse" :disabled="busy">{{ busy?'核查中…':review?'刷新课程核查':'检查当前课程' }}</button></div>
    <p v-if="message" class="error" role="alert">{{ message }}</p>
    <template v-if="review">
      <div class="review-metrics"><article><span>当前学生</span><strong>{{ review.classroom.student_count }}</strong></article><article><span>已有作答证据</span><strong>{{ review.classroom.participants }}</strong></article><article><span>独立前后测完成</span><strong>{{ review.classroom.paired }}</strong></article><article><span>配对平均变化</span><strong>{{ review.classroom.average_gain===null?'暂无':review.classroom.average_gain+' 个百分点' }}</strong></article></div>
      <h3>班级共性薄弱点</h3>
      <div class="review-table"><table><thead><tr><th>知识点</th><th>建议复习</th><th>当前表现较好</th><th>证据不足</th></tr></thead><tbody><tr v-for="item in review.classroom.items" :key="item.knowledge_id"><td>{{ item.name }}</td><td>{{ item.review_students }} 人</td><td>{{ item.supported_students }} 人</td><td>{{ item.insufficient_students }} 人</td></tr></tbody></table></div>
      <p v-if="!review.classroom.student_count" class="hint">当前没有在用学生成员，请先由管理员分配课程成员。</p>
      <p v-else-if="!review.classroom.participants" class="hint">当前尚无作答证据，不能据此判断学生掌握情况。</p>
      <h3>图谱结构与来源核查</h3><p>{{ review.quality.points }} 个知识点 · {{ review.quality.relations }} 条关系 · {{ review.quality.structural_ready?'本次规则未发现结构阻断项':'存在待处理结构项' }}</p>
      <p v-if="!review.quality.issues.length" class="hint">本次检查未发现待核查项，知识内容与教学关系仍需教师复核。</p>
      <details v-for="issue in review.quality.issues" :key="issue.kind" class="review-issue"><summary>{{ issue.label }} · {{ issue.count }} 项</summary><p>{{ issue.advice }}</p><ul><li v-for="(name,index) in issue.items" :key="index">{{ name }}</li></ul></details>
      <h3>前后测准备</h3><p :class="review.assessment_readiness.ready?'status':'error'">{{ review.assessment_readiness.message }}</p>
      <div class="review-actions"><button @click="downloadReport" :disabled="downloading">{{ downloading?'生成中…':'下载课程提交报告' }}</button><span class="hint">可打印或另存为PDF。</span></div>
    </template>
  </section>
</template>
<style scoped>
.review-heading,.review-actions{display:flex;align-items:center;justify-content:space-between;gap:14px;flex-wrap:wrap}.review-heading h2{margin-bottom:8px}.review-heading p{margin:0}.review-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(145px,1fr));gap:12px;margin:20px 0}.review-metrics article{padding:14px;border:1px solid #dce6f1;border-radius:10px;background:#f5f9fe}.review-metrics span{display:block;color:#60758a;font-size:13px}.review-metrics strong{display:block;font-size:22px;margin-top:8px}.review-table{overflow-x:auto}table{width:100%;border-collapse:collapse;min-width:450px}th,td{padding:12px;text-align:left;border-bottom:1px solid #e4edf5}th{background:#f3f7fc}.review-issue{padding:12px 0;border-bottom:1px solid #e4edf5}.review-issue summary{cursor:pointer;font-weight:600}.review-issue ul{max-height:240px;overflow:auto}.review-actions{margin-top:20px;justify-content:flex-start}.review-actions span{flex:1;min-width:180px}.submission-review{min-width:0}
</style>
