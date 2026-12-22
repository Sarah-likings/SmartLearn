"""Submission review: graph structure checks and descriptive classroom evidence."""
from collections import Counter, defaultdict, deque
from html import escape


def graph_quality(points, relations):
    by_id = {p['knowledge_id']: p for p in points}
    connected, outgoing = set(), defaultdict(set)
    indegree = {key: 0 for key in by_id}
    issues = []
    def add(kind, label, items, advice):
        if items:
            issues.append(dict(kind=kind, label=label, count=len(items), items=items, advice=advice))
    self_edges, dangling, missing, duplicate = [], [], [], []
    seen = set()
    for r in relations:
        a, b = r['source_id'], r['target_id']
        label = f"{r.get('source_name', by_id.get(a, {}).get('name', a))} → {r.get('target_name', by_id.get(b, {}).get('name', b))}"
        key = (a, b, r['relation_type'])
        if key in seen: duplicate.append(label)
        seen.add(key)
        if a == b: self_edges.append(label)
        if a not in by_id or b not in by_id:
            dangling.append(label)
            continue
        connected.update((a, b))
        if not r.get('chunk_id') or not str(r.get('evidence') or '').strip(): missing.append(label)
        if r['relation_type'] == 'PREREQUISITE_OF' and b not in outgoing[a]:
            outgoing[a].add(b); indegree[b] += 1
    ready = deque(key for key, degree in indegree.items() if degree == 0)
    while ready:
        a = ready.popleft()
        for b in outgoing[a]:
            indegree[b] -= 1
            if indegree[b] == 0: ready.append(b)
    add('empty', '尚无知识点', ['请先准备课程知识点'] if not points else [], '上传课程资料并抽取、审核知识点，或由教师录入。')
    add('self', '知识点自环', self_edges, '检查关系方向，删除指向自身的关系。')
    add('dangling', '关系端点不在课程中', dangling, '检查关系端点归属，避免跨课程关系。')
    add('duplicate', '重复关系', duplicate, '检查同端点同类型的重复关系。')
    add('cycle', '前置环路及其影响节点', [by_id[k]['name'] for k in sorted(by_id) if indegree[k] > 0], '这些节点无法按前置关系完成拓扑排序，检查环路与其后继关系。')
    add('isolated', '孤立知识点', [p['name'] for k,p in by_id.items() if k not in connected], '核查是否应建立关系；独立主题也可能合理，不应为了连通强行建边。')
    add('evidence', '缺少完整关系来源', missing, '补充引文及来源片段；人工维护关系不一定有自动记录的来源，需教师核查。')
    add('pending', '尚未审核通过的知识点', [p['name'] for p in points if p.get('status') != 'approved'], '完成审核后再用于学生测验与学习。')
    return dict(points=len(points), relations=len(relations), issues=issues, structural_ready=not any(i['kind'] in {'empty','self','dangling','cycle','duplicate'} for i in issues))


def classroom_summary(points, members, practice, assessments):
    from backend.diagnostics import current_evidence, diagnose
    students = {m['user_id'] for m in members if m['role'] == 'student' and m.get('status', 'active') == 'active'}
    grouped = defaultdict(list)
    for attempt in practice:
        if attempt['user_id'] in students: grouped[attempt['user_id']].append(attempt)
    formal = {a['user_id']: a for a in assessments if a['user_id'] in students}
    totals = {p['knowledge_id']: Counter() for p in points}
    participants = 0
    for student in students:
        evidence = current_evidence(grouped[student], formal.get(student))
        report = diagnose(points, [], evidence)
        if any(p['questions'] for p in report['items']): participants += 1
        for item in report['items']: totals[item['knowledge_id']][item['status']] += 1
    paired = [a for a in formal.values() if a.get('pre') and a.get('post')]
    items = [dict(knowledge_id=p['knowledge_id'], name=p['name'], review_students=totals[p['knowledge_id']]['review'],
                  supported_students=totals[p['knowledge_id']]['supported'], insufficient_students=totals[p['knowledge_id']]['insufficient']) for p in points]
    items.sort(key=lambda p:(-p['review_students'], -p['insufficient_students'], p['name']))
    return dict(student_count=len(students), participants=participants, paired=len(paired),
                average_gain=round(sum(a['post']['score']-a['pre']['score'] for a in paired)/len(paired),1) if paired else None,
                items=items, rule='仅统计当前课程在用学生账号；每道题取最新作答，最新正式测验替代旧证据。未达到三道不同题为证据不足。班级汇总不等于掌握概率或教学因果效果。')


def review_html(course_id, review, generated_at):
    e = lambda value: escape(str(value))
    classroom, quality = review['classroom'], review['quality']
    issues = ''.join(f"<tr><td>{e(i['label'])}</td><td>{i['count']}</td><td>{e('、'.join(i['items']))}</td><td>{e(i['advice'])}</td></tr>" for i in quality['issues'])
    rows = ''.join(f"<tr><td>{e(p['name'])}</td><td>{p['review_students']}</td><td>{p['supported_students']}</td><td>{p['insufficient_students']}</td></tr>" for p in classroom['items'])
    gain = '暂无配对数据' if classroom['average_gain'] is None else f"{classroom['average_gain']} 个百分点"
    return f'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>学有谱 · 课程提交报告</title>
<style>body{{font:15px/1.7 system-ui,sans-serif;color:#17324d;max-width:1040px;margin:40px auto;padding:0 24px}}h1{{line-height:1.3}}h2{{margin-top:28px}}table{{border-collapse:collapse;width:100%;table-layout:fixed}}td,th{{border:1px solid #ccd8e5;padding:10px;text-align:left;overflow-wrap:anywhere}}th{{background:#edf4fc}}.note{{background:#f3f7fb;padding:16px}}button{{padding:10px 18px}}@media print{{button{{display:none}}body{{margin:0;font-size:11pt}}tr{{break-inside:avoid}}}}</style>
<button onclick="window.print()">打印 / 另存为 PDF</button><h1>学有谱 · 课程提交报告</h1><p>基于课程知识图谱的学习诊断与个性化补学平台</p><p>课程标识：{e(course_id)} · 生成时间：{e(generated_at)}</p>
<h2>功能与技术路径</h2><p>资料解析与知识抽取 → 教师审核和来源核查 → 图谱前置关系 → 独立前测 → 薄弱点及前置知识补学 → 独立后测 → 配对变化描述。Neo4j保存关系，MySQL保存账号与课程权限，MongoDB保存知识详情与测验快照。</p>
<h2>当前课程概况</h2><p>知识点 {quality['points']} 个，关系 {quality['relations']} 条；结构检查：{'未发现本次规则覆盖的结构阻断项' if quality['structural_ready'] else '存在待处理结构项'}。前后测题库：{e(review['assessment_readiness']['message'])}</p>
<h2>图谱核查清单</h2><table><thead><tr><th>检查项</th><th>数量</th><th>涉及内容</th><th>建议</th></tr></thead><tbody>{issues or '<tr><td colspan="4">本次规则未发现待核查项；这不代表知识内容已经全部正确。</td></tr>'}</tbody></table>
<h2>班级测验学情</h2><p>当前学生 {classroom['student_count']} 人，已有作答证据 {classroom['participants']} 人，完成独立前后测 {classroom['paired']} 人；配对平均变化：{e(gain)}。</p><table><thead><tr><th>知识点</th><th>建议复习人数</th><th>当前表现较好人数</th><th>证据不足人数</th></tr></thead><tbody>{rows or '<tr><td colspan="4">暂无已审核知识点</td></tr>'}</tbody></table>
<p class="note">{e(classroom['rule'])}</p><h2>提交口径与边界</h2><p>本报告由生成时的课程记录计算，不含姓名、账号、手机号和答案。题目难度标签匹配仍需教师复核；不同题卷应结合原CSV指纹分组。学习用时、独立样本、对照实验与延迟保持尚需另行研究。功能验收用的合成成绩不得作为真实教学提效证据。图谱检查不自动修改或审核课程内容。</p></html>'''
